"""Normalize reviewed browser observations for the Finnish train and walking pilot."""

import json
import re
from argparse import ArgumentParser
from datetime import date
from decimal import Decimal
from pathlib import Path
from urllib.request import urlopen
from zoneinfo import ZoneInfo

from src.catalog import ConfiguredDataset, verify_location_links
from src.contracts import digest, jsonable
from src.routing.dataset import RoutingDataset
from src.routing.locations import LocationCatalog
from src.routing.service import RouteStore, RoutingService
from src.schedules import materialize_schedule
from src.schemas import CATALOG_KINDS, parse_catalog, parse_scenario

from .common import HOME, ROOT, load, save, session
from .draft import documents, verified
from .geo import geocode
from .rail import collect, services

LOCAL = ROOT / "infrastructure/valhalla/.local"


def money(text, index=0):
    amounts = re.findall(r"€\s*(\d+(?:[.,]\d{1,2})?)|(\d+(?:[.,]\d{1,2})?)\s*€", text)
    if not 0 <= index < len(amounts):
        raise ValueError(f"No price in {text[:50]}")
    return int(Decimal("".join(amounts[index]).replace(",", ".")) * 100)


def source(d, ref, *needles):
    key, index = ref
    if not re.fullmatch("[a-f0-9]{16}", key) or type(index) != int or index < 0:
        raise ValueError("Invalid live document reference")
    doc = documents(HOME / key)[index]
    page = verified(HOME / key, doc["proof"])
    text = " ".join(page["lines"])
    for token in needles:
        if token not in text:
            raise ValueError(f"{key} missing {token}")
    save(
        d / (key + str(index) + ".json"),
        {"proof": doc["proof"], "session": key, "required": needles},
    )
    return {
        "source_url": page["url"],
        "checked_at": page["checked_at"],
        "additional_sources": [],
        "notes": None,
    }, doc["lines"]


def price(amount, unit, kind="listed"):
    return {
        "amount_minor": amount,
        "currency": "EUR",
        "price_unit": unit,
        "price_kind": kind,
        "includes_mandatory_fees": None,
    }


def read_dataset(d):
    data = load(d / "dataset.json")
    docs = {k: parse_catalog(v, k) for k, v in data["catalogs"].items()}
    locations = LocationCatalog.load(d / "locations.json")
    verify_location_links(docs, locations)
    if (
        digest([data["catalogs"], load(d / "locations.json")])
        != data["manifest"]["hash"]
    ):
        raise ValueError("Catalog changed")
    return ConfiguredDataset(docs, locations, None, data["manifest"])


def prepare(d):
    cfg = load(d / "inputs.json")
    pilot = cfg["pilot"]
    start, end = pilot["departure_date"], pilot["return_date"]
    zone = pilot["timezone"]
    if (
        pilot["currency"] != "EUR"
        or pilot["rooms"] != 1
        or pilot["destination"] != "Helsinki"
    ):
        raise ValueError("Current planning policy supports Helsinki, EUR and one room")
    meta = {
        "schema_version": "0.3.0",
        "snapshot_id": "helsinki_live_" + d.name,
        "timezone": zone,
        "is_template": False,
    }
    catalogs = {k: dict(meta, items=[]) for k in CATALOG_KINDS}
    loc = {row["id"]: row for row in load(d / "locations.json")}

    def base(key):
        return {k: loc[key][k] for k in ("name", "city", "address")}

    for info in cfg["sources"]["stays"]:
        key = info["point"]
        hotel, page = source(d, info["page"], loc[key]["address"])

        def shown(day, page=page):
            dt = date.fromisoformat(day)
            return any(
                dt.isoformat() in line or dt.strftime("%b %d, %Y") in line
                for line in page.values()
            )

        if not shown(start) or not shown(end):
            raise ValueError("Search dates not evidenced")
        checkin, checkout = info["check_in_from"], info["check_out_until"]
        rules, _ = source(d, info["rules"], checkin, checkout)
        for i, j, k in info["rooms"]:
            if not (i < j < k and k - i <= 12) or any(
                "Fully booked" in page.get(n, "") for n in range(i, k + 1)
            ):
                raise ValueError("Invalid room block")
            room = page[i].split('"')[1]
            cap = int(re.search(r"\b(\d+) (?:people|adults|guests)", page[j])[1])
            rate = money(page[k])
            catalogs["stays"]["items"].append(
                dict(
                    base(key),
                    **hotel,
                    id=info.get("prefix", "room") + str(i),
                    check_in_date=start,
                    check_out_date=end,
                    check_in_from=checkin,
                    check_out_until=checkout,
                    room_type=room,
                    room_capacity_adults=cap,
                    requested_adults=pilot["adults"],
                    requested_rooms=1,
                    breakfast_included=None,
                    luggage_storage_available=None,
                    price=price(rate, "stay_offer"),
                    availability_status="unknown",
                    original_fields={
                        "location_id": key,
                        "accommodation_type": "hotel",
                        "inventory_verified": False,
                        "price_basis": "advertised FROM for dates, occupancy and final total unknown",
                        "rules": rules["source_url"],
                    },
                )
            )
            catalogs["stays"]["items"][-1]["notes"] = (
                "Advertised FROM only, final party price unconfirmed."
            )
    for kind in ("places", "food"):
        for info in cfg["sources"][kind]:
            key = info["point"]
            src, lines = source(d, info["page"], loc[key]["address"])
            h = jsonable(
                materialize_schedule(
                    info["schedule"],
                    date.fromisoformat(start),
                    date.fromisoformat(end),
                    ZoneInfo(zone),
                )
            )
            if kind == "food":
                menu, lines = (
                    source(d, info["menu"], *info["evidence"])
                    if info.get("hours_in_menu")
                    else source(d, info["menu"])
                )
            if not info.get("hours_in_menu"):
                source(d, info["page"], *info["evidence"])
            amount = money(lines[info["amount_line"]], info.get("amount_index", 0))
            item = dict(
                base(key),
                **src,
                id=key,
                recommended_duration_minutes=None,
                opening_hours=h,
            )
            if kind == "places":
                item.update(
                    category=info["category"],
                    ticket_required=True,
                    booking_required=None,
                    price=price(amount, "adult_visit"),
                    availability_status="unknown",
                    original_fields={
                        "visit_type": info["visit_type"],
                        "environment": info["environment"],
                    },
                )
            else:
                item.update(
                    meal_types=info["meal_types"],
                    price_basis=info["basis"],
                    reservation_required=None,
                    price=price(amount, "adult_meal", "estimated"),
                    original_fields={
                        "food_type": "cafe",
                        "cuisine": None,
                        "menu": menu["source_url"],
                    },
                )
            catalogs[kind]["items"].append(item)
    for direction, window in zip(("outbound", "return"), cfg["windows"], strict=True):
        timetable = load(d / (direction + ".json"))
        codes = cfg["stations"]
        if timetable["day"] != (start if direction == "outbound" else end) or [
            timetable["a"],
            timetable["b"],
        ] != (codes if direction == "outbound" else codes[::-1]):
            raise ValueError("Wrong service scope")

        def station(code):
            return dict(id=code, **base(code))

        for name, a, b in sorted(services(timetable, zone), key=lambda t: t[1]):
            if not window[0] <= a.hour < window[1]:
                continue
            ref = cfg["references"][direction]
            if money(ref["excerpt"]) != ref["amount_minor"] or not ref[
                "url"
            ].startswith("https://"):
                raise ValueError("Unsupported rail estimate")
            catalogs["transport"]["items"].append(
                {
                    "id": "train" + name,
                    "name": name,
                    "mode": "train",
                    "direction": direction,
                    "service_date": str(a.date()),
                    "from_station": station(timetable["a"]),
                    "to_station": station(timetable["b"]),
                    "departure_at": a.isoformat(),
                    "arrival_at": b.isoformat(),
                    "seat_class": None,
                    "price": price(ref["amount_minor"], "adult_ticket", "estimated"),
                    "availability_status": "unknown",
                    "source_url": timetable["url"],
                    "checked_at": timetable["checked"],
                    "additional_sources": [],
                    "notes": "Train time from Fintraffic. Estimated fare using route average, no inventory or fare confirmation.",
                    "original_fields": {
                        "carrier": "VR",
                        "route_number": name,
                        "price_reference": ref,
                    },
                }
            )
    graph = RoutingDataset.load(LOCAL / "manifest.json")
    with urlopen("http://127.0.0.1:8002/status", timeout=6) as r:
        status = json.load(r)
    routing = {
        "valhalla_version": graph.valhalla_version,
        "osm_sha256": graph.osm_sha256,
        "gtfs_sha256": graph.gtfs_sha256,
        "tileset_last_modified": status["tileset_last_modified"],
        "gtfs_imported_from": str(min(graph.imported_service_dates)),
        "gtfs_imported_until": str(max(graph.imported_service_dates)),
    }
    save(
        d / "dataset.json",
        {
            "catalogs": catalogs,
            "manifest": {
                "dataset_id": meta["snapshot_id"],
                "pilot": pilot,
                "routing": routing,
                "hash": digest([catalogs, list(loc.values())]),
            },
        },
    )
    return read_dataset(d)


def locate(d):
    points = load(d / "inputs.json")["points"]
    rows = geocode(
        points,
        [
            LOCAL / "catalog_osm_features.jsonl",
            LOCAL / "catalog_osm_subset_features.jsonl",
        ],
    )
    save(d / "locations.json", rows)
    dataset = prepare(d)
    checked = []
    graph = RoutingDataset.load(LOCAL / "manifest.json")
    for row in rows:
        svc = RoutingService(
            dataset.locations,
            graph,
            RouteStore(d / "locate.sqlite"),
            city=row["city"],
            timezone_name=dataset.manifest["pilot"]["timezone"],
        )
        checked.append(jsonable(svc.validate_location(row["id"])))
    save(d / "locate.json", checked)
    if any(x["status"] != "matched" for x in checked):
        raise ValueError("Unmatched OSM location")


def main():
    parser = ArgumentParser()
    parser.add_argument("inputs", type=Path)
    args = parser.parse_args()
    cfg = load(args.inputs)
    d = session()
    print(d, flush=True)
    save(d / "inputs.json", cfg)
    p = cfg["pilot"]
    collect(d, *cfg["stations"], p["departure_date"], p["return_date"])
    locate(d)
    request = dict(cfg["request"], snapshot_id="helsinki_live_" + d.name)
    parse_scenario(request)
    save(d / "first.json", request)


if __name__ == "__main__":
    main()
