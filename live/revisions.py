"""Append-only observations. Publish by replacing one pointer after validation."""

from copy import deepcopy
import re

from .common import HOME, load, save
from .core.catalog import ConfiguredDataset, verify_location_links
from .core.contracts import digest, jsonable
from .core.routing.locations import LocationCatalog
from .core.routing.exceptions import RoutingError
from .core.schemas import CATALOG_KINDS, parse_catalog, parse_scenario
from .region import pin, routing, fares
from .offers import normalize
from .draft import documents


def directory(key):
    if not re.fullmatch("[a-f0-9]{16}", key):
        raise ValueError("Invalid live id")
    return HOME / key


def dataset(state):
    docs = {k: parse_catalog(v, k) for k, v in state["catalogs"].items()}
    locations = LocationCatalog.from_rows(state["locations"])
    verify_location_links(docs, locations)
    meta = state["manifest"]
    for doc in docs.values():
        if (
            doc.snapshot_id != meta["dataset_id"]
            or doc.timezone != meta["pilot"]["timezone"]
        ):
            raise ValueError("Wrong revision")
        if any(item.price.currency != meta["pilot"]["currency"] for item in doc.items):
            raise ValueError("Currency mismatch")
    return ConfiguredDataset(
        docs, locations, fares(meta["pilot"], state["region"]["products"]), meta
    )


def initial(job, settings, request, seed=None, rooms=1):
    scenario = parse_scenario(request)
    if rooms < 1 or scenario.nights != (scenario.end_date - scenario.start_date).days:
        raise ValueError("Invalid stay dates or room count")
    p = dict(
        origin=request["origin_city"],
        destination=request["destination_city"],
        timezone=request["timezone"],
        adults=request["adults"],
        rooms=rooms,
        currency=request["currency"],
        departure_date=request["start_date"],
        return_date=request["end_date"],
    )
    if settings.get("conditional"):
        p["conditional"] = True
    if settings.get("cities"):
        p["origin_timezone"] = settings["cities"][p["origin"]]["timezone"]
    if settings.get("fx"):
        p["fx"] = settings["fx"]
    graph = pin(settings)
    catalogs = {
        k: dict(
            schema_version="0.3.0",
            snapshot_id=request["snapshot_id"],
            timezone=p["timezone"],
            is_template=False,
            items=[],
        )
        for k in CATALOG_KINDS
    }
    locations = []
    if seed:
        from .report import check_inputs

        folder = directory(seed)
        check_inputs(folder)
        old = load(folder / "dataset.json")
        if p != old["manifest"]["pilot"]:
            raise ValueError(
                "Collect fresh observations for changed trip dates, currency or party"
            )
        catalogs = old["catalogs"]
        locations = load(folder / "locations.json")
    state = dict(
        manifest=dict(pilot=p, routing=graph),
        catalogs=catalogs,
        locations=locations,
        region=settings,
        revision=-1,
        seed=seed,
        observations=[],
        located=[],
    )
    return commit(job, state)


def commit(job, state):
    state = deepcopy(state)
    i = state["revision"] + 1
    state.update(revision=i, parent=state.pop("seal", None))
    meta = state["manifest"]
    meta["dataset_id"] = f"live_{job.name}_{i}"
    for doc in state["catalogs"].values():
        doc["snapshot_id"] = meta["dataset_id"]
    meta["hash"] = digest([state["catalogs"], state["locations"], state["region"]])
    ds = dataset(state)
    locate_new(job,state,ds)
    state["seal"] = digest(state)
    path = job / f"catalog-{i}.json"
    if path.exists():
        raise ValueError("Existing revision")
    save(path, state)
    save(job / "current.json", dict(revision=i, seal=state["seal"]))
    return state


def read(job):
    head = load(job / "current.json")
    expected = head["seal"]
    for i in reversed(range(head["revision"] + 1)):
        state = load(job / f"catalog-{i}.json")
        if (
            state.pop("seal") != expected
            or digest(state) != expected
            or state["revision"] != i
        ):
            raise ValueError("Catalog changed")
        if i == head["revision"]:
            current = dict(state, seal=expected)
        expected = state["parent"]
    if expected is not None:
        raise ValueError("Incomplete revision chain")
    if current["region"].get("provider") == "transitous":
        from .journeys import replay_rail, leads

        for direction in current["region"].get("rail", {}).values():
            if "hash" in direction:
                key = direction["hash"]
                if not re.fullmatch("[a-f0-9]{64}", key):
                    raise ValueError("Invalid rail hash")
                bundle = replay_rail(job / f"rail-{key}.json")
                if "route_ids" in direction and direction["route_ids"] != [
                    x["route_id"] for x in bundle["routes"]
                ]:
                    raise ValueError("Invalid service binding")
                if leads(bundle) != direction["connections"] or bundle.get(
                    "interchange_screening"
                ) != direction.get("interchange_screening"):
                    raise ValueError("Invalid rail evidence")
        stops = {}
        if current["manifest"]["pilot"].get("conditional"):
            from .conditional import rail_inventory

            for ticket, points in rail_inventory(job, current):
                saved = next(
                    (
                        x
                        for x in current["catalogs"]["transport"]["items"]
                        if x["id"] == ticket["id"]
                    ),
                    None,
                )
                if not saved:
                    continue
                if saved != ticket:
                    raise ValueError("Timetable entry mismatch")
                for point in points:
                    stops.setdefault(point["id"], point)
        for point in current["locations"]:
            if point["id"] in stops:
                if point != stops[point["id"]]:
                    raise ValueError("Rail terminal evidence mismatch")
                continue
            if current["region"].get("walking") and point["source_url"].startswith("https://www.openstreetmap.org/"):
                continue
            proof = current["geocoding"][point["id"]]
            receipt = proof["receipt"]
            if (
                receipt["status"] != 200
                or receipt["url"] != point["source_url"]
                or not any(
                    row["id"] == proof["selected"]
                    and row["lat"] == point["latitude"]
                    and row["lon"] == point["longitude"]
                    for row in receipt["body"]
                )
            ):
                raise ValueError("Invalid remote coordinates")
    for label,expected_hash in current.get("fintraffic",{}).items():
        if digest(load(job/(label+".json")))!=expected_hash:
            raise ValueError("Fintraffic evidence changed")
    if current["seed"]:
        from .report import check_inputs

        check_inputs(directory(current["seed"]))
    for obs in current["observations"]:
        if digest(documents(directory(obs["session"]))) != obs["documents"]:
            raise ValueError("Observation changed")
    ds = dataset(current)
    if {p["id"] for p in current["locations"]} != {p["id"] for p in current["located"]}:
        raise ValueError("Missing /locate evidence")
    for p in current["located"]:
        coordinates = ds.locations.resolve(p["id"]).coordinates
        if p["status"] != (
            "geocoded"
            if geocoded_only(current,dict(city=ds.locations.resolve(p["id"]).city))
            else "matched"
        ) or p["coordinates"] != jsonable(coordinates):
            raise ValueError("Invalid /locate evidence")
    return current


def remote_points(job, state):
    if state["region"].get("provider") != "transitous":
        return None
    from .journeys import RemotePoints

    return RemotePoints(job, state)


def operators(job, state):
    """Agency identity is taken only from rechecked stored trips."""
    from .region import RouteStore, Evidence

    path = job / "routes.sqlite"
    if not path.exists() or state["region"].get("provider") != "transitous":
        return []
    ds = dataset(state)
    store = RouteStore(path, read_only=True)
    evidence = Evidence(store, ds.locations, ds.manifest, ds.fares)
    choices = {}
    for rid in store.ids():
        route = evidence.resolve(rid)
        if not route.transit_segments:
            continue
        key = route.provenance.source.split(":")[1]
        data = load(job / "motis" / (key + ".json"))["body"]
        used = {s.operator_id for s in route.transit_segments}
        for it in data["itineraries"]:
            for leg in it["legs"]:
                if (
                    leg.get("agencyId")
                    and leg["agencyId"] in used
                    and leg.get("agencyUrl")
                    and leg.get("agencyName")
                ):
                    choices[leg["agencyId"]] = dict(
                        name=leg["agencyName"], url=leg["agencyUrl"], id=leg["agencyId"]
                    )
    return list(choices.values())


def web_fare(x, docs, agencies, pilot):
    from urllib.parse import urlsplit
    from .offers import amount, require

    if type(x["document"]) != int or x["document"] < 0:
        raise ValueError("Invalid fare source")
    doc = docs[x["document"]]
    proof = doc["proof"]
    domain = urlsplit(proof["source_url"]).hostname
    matches = [
        a
        for a in agencies
        if x["name"] == a["name"] and domain and domain == urlsplit(a["url"]).hostname
    ]
    if len(matches) != 1:
        raise ValueError("Need one known operator and matching source domain")
    quote = x["price_quote"]
    require("\n".join(doc["lines"].values()), quote)
    require(quote, x["name"], x["price"], x["valid_from"], x["valid_until"])
    if not re.search(r"(?<![\d.,])" + re.escape(x["price"]) + r"(?!\d|[.,]\d)", quote):
        raise ValueError("Partial fare")
    if not all(
        re.search(pattern, quote, re.I)
        for pattern in (
            r"\badult\b",
            r"\b(per|each|every) boarding\b",
            r"\ball (services|routes|lines)\b",
        )
    ) or re.search(
        r"\b(zones?|except|discount|transfer|child|reduced|cap|special|student|off-peak|excluding|not|only|maximum)\b",
        quote,
        re.I,
    ):
        raise ValueError("Flat fare rule not independently supported")
    if (
        not x["valid_from"]
        <= pilot["departure_date"]
        <= pilot["return_date"]
        <= x["valid_until"]
    ):
        raise ValueError("Fare outside trip dates")
    product = dict(
        id="fare" + digest([x, proof])[:20],
        rule="flat_per_boarding",
        currency=pilot["currency"],
        amount_minor=amount(x["price"], pilot["currency"]),
        operator_id=matches[0]["id"],
        valid_from=x["valid_from"],
        valid_until=x["valid_until"],
        source_url=proof["source_url"],
        checked_at=proof["checked_at"],
        quote=quote,
    )
    fares(pilot, [product])
    return product


def promote(job, state, session, kind, offers):
    docs = documents(session)
    updated = deepcopy(state)
    changed, errors = [], []
    for x in offers:
        trial = deepcopy(updated)
        try:
            if kind == "fares":
                product = web_fare(
                    x, docs, operators(job, state), trial["manifest"]["pilot"]
                )
                if product not in trial["region"]["products"]:
                    trial["region"]["products"].append(product)
                    updated = trial
                    changed.append(product["id"])
                continue
            item = normalize(
                kind,
                x,
                docs,
                trial["manifest"]["pilot"],
                trial["locations"],
                trial["region"]["indexes"],
                trial["catalogs"][kind]["items"],
                online=remote_points(job, trial),
            )
            rows = trial["catalogs"][kind]["items"]
            if kind in ("places","food"):
                from .geo import label_key
                point=next(p for p in trial["locations"] if p["id"]==item["id"])
                if any(p["id"]!=point["id"] and p["kind"]==point["kind"]
                       and label_key(p["name"])==label_key(point["name"])
                       and p["city"]==point["city"]
                       and (p["latitude"],p["longitude"])==(point["latitude"],point["longitude"])
                       for p in trial["locations"]):
                    raise ValueError("Same venue and coordinates under another address")
            old = next((v for v in rows if v["id"] == item["id"]), None)
            if old:
                if old["checked_at"] >= item["checked_at"]:
                    raise ValueError("Not fresher than current record")
                # A price/hours refresh does not replace independently observed descriptive fields.
                if kind in ("places", "food"):
                    for attr in (
                        "category",
                        "ticket_required",
                        "booking_required",
                        "recommended_duration_minutes",
                        "meal_types",
                        "reservation_required",
                    ):
                        if attr in old:
                            item[attr] = old[attr]
                    item["original_fields"] = {
                        **old["original_fields"],
                        **item["original_fields"],
                    }
                rows.remove(old)
            rows.append(item)
            locate_new(job,trial,dataset(trial))
            updated = trial
            changed.append(item["id"])
        except (ValueError, TypeError, KeyError, IndexError, RoutingError) as e:
            errors.append(str(e)[:250])
    if changed:
        updated["observations"].append(
            dict(session=session.name, documents=digest(docs), kind=kind, ids=changed)
        )
        updated = commit(job, updated)
    return updated, dict(
        status="updated" if changed else "no_verified_match",
        ids=changed,
        errors=errors,
        revision=updated["revision"],
    )


def locate_new(job,state,ds):
    matched = {p["id"] for p in state["located"]}
    for p in state["locations"]:
        if p["id"] in matched:
            continue
        service = routing(ds, state["region"], job / "routes.sqlite", p["city"])
        result = jsonable(service.validate_location(p["id"]))
        if result["status"] != (
            "geocoded" if geocoded_only(state,p) else "matched"
        ):
            raise ValueError(f"{p['name']}: {result}")
        state["located"].append(result)

def geocoded_only(state,p):
    settings=state["region"]
    return settings.get("provider")=="transitous" and (not settings.get("walking") or p["city"]!=state["manifest"]["pilot"]["destination"])
