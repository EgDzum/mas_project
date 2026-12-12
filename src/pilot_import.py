"""Deterministic, read-only Excel import for the Helsinki pilot."""

from collections import Counter
from datetime import date, datetime, time
from decimal import Decimal, InvalidOperation
from hashlib import sha256
import json
import math
from pathlib import Path
from urllib.parse import parse_qs, urlsplit

from .catalog import verify_location_links
from .catalog_excel import scratch, strict_json
from .contracts import jsonable
from .evidence import local_zone, valid_url
from .fares import parse_fare
from .routing.locations import LocationCatalog
from .schedules import materialize_schedule
from .schemas import CURRENCIES, PILOT_CATALOG_VERSION, SchemaError, parse_catalog


IMPORTER_VERSION = "1.0.0"
HEADERS = {
    "places": "id name category city address visit_type additional_info recommended_duration_minutes opening_hours price_per_person currency price_kind ticket_required booking_required environment source_url checked_at",
    "foods": "id name food_type city address cuisine meal_types opening_hours average_price_per_person currency price_kind price_basis recommended_duration_minutes rating review_count additional_info source_url checked_at service_notes",
    "stays": "id name accommodation_type city address location_id check_in_date check_out_date check_in_from check_out_until room_type room_capacity available_rooms price_total breakfast_included free_cancellation rating review_count source_url additional_info amenities currency",
    "transport": "id transport_type carrier route_number departure_city departure_station departure_location_id arrival_city arrival_station arrival_location_id departure_datetime arrival_datetime price_per_person source_url currency",
    "locations": "id name kind city address latitude longitude source_url checked_at",
    "fares": "id operator ticket_type zones passenger_type validity_minutes price_per_person currency valid_from valid_until additional_info source_url checked_at",
}
SHEETS = dict(places="Places", foods="Foods", stays="Stays", transport="Transport", locations="Locations", fares="Fares")
NULLABLE = set("visit_type additional_info opening_hours price_kind price_per_person average_price_per_person price_total price_basis service_notes rating review_count available_rooms breakfast_included free_cancellation booking_required ticket_required check_in_from check_out_until valid_until".split())
INTEGERS = dict(recommended_duration_minutes=1, review_count=0, room_capacity=1, available_rooms=0, validity_minutes=1)
BOOLEANS = {"ticket_required", "booking_required", "breakfast_included", "free_cancellation"}
LIMITS = {"latitude": (-90, 90), "longitude": (-180, 180)}
PRICE_COLS = dict(places="price_per_person", foods="average_price_per_person", stays="price_total", transport="price_per_person", fares="price_per_person")
UNITS = dict(places="adult_visit", foods="adult_meal", stays="stay_offer", transport="adult_ticket", fares="adult_ticket")
LIMITATIONS = (
    "Hotel room counts are unverified observations. Offers can share inventory; counts must not be added.",
    "Booking.com Genius eligibility is unknown without source evidence. Booking URLs are stripped of query and fragment.",
    "The Cozy Studio Near The City listing is not independently linked to Trumpettitie 6.",
    "Intercity fares are search prices for one adult. Seat inventory, transfer-leg times and booking are unconfirmed.",
    "Food prices are estimates. HSL products are searchable; no fare cap, purchase or itinerary optimization is modeled.",
    "No Helsinki city transfers, reference plan, or evaluation profile are supplied.",
)


def _date(value):
    if isinstance(value, datetime) and value.time() == time.min and value.tzinfo is None:
        value = value.date()
    if type(value) is date:
        return value.isoformat()
    if not isinstance(value, str) or date.fromisoformat(value).isoformat() != value:
        raise ValueError("expected YYYY-MM-DD or an Excel date")
    return value


def _timestamp(value, zone=None):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace("Z", "+00:00"))
    if not isinstance(value, datetime):
        raise ValueError("expected timestamp")
    if value.utcoffset() is None:
        if zone is None:
            raise ValueError("expected a timezone offset")
        first, second = value.replace(tzinfo=zone), value.replace(tzinfo=zone, fold=1)
        if first.utcoffset() != second.utcoffset():
            raise ValueError("ambiguous or nonexistent local datetime")
        return first.isoformat(timespec="minutes" if not value.second and not value.microsecond else "auto")
    if zone is not None:
        localized = value.astimezone(zone)
        if localized.replace(tzinfo=None) != value.replace(tzinfo=None):
            raise ValueError("timestamp offset does not match the dataset timezone")
    return value.isoformat()


def _local_time(value):
    if isinstance(value, str):
        if len(value) != 5:
            raise ValueError("expected HH:MM")
        return time.fromisoformat(value).strftime("%H:%M")
    if type(value) is time and value.tzinfo is None and not (value.second or value.microsecond):
        return value.strftime("%H:%M")
    raise ValueError("expected HH:MM or Excel time")


def _minor(value):
    if type(value) not in {int, float, Decimal}:
        raise ValueError("expected numeric nonnegative price")
    try:
        amount = Decimal(str(value)) * 100
        if not amount.is_finite() or amount < 0 or amount != amount.to_integral_value():
            raise ValueError("price must be nonnegative and have at most two decimal places")
        return int(amount)
    except InvalidOperation as exc:
        raise ValueError("invalid monetary amount") from exc


def _cell(kind, key, value, zone):
    if value is None or isinstance(value, str) and value.strip().casefold() in {"", "null"}:
        if key in NULLABLE and (kind != "fares" or key not in {"price_per_person"}):
            return None
        raise ValueError("required value missing")
    if key == PRICE_COLS.get(kind):
        return _minor(value)
    if key == "opening_hours":
        if not isinstance(value, str):
            raise ValueError("expected a JSON text cell")
        return strict_json(value)
    if key in ("departure_datetime", "arrival_datetime"):
        return _timestamp(value, zone)
    if key in ("check_in_from", "check_out_until"):
        return _local_time(value)
    if key in ("check_in_date", "check_out_date", "valid_from", "valid_until", "checked_at"):
        if key == "checked_at" and kind == "places" and (isinstance(value, datetime) or isinstance(value, str) and "T" in value):
            return _timestamp(value)
        return _date(value)
    if key in BOOLEANS:
        if type(value) is not bool:
            raise ValueError("expected an Excel boolean")
    elif key in INTEGERS:
        if type(value) is not int or value < INTEGERS[key]:
            raise ValueError(f"expected integer >= {INTEGERS[key]}")
    elif key in LIMITS or key == "rating":
        minimum, maximum = LIMITS.get(key, (0, 10 if kind == "stays" else 5))
        if type(value) not in {int, float} or not math.isfinite(value) or not minimum <= value <= maximum:
            raise ValueError(f"expected finite number in [{minimum}, {maximum}]")
    else:
        if not isinstance(value, str) or value != value.strip():
            raise ValueError("expected text without surrounding whitespace")
        if key == "source_url" and not valid_url(value):
            raise ValueError("expected valid HTTP(S) URL")
        if key == "currency" and value not in CURRENCIES:
            raise ValueError("expected EUR or RUB")
    return value


def _read_book(path, kind, zone):
    from openpyxl import load_workbook

    workbook = load_workbook(path, read_only=True, data_only=False)
    try:
        if workbook.sheetnames != [SHEETS[kind]]:
            raise SchemaError(path.name, f"expected one sheet named {SHEETS[kind]}")
        rows = workbook.active.iter_rows()
        headers = tuple(HEADERS[kind].split())
        if tuple(c.value for c in next(rows, ())) != headers:
            raise SchemaError(path.name, f"expected exact header order: {', '.join(headers)}")
        items, missing, string_null = {}, Counter(), Counter()
        for number, cells in enumerate(rows, start=2):
            if all(c.value is None for c in cells):
                continue
            data = {}
            for key, cell in zip(headers, cells, strict=True):
                try:
                    if cell.data_type in {"f", "e"}:
                        raise ValueError("formulas and Excel errors are not data")
                    data[key] = _cell(kind, key, cell.value, zone)
                    if data[key] is None:
                        missing[key] += 1
                        if isinstance(cell.value, str) and cell.value.strip().casefold() == "null":
                            string_null[key] += 1
                except ValueError as exc:
                    raise SchemaError(f"{path.name}:{SHEETS[kind]}!{number}.{key}", str(exc)) from exc
            if data["id"] in items:
                raise SchemaError(f"{path.name}:{number}.id", f"duplicate ID {data['id']}")
            items[data["id"]] = data
        if not items:
            raise SchemaError(path.name, "catalog is empty")
        return [items[id] for id in sorted(items)], {"missing": dict(missing), "string_null": dict(string_null)}
    finally:
        workbook.close()


def _price(row, kind, currency, path):
    if row["currency"] != currency:
        raise SchemaError(path, f"price currency must match dataset currency {currency}")
    amount = row[PRICE_COLS[kind]]
    price_kind = row.get("price_kind") if kind in {"foods", "places"} else "listed" if amount is not None else "unknown"
    if price_kind is None and amount is None:
        price_kind = "unknown"
    if price_kind not in {"unknown", "listed", "estimated", "free"} or ((amount is None) != (price_kind == "unknown")):
        raise SchemaError(path, "price_kind must match the source amount; use unknown for missing prices")
    return dict(amount_minor=amount, currency=currency, price_unit=UNITS[kind], price_kind=price_kind,
                includes_mandatory_fees=True if price_kind == "free" else None)


def _pick(row, *fields):
    return {f: row[f] for f in fields}


def _normalize(row, kind, pilot, zone):
    path = f"{kind}[{row['id']}]"
    start, end = date.fromisoformat(pilot["departure_date"]), date.fromisoformat(pilot["return_date"])
    if kind == "locations":
        return row
    price = _price(row, kind, pilot["currency"], path)
    if kind == "fares":
        result = {k: v for k, v in row.items() if k not in {"price_per_person", "currency"}}
        result["price"] = price
        parse_fare(result, path)
        return result

    checked = row.get("checked_at")
    data = dict(id=row["id"], price=price, source_url=row["source_url"], checked_at=checked if checked and "T" in checked else None,
                notes=row.get("additional_info"), additional_sources=[])
    raw = {}
    if checked and "T" not in checked:
        raw["checked_at_date"] = checked
    if kind in {"places", "foods"}:
        schedule = row["opening_hours"]
        data.update(_pick(row, "name", "city", "address", "recommended_duration_minutes"),
                    opening_hours=jsonable(materialize_schedule(schedule, start, end, zone, f"{path}.opening_hours")))
        raw["opening_hours"] = schedule
        if kind == "places":
            data.update(_pick(row, "category", "ticket_required", "booking_required"), availability_status="unknown")
            raw.update(_pick(row, "visit_type", "environment"))
        else:
            data.update(meal_types=[v.strip() for v in row["meal_types"].split(",")],
                        price_basis=row["price_basis"], reservation_required=None)
            raw.update(_pick(row, "food_type", "cuisine", "rating", "review_count", "service_notes"))
    elif kind == "stays":
        url = urlsplit(row["source_url"])
        query = parse_qs(url.query, keep_blank_values=True)
        adults, rooms = pilot["adults"], pilot["rooms"]
        scope = {"group_adults": str(adults), "no_rooms": str(rooms), "checkin": start.isoformat(), "checkout": end.isoformat()}
        if any(query.get(key) != [expected] for key, expected in scope.items()):
            raise SchemaError(path, "booking search URL does not substantiate the configured occupancy and dates")
        if row["check_in_date"] != start.isoformat() or row["check_out_date"] != end.isoformat():
            raise SchemaError(path, "hotel dates differ from the pilot dates")
        data.update(_pick(row, "name", "city", "address", "check_in_date", "check_out_date", "check_in_from", "check_out_until", "room_type", "breakfast_included"),
                    room_capacity_adults=row["room_capacity"], requested_adults=adults, requested_rooms=rooms,
                    luggage_storage_available=None, availability_status="unknown", source_url=url._replace(query="", fragment="").geturl())
        raw.update(_pick(row, "location_id", "accommodation_type", "amenities", "free_cancellation", "rating", "review_count"),
                   reported_available_rooms=row["available_rooms"], inventory_verified=False, genius_eligibility=None)
    else:
        depart, arrive = (datetime.fromisoformat(row[k]) for k in ("departure_datetime", "arrival_datetime"))
        if depart >= arrive:
            raise SchemaError(path, "arrival must be after departure (supply its actual calendar date)")
        direction_key = row["departure_city"], row["arrival_city"]
        outbound = pilot["origin"], pilot["destination"]
        direction = {outbound: "outbound", outbound[::-1]: "return"}.get(direction_key)
        if direction is None or depart.date() != (start if direction == "outbound" else end):
            raise SchemaError(path, "intercity direction or departure date differs from the pilot")
        def station(prefix):
            return dict(id=row[prefix+"_location_id"], city=row[prefix+"_city"], name=row[prefix+"_station"], address=None)
        data.update(name=row["route_number"], mode=row["transport_type"], direction=direction, service_date=depart.date().isoformat(),
                    from_station=station("departure"), to_station=station("arrival"), departure_at=row["departure_datetime"],
                    arrival_at=row["arrival_datetime"], seat_class=None, availability_status="unknown")
        services = [v.strip() for v in row["route_number"].split("\u2192")]
        raw.update(_pick(row, "carrier", "route_number"), connection_services=services if len(services) > 1 else None)
    data["original_fields"] = raw
    return data


def convert(source, config):
    pilot = config["pilot"]
    zone = local_zone(pilot["timezone"])
    start, end = date.fromisoformat(pilot["departure_date"]), date.fromisoformat(pilot["return_date"])
    if start >= end or (end - start).days != pilot["nights"] or pilot["origin"] == pilot["destination"]:
        raise ValueError("Invalid pilot dates, nights or cities")
    base = dict(schema_version=PILOT_CATALOG_VERSION, snapshot_id=config["dataset_id"], is_template=False, timezone=pilot["timezone"])
    files, audit, counts, hashes, parsed = {}, {}, {}, {}, {}
    for kind in HEADERS:
        path = source / f"{kind}_catalog.xlsx"
        input_hash = sha256(path.read_bytes()).hexdigest()
        rows, audit[kind] = _read_book(path, kind, zone)
        if sha256(path.read_bytes()).hexdigest() != input_hash:
            raise ValueError(f"Source workbook changed while importing: {path.name}")
        hashes[path.name], counts[kind] = input_hash, len(rows)
        items = [_normalize(row, kind, pilot, zone) for row in rows]
        key = "food" if kind == "foods" else kind
        if kind in {"locations", "fares"}:
            files[key] = items
        else:
            files[key] = dict(base, items=items)
            parsed[key] = parse_catalog(files[key], key)
        if kind in PRICE_COLS:
            audit[kind]["price_kinds"] = dict(Counter(item["price"]["price_kind"] for item in items))
        if kind == "stays":
            audit[kind].update(reported_room_counts=dict(Counter(r["available_rooms"] for r in rows if r["available_rooms"] is not None)),
                               booking_session_urls=sum("sid" in parse_qs(urlsplit(r["source_url"]).query) for r in rows),
                               unconfirmed_inventory=len(rows), unknown_genius_eligibility=len(rows))
        if kind == "transport":
            audit[kind].update(overnight=sum(r["arrival_at"][:10] != r["departure_at"][:10] for r in items),
                               connection_labels=sum(bool(r["original_fields"]["connection_services"]) for r in items))
        if kind in {"places", "foods"}:
            audit[kind]["pilot_schedule_days"] = dict(Counter(d["status"] for item in items for d in item["opening_hours"]))
    locations = LocationCatalog.from_rows(files["locations"])
    links = verify_location_links(parsed, locations)
    serialized = {f"{name}.json": _serialize(value) for name, value in files.items()}
    manifest = {"dataset_id": config["dataset_id"], "schema_version": PILOT_CATALOG_VERSION, "importer_version": IMPORTER_VERSION,
                "pilot": pilot, "source_sha256": hashes, "catalog_sha256": {name: sha256(value).hexdigest() for name, value in serialized.items()},
                "record_counts": counts, "total_records": sum(counts.values()), "resolved_location_links": links,
                "routing": config["routing"], "audit": audit, "limitations": LIMITATIONS}
    serialized["manifest.json"] = _serialize(manifest)
    return serialized


def _serialize(value):
    return (json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False) + "\n").encode("utf-8")


def import_snapshot(source, output, config, *, check=False):
    source, output = Path(source).resolve(), Path(output).resolve()
    if output.is_relative_to(source) or source.is_relative_to(output):
        raise ValueError("Snapshot and input must be separate directories")
    payloads = convert(source, config)
    if check or output.exists():
        if not output.is_dir() or {p.name for p in output.iterdir()} != set(payloads) or any(
            (output / name).read_bytes() != content for name, content in payloads.items()
        ):
            raise ValueError(f"Snapshot differs: {output}. Import into a new directory to review changes.")
    else:
        output.parent.mkdir(parents=True, exist_ok=True)
        with scratch(output.parent) as staged:
            snapshot = staged / "snapshot"
            snapshot.mkdir()
            for name, content in payloads.items():
                (snapshot / name).write_bytes(content)
            snapshot.rename(output)
    return json.loads(payloads["manifest.json"])
