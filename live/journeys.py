"""Public timetable leads only. A connection is never a sale or a reservation."""

from argparse import ArgumentParser
from datetime import datetime
import json
from zoneinfo import ZoneInfo
from .transitous import Transitous, ROOT, CREDIT
from .core.contracts import digest, jsonable
from .core.routing.models import Coordinates, RouteRequest, RoutingMode
from .core.routing.exceptions import InvalidResponse
from .geo import norm
from .routing import point, parse, client_for
from .common import save, load


def lookup(api, text, city, country=None, kind="city"):
    if not text.strip() or len(text) > 160:
        raise ValueError("Invalid public place name")
    query = text if kind == "city" else f"{text}, {city}"
    proof = api.get("v1/geocode", dict(text=query, language="en"))
    matches = {}
    if not isinstance(proof["body"], list):
        raise InvalidResponse("Expected geocoding candidates")
    for row in proof["body"]:
        if not isinstance(row, dict) or not all(
            row.get(k) for k in ("name", "id", "type", "tz")
        ):
            continue
        if country and row.get("country") != country.upper():
            continue
        name = norm(row["name"])
        if kind == "city":
            if (
                row["type"] != "PLACE"
                or name != norm(city)
                or not row.get("category", "").startswith("place_")
            ):
                continue
        elif kind == "airport":
            # Airports often lie outside municipal boundaries. Accept only an
            # unambiguous exact airport name referencing this city.
            if (
                row["type"] != "PLACE"
                or not row.get("category", "").startswith(("airport", "aerodrome"))
                or norm(text) != name
            ):
                continue
            if (
                norm(city) not in {norm(a["name"]) for a in row.get("areas", [])}
                and norm(city) not in name
            ):
                continue
        else:
            target = "STOP" if kind == "station" else "PLACE"
            if row["type"] != target or name not in {
                norm(text),
                norm(city + text),
                norm(text + city),
            }:
                continue
            areas = {norm(a["name"]) for a in row.get("areas", [])}
            if (
                norm(city) not in areas
                and not name.startswith(norm(city))
                and not name.endswith(norm(city))
            ):
                continue
        if not row.get("tz"):
            continue
        ZoneInfo(row["tz"])
        Coordinates(row["lat"], row["lon"])
        matches[(name != norm(text), row["lat"], row["lon"])] = row
    exact = [v for k, v in matches.items() if not k[0]]
    choices = exact or list(matches.values())
    if len(choices) != 1:
        countries = sorted({r.get("country", "") for r in choices})
        raise InvalidResponse(
            f"{query}: {len(choices)} unique matches {countries}. Specify country or exact station/place name."
        )
    selected = choices[0]
    return selected, proof


def rail(api, a, b, when):
    start, end = [Coordinates(x["lat"], x["lon"]) for x in (a, b)]
    request = RouteRequest(a["id"], b["id"], RoutingMode.MULTIMODAL, when)
    receipt = api.plan(point(start), point(end), when, "RAIL")
    screening = {}
    rows = parse(receipt, request, start, end, "RAIL", screening=screening)
    return dict(
        receipt=receipt,
        routes=jsonable(rows),
        origin=a,
        destination=b,
        requested=when.isoformat(),
        status="schedule_only",
        price=None,
        boarding_conditions=None,
        interchange_screening=screening,
    )


def leads(bundle):
    return [
        [
            dict(
                mode=s["transport_type"],
                service=s["line_name"],
                operator=s["operator_id"],
                origin=s["boarding"]["name"],
                departure=s["boarding"]["departure_at"],
                destination=s["alighting"]["name"],
                arrival=s["alighting"]["arrival_at"],
            )
            for s in route["transit_segments"]
        ]
        for route in bundle["routes"]
    ]


class RemotePoints:
    def __init__(self, job, state):
        self.api = client_for(job / "routes.sqlite", state["region"])
        self.state = state

    def __call__(self, ident, key):
        walking=self.state["region"].get("walking")
        if walking and key["kind"] in ("food","stay","place"):
            from .geo import geocode
            from pathlib import Path
            local=dict(key)
            if local["address"]==local["name"]+", "+local["city"]:local["address"]=""
            try:
                return geocode({ident:local},[Path(i) for i in walking["indexes"]])[0]
            except ValueError as exc:
                if "got []" not in str(exc):raise
                if hasattr(self,"source_context"):
                    from .geo import official_node
                    node=official_node(walking,local,ident,*self.source_context)
                    if node:return node
        country = self.state["region"].get("countries", {}).get(key["city"])
        basis = "name_city"
        try:
            row, proof = lookup(
                self.api, key["name"], key["city"], country, key["kind"]
            )
        except InvalidResponse:
            if key["kind"] in ("station", "airport") or not self.state["manifest"][
                "pilot"
            ].get("conditional"):
                raise
            address = key["address"]
            proof = self.api.get(
                "v1/geocode", dict(text=address + ", " + key["city"], language="en")
            )
            hits = {}
            for r in proof["body"]:
                if (
                    r.get("type") != "ADDRESS"
                    or not r.get("houseNumber")
                    or not r.get("street")
                    or country
                    and country != r.get("country")
                    or norm(key["city"])
                    not in {norm(a["name"]) for a in r.get("areas", [])}
                ):
                    continue
                names = {
                    norm(r["street"] + r["houseNumber"]),
                    norm(r["houseNumber"] + r["street"]),
                }
                if norm(address) in names:
                    hits[(r["lat"], r["lon"])] = r
            basis = "exact_street_number_city"
            if len(hits) > 1:
                import re

                receipt = self.api.get(
                    "v1/geocode",
                    dict(text=key["name"] + ", " + key["city"], language="en"),
                )

                def short(name):
                    return norm(re.sub(r"^(the|le|la|les)\s+", "", name, flags=re.I))

                exact = [
                    r
                    for r in receipt["body"]
                    if r.get("type") == "PLACE"
                    and short(r["name"]) == short(key["name"])
                    and (r["lat"], r["lon"]) in hits
                    and r.get("country") == hits[r["lat"], r["lon"]]["country"]
                ]
                if len(exact) != 1:
                    raise
                basis = "name_and_exact_address_coordinates"
                self.state.setdefault("street_evidence", {})[ident] = proof
                proof = receipt
                hits = {(exact[0]["lat"], exact[0]["lon"]): exact[0]}
            if not hits and key["kind"] == "stay":
                import math, re

                def canonical(text):
                    return norm(
                        re.sub(r"\b(du|de|the|des|la|le)\b", " ", text, flags=re.I)
                    )

                street = norm(re.sub(r"^\d+\s*,?\s*", "", address))
                streets = [
                    r
                    for r in proof["body"]
                    if r.get("type") == "ADDRESS"
                    and norm(r["name"]) == street
                    and (not country or r.get("country") == country)
                    and norm(key["city"]) in {norm(a["name"]) for a in r["areas"]}
                ]
                receipt = self.api.get(
                    "v1/geocode",
                    dict(text=key["name"] + ", " + key["city"], language="en"),
                )
                for r in receipt["body"]:
                    if (
                        r.get("type") == "PLACE"
                        and r.get("category", "").startswith("hotel_")
                        and canonical(r["name"]) == canonical(key["name"])
                        and r.get("zip")
                        and any(
                            s["country"] == r["country"]
                            and s.get("zip") == r["zip"]
                            and math.hypot(s["lat"] - r["lat"], s["lon"] - r["lon"])
                            < 0.0015
                            for s in streets
                        )
                    ):
                        hits[(r["lat"], r["lon"])] = r
                if len(hits) != 1:
                    raise
                basis = "hotel_name_variant_and_street"
                self.state.setdefault("street_evidence", {})[ident] = proof
                proof = receipt
            if len(hits) != 1:
                raise
            row = next(iter(hits.values()))
        if self.state["region"]["cities"][key["city"]]["timezone"] != row["tz"]:
            raise InvalidResponse("Location outside city timezone")
        self.state.setdefault("geocoding", {})[ident] = dict(
            receipt=proof,
            selected=row["id"],
            basis=basis,
            entrance_confirmed=False,
        )
        return dict(
            key,
            id=ident,
            latitude=row["lat"],
            longitude=row["lon"],
            source_url=proof["url"],
            checked_at=proof["checked_at"],
        )

    def country(self, ident):
        p = self.state["geocoding"][ident]
        return next(
            v.get("country") for v in p["receipt"]["body"] if v["id"] == p["selected"]
        )

    def zone(self, ident):
        p = self.state["geocoding"][ident]
        return ZoneInfo(
            next(v["tz"] for v in p["receipt"]["body"] if v["id"] == p["selected"])
        )


def discover(
    api, origin, destination, when, origin_country=None, country=None, stations=False
):
    a, pa = lookup(api, origin, origin, origin_country)
    b, pb = lookup(api, destination, destination, country)
    if stations:
        a, pa = lookup(api, stations[0], origin, origin_country, "station")
        b, pb = lookup(api, stations[1], destination, country, "station")
    local = ZoneInfo(a["tz"])
    if when.tzinfo is None:
        if (
            when.replace(tzinfo=local, fold=0).utcoffset()
            != when.replace(tzinfo=local, fold=1).utcoffset()
        ):
            raise ValueError("Ambiguous or missing local departure")
        when = when.replace(tzinfo=local)
    result = rail(api, a, b, when.astimezone(local))
    result["geocoding"] = [pa, pb]
    return result


def trip_request(trip, currency, budget, adults):
    from datetime import date

    origin, destination, start, end = trip
    return dict(
        id="live",
        origin_city=origin,
        destination_city=destination,
        start_date=start,
        end_date=end,
        nights=(date.fromisoformat(end) - date.fromisoformat(start)).days,
        adults=adults,
        currency=currency,
        budget_minor=budget,
        preferences=dict(pace="moderate", interests=[]),
        constraints=dict(
            required_place_ids=[],
            max_walking_minutes_per_day=None,
            min_departure_buffer_minutes=0,
        ),
        notes=None,
    )


def setup(job, settings, request, countries, times=None, stations=None):
    from .core.routing.exceptions import RoutingError

    api = client_for(job / "routes.sqlite", settings)
    cities = [request["origin_city"], request["destination_city"]]
    if norm(cities[0]) == norm(cities[1]):
        raise ValueError("Distinct city names required")
    settings["countries"] = dict(zip(cities, countries, strict=True))
    settings["cities"] = {}
    for city, country in settings["countries"].items():
        row, proof = lookup(api, city, city, country)
        settings["cities"][city] = dict(
            receipt=proof, selected=row["id"], timezone=row["tz"]
        )
    zone = settings["cities"][cities[1]]["timezone"]
    if request.setdefault("timezone", zone) != zone:
        raise ValueError("Destination timezone disagrees with geocoding")
    if times:
        settings["rail"] = {}
        for i, key in enumerate(("start_date", "end_date")):
            when = datetime.fromisoformat(request[key] + "T" + times[i])
            if when.tzinfo or when.second or when.microsecond:
                raise ValueError("Expected local departure HH:MM")
            order = 1 if i == 0 else -1
            try:
                bundle = discover(
                    api,
                    *cities[::order],
                    when,
                    *countries[::order],
                    stations[::order] if stations else None,
                )
                save(job / ("rail-" + digest(bundle) + ".json"), bundle)
                settings["rail"][key] = dict(
                    hash=digest(bundle),
                    connections=leads(bundle),
                    interchange_screening=bundle["interchange_screening"],
                    route_ids=[x["route_id"] for x in bundle["routes"]],
                    status="timetable_only_boarding_unconfirmed",
                )
            except RoutingError as exc:
                settings["rail"][key] = dict(unconfirmed=str(exc))


def replay_rail(file):
    bundle = load(file)
    if file.stem != "rail-" + digest(bundle):
        raise InvalidResponse("Changed rail archive")
    a, b = bundle["origin"], bundle["destination"]
    for row, receipt in zip([a, b], bundle["geocoding"], strict=True):
        if receipt["status"] != 200 or row not in receipt["body"]:
            raise InvalidResponse("Changed rail geocoding")
    req = RouteRequest(
        a["id"],
        b["id"],
        RoutingMode.MULTIMODAL,
        datetime.fromisoformat(bundle["requested"]),
    )
    screening = {}
    routes = parse(
        bundle["receipt"],
        req,
        Coordinates(a["lat"], a["lon"]),
        Coordinates(b["lat"], b["lon"]),
        "RAIL",
        screening=screening,
    )
    if bundle.get("interchange_screening", screening) != screening:
        raise InvalidResponse("Interchange evidence does not reproduce")
    if jsonable(routes) != bundle["routes"]:
        raise InvalidResponse("Rail evidence does not reproduce")
    return bundle


def main():
    import sys

    sys.stdout.reconfigure(errors="backslashreplace")
    if len(sys.argv) == 3 and sys.argv[1] == "--replay":
        from pathlib import Path

        print(CREDIT)
        result = replay_rail(Path(sys.argv[2]))
        print(json.dumps(leads(result), ensure_ascii=False, indent=2))
        print(
            json.dumps(
                result.get("interchange_screening", "Legacy schedule only"),
                ensure_ascii=False,
            )
        )
        return
    p = ArgumentParser()
    p.add_argument("origin")
    p.add_argument("destination")
    p.add_argument("--time", type=datetime.fromisoformat, required=True)
    p.add_argument("--origin-country")
    p.add_argument("--country")
    p.add_argument("--stations", nargs=2)
    p.add_argument("--online", action="store_true")
    args = p.parse_args()
    print(CREDIT)
    api = Transitous(online=args.online)
    result = discover(
        api,
        args.origin,
        args.destination,
        args.time,
        args.origin_country,
        args.country,
        args.stations,
    )
    path = ROOT / ("rail-" + digest(result) + ".json")
    save(path, result)
    print(json.dumps(leads(result), ensure_ascii=False, indent=2))
    print(json.dumps(result["interchange_screening"], ensure_ascii=False))
    print(
        path,
        "Schedule only. Confirm boarding deadlines, conditions and fares with carrier.",
        api.calls,
        api.hits,
    )


if __name__ == "__main__":
    main()
