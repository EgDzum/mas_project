"""Conditional live planning. Evidence of a journey is not a ticket."""

from datetime import datetime
from math import radians, cos, hypot
from .core.contracts import digest


def rail_inventory(job, state):
    from .journeys import replay_rail, leads

    p = state["manifest"]["pilot"]
    for key, source in state["region"].get("rail", {}).items():
        if "hash" not in source:
            continue
        bundle = replay_rail(job / f"rail-{source['hash']}.json")
        receipt = bundle["receipt"]
        outbound = key == "start_date"
        cities = [p["origin"], p["destination"]][:: 1 if outbound else -1]
        day = p["departure_date" if outbound else "return_date"]
        for journey, route in zip(leads(bundle), bundle["routes"], strict=True):
            indexes = [
                i
                for i, l in enumerate(journey)
                if l["mode"]
                in (
                    "highspeed_rail",
                    "long_distance",
                    "long_distance_rail",
                    "rail",
                    "intercity",
                )
            ]
            if not indexes or indexes != list(range(indexes[0], indexes[-1] + 1)):
                continue
            start, end = indexes[0], indexes[-1]
            legs = journey[start : end + 1]
            if not all(l["service"] for l in legs) or legs[0]["departure"][:10] != day:
                continue
            changes = source["interchange_screening"][route["route_id"]]
            if len(changes) != len(journey) - 1:
                continue
            segments = route["transit_segments"]
            ids = [s["boarding"]["stop_id"] for s in segments]
            matches = []
            for itinerary in receipt["body"]["itineraries"]:
                raw = [l for l in itinerary["legs"] if l["mode"] != "WALK"]
                if [l["from"].get("stopId") for l in raw] == ids and all(
                    datetime.fromisoformat(r["from"]["departure"])
                    == datetime.fromisoformat(l["departure"])
                    and datetime.fromisoformat(r["to"]["arrival"])
                    == datetime.fromisoformat(l["arrival"])
                    for r, l in zip(raw, journey)
                ):
                    matches.append(raw)
            if len(matches) != 1:
                continue
            raw = matches[0]
            points = []
            for stop, city, anchor in zip(
                (raw[start]["from"], raw[end]["to"]),
                cities,
                (bundle["origin"], bundle["destination"]),
            ):
                # Do not silently drop long-distance feeders or substitute the city centre.
                km = 111.2 * hypot(
                    stop["lat"] - anchor["lat"],
                    (stop["lon"] - anchor["lon"]) * cos(radians(anchor["lat"])),
                )
                if km > 25 or stop.get("tz") != anchor["tz"] or stop.get("cancelled"):
                    break
                points.append(
                    dict(
                        id="station" + digest(stop["stopId"])[:15],
                        name=stop["name"],
                        city=city,
                        kind="station",
                        address=stop["name"] + ", " + city,
                        latitude=stop["lat"],
                        longitude=stop["lon"],
                        source_url=receipt["url"],
                        checked_at=receipt["checked_at"],
                    )
                )
            if len(points) != 2:
                continue
            links = [
                dict(
                    arrival=a["arrival"],
                    departure=b["departure"],
                    origin=a["destination"],
                    destination=b["origin"],
                    walking_seconds=c["walking_seconds"],
                    change=c["change"],
                    quote="",
                    route_id=route["route_id"],
                )
                for a, b, c in zip(legs, legs[1:], changes[start:end])
            ]

            def station(row):
                return dict(
                    id=row["id"], city=row["city"], name=row["name"], address=None
                )

            yield (
                dict(
                    id="service" + digest(legs)[:16],
                    name=" / ".join(l["service"] for l in legs),
                    mode="train",
                    direction="outbound" if outbound else "return",
                    service_date=day,
                    from_station=station(points[0]),
                    to_station=station(points[1]),
                    departure_at=legs[0]["departure"],
                    arrival_at=legs[-1]["arrival"],
                    seat_class=None,
                    availability_status="unknown",
                    source_url=receipt["url"],
                    checked_at=receipt["checked_at"],
                    additional_sources=[],
                    notes="Transitous timetable only. Check actual tickets, boarding and connections. No price confirmed.",
                    original_fields=dict(
                        conditional=True,
                        rail_hash=source["hash"],
                        route_id=route["route_id"],
                        segments=legs,
                        interchanges=links,
                        direct_service=not links,
                        boarding_policy="live_v1",
                        international=bundle["origin"]["country"]
                        != bundle["destination"]["country"],
                    ),
                    price=dict(
                        amount_minor=None,
                        currency=p["currency"],
                        price_unit="adult_ticket",
                        price_kind="unknown",
                        includes_mandatory_fees=None,
                    ),
                ),
                points,
            )


def publish_rail(job, state):
    from .revisions import commit
    from copy import deepcopy

    trial = deepcopy(state)
    rows = trial["catalogs"]["transport"]["items"]
    for item, points in rail_inventory(job, state):
        if any(row["id"] == item["id"] for row in rows):
            continue
        for point in points:
            if not any(row["id"] == point["id"] for row in trial["locations"]):
                trial["locations"].append(point)
        rows.append(item)
    return commit(job, trial) if trial != state else state


def dimensions(report, strict, request, rows, used):
    total = report["experimental_total_minor"]
    subtotal = sum(line["cost_minor"] for line in report["lines"])
    budget = request.budget_minor
    exceeded = (
        budget is not None and (total if total is not None else subtotal) > budget
    )
    if exceeded and not any("BUDGET" in v["code"] for v in report["violations"]):
        report["violations"].append(
            dict(code="KNOWN_CHARGES_OVER_BUDGET", subtotal_minor=subtotal)
        )
    errors = report["violations"]
    hard = [v for v in errors if "BUDGET" not in v["code"]]
    pending = [
        v["code"]
        for v in strict["incomplete_data"]
        if v["code"]
        in {"UNKNOWN_BOARDING_CONDITIONS", "UNKNOWN_INTERCHANGE_REQUIREMENTS"}
    ]
    evidence = []
    for key in sorted(used):
        if key not in rows:
            continue
        kind, item = rows[key]
        fields = item.source.original_fields
        evidence.append(
            dict(
                id=key,
                kind=kind,
                source=item.source.source_url,
                checked_at=item.source.checked_at.isoformat()
                if item.source.checked_at
                else None,
                basis=fields.get("price_basis"),
                price_kind=item.price.price_kind,
                estimate_source=fields.get("estimate_source"),
                availability=getattr(item, "availability_status", "unknown"),
            )
        )
    report.update(
        logistics="failed"
        if hard
        else "incomplete"
        if report["blockers"]
        else "conditional"
        if pending
        else "checked",
        budget="over"
        if exceeded
        else "unknown"
        if total is None or budget is None or report.get("unpriced_extras")
        else "within_estimate",
        commercial="unconfirmed",
        known_subtotal_minor=subtotal,
        evidence=evidence,
        pending_logistics=pending,
        status="failed" if errors else "incomplete" if report["blockers"] else "passed",
    )
    report["decision"] = (
        "conditional" if report["status"] == "passed" else report["status"]
    )
    return report


def install_selection():
    """Missing costs never dominate another expense or indicate savings."""
    from .core import evaluator_v2 as ev

    if getattr(ev, "conditional_prices", False):
        return
    original = ev.objectives
    view = ev.EvaluatorV2.public_view
    duplicate = ev.duplicate

    def objectives(public, values, walking):
        if values["cost_minor"] is not None:
            return original(public, values, walking)
        return original(
            public, dict(values, cost_minor=public.comfortable_minor or 0), walking
        ) | {"cost": (None, 0)}

    def public_view(self, row, public, u=None, rank=None):
        if row["cost"] is not None:
            return view(self, row, public, u, rank)
        if u is None:
            u, rank = self.public_score(row["facts"], None, public)
        result = view(self, dict(row, cost=self.request.budget_minor), public, u, rank)
        result["objectives"]["expense"] = (None, 0)
        return result

    def same(a, b, budget, params):
        if a["cost"] is None or b["cost"] is None:
            return a["signature"] == b["signature"]
        return duplicate(a, b, budget, params)

    ev.objectives = objectives
    ev.EvaluatorV2.public_view = public_view
    ev.duplicate = same
    ev.conditional_prices = True
