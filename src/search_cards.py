"""Model-facing catalog cards. Authoritative rows stay in the tool journal."""

from datetime import timedelta
from itertools import zip_longest


def _money(amount, currency):
    whole, fraction = divmod(abs(amount), 100)
    sign = "-" if amount < 0 else ""
    return f"{sign}{whole}.{fraction:02d} {currency}"


def price_display(price, adults):
    if price is None:
        return None
    amount = price.get("amount_minor", price.get("amount_kopecks"))
    currency, unit = price["currency"], price["price_unit"]
    unit_label = {"adult_ticket": "adult", "adult_visit": "adult", "adult_meal": "person",
                  "stay_offer": "offer", "room_night": "room/night", "person_trip": "person/trip",
                  "group_trip": "group/trip", "group_storage": "group/storage", "vehicle_trip": "vehicle/trip"}.get(unit, unit)
    result = {"amount": None if amount is None else f"{_money(amount, currency)}/{unit_label}",
              "kind": price["price_kind"], "mandatory_fees_included": price["includes_mandatory_fees"]}
    if price.get("group_size_adults") is not None:
        result["quoted_adults"] = price["group_size_adults"]
    if unit in {"adult_ticket", "adult_visit", "adult_meal", "person_trip"}:
        result["group"] = None if amount is None else f"{_money(amount * adults, currency)}/group ({adults} adults)"
    return result


def category_tags(category):
    return [tag.strip() for tag in category.split(";") if tag.strip()] if category else []


def spread_departures(rows, width):
    """Interleave equal-sized chronological bands independently of requested page length."""
    ordered = sorted(rows, key=lambda r: (r.get("departure_at") or "", r["id"]))
    bands = [ordered[i*len(rows)//width:(i+1)*len(rows)//width] for i in range(width)]
    return [r for batch in zip_longest(*bands) for r in batch if r is not None]


def distinct_stays_first(rows):
    seen = set()
    first, other = [], []
    for row in rows:
        point = row["original_fields"].get("location_id") or row["id"]
        (other if point in seen else first).append(row)
        seen.add(point)
    return first + other


def search_index(kind, rows, request):
    """Transient navigation only. Offsets refer to exactly this filtered ordering."""
    guide = ("Use the same search with the indicated offset to load a page before choosing. "
             "IDs already in cards need no get_item. Index alone is not evidence.")
    index = dict(guide=guide, rows=[])
    if kind == "stays":
        groups = {}
        for i, row in enumerate(rows):
            point = row["original_fields"].get("location_id") or row["id"]
            groups.setdefault(point, []).append((i, row))
        index["columns"] = ["name", "rates", "first_offset", "min_known_price", "min_price_offset"]
        for group in groups.values():
            first, row = group[0]
            quotes = [(r["price"]["amount_minor"], i, r) for i, r in group
                      if r.get("price") and r["price"].get("amount_minor") is not None]
            _, offset, best = min(quotes, default=(None, None, None))
            label = price_display(best["price"], request.adults)["amount"] if best else None
            index["rows"].append([row["name"], len(group), first, label, offset])
        return index
    if kind == "transport":
        index["columns"] = ["offset", "id", "direction", "mode", "date", "dep", "arr", "price_minor", "currency", "unit"]
        index["guide"] += " Allow last-day visits, meals, travel and departure buffer before return."

        def local(value, day):
            return value[11:16] if value and value[:10] == day and value[16:19] == ":00" else value

        for i, row in enumerate(rows):
            day = row["service_date"]
            label = row.get("price") or {}
            index["rows"].append([i, row["id"], row["direction"], row["mode"], day,
                                  local(row["departure_at"], day), local(row["arrival_at"], day),
                                  label.get("amount_minor"), label.get("currency"), label.get("price_unit")])
        index["shared"] = {}
        for pos in (9, 8, 4, 3, 2):
            if len({r[pos] for r in index["rows"]}) == 1:
                index["shared"][index["columns"].pop(pos)] = index["rows"][0][pos]
                for r in index["rows"]:
                    r.pop(pos)
        return index
    from .planning_memory import hours
    days = [(request.start_date+timedelta(days=i)).isoformat()
            for i in range((request.end_date-request.start_date).days+1)]
    index["columns"] = ["offset", "id", "name", "type", "price", "minutes", *days]
    for i, row in enumerate(rows):
        card = search_card(kind, row, request, pilot=True)
        index["rows"].append([i, row["id"], row["name"], card.get("category") or card.get("food_type"),
                              (card["price"] or {}).get("amount"), card["duration_minutes"], *hours(card, days)])
    return index


def _pick(row, *fields):
    return {name: row.get(name) for name in fields}


def _windows(row, request):
    saved = {entry["date"]: entry for entry in row.get("opening_hours", ())}
    result = {}
    for offset in range((request.end_date - request.start_date).days + 1):
        day = (request.start_date + timedelta(days=offset)).isoformat()
        entry = saved.get(day)
        result[day] = ([[slot["start_at"], slot["end_at"]] for slot in entry["intervals"]]
                       if entry and entry["status"] == "open" else entry["status"] if entry else "unknown")
    return result


def search_card(kind, row, request, *, pilot=False, walk_in=False):
    original = row.get("original_fields", {})
    card = _pick(row, "id", "name")
    card["price"] = price_display(row.get("price"), request.adults)
    if kind == "transport":
        card.update(_pick(row, "mode", "direction", "service_date", "departure_at", "arrival_at", "availability_status"))
        card.update(carrier=original.get("carrier"), connections=original.get("connection_services"))
        card["from_id"] = row["from_station"]["id"]
        card["to_id"] = row["to_station"]["id"]
        if pilot:
            card.update(baggage_included=None, refundable=None)
        else:
            card["seat_class"] = row["seat_class"]
    elif kind == "stays":
        card["offer_id"] = card.pop("id")
        card.update(_pick(row, "room_type", "room_capacity_adults", "requested_adults", "requested_rooms",
                          "check_in_date", "check_out_date", "check_in_from", "check_out_until",
                          "availability_status", "breakfast_included", "luggage_storage_available"))
        card.update(location_id=original.get("location_id") if pilot else row["id"],
                    accommodation_type=original.get("accommodation_type"),
                    amenities=original.get("amenities"), free_cancellation=original.get("free_cancellation"))
    elif kind in {"places", "food"}:
        card["location_id"] = row["id"]
        card["opening_hours"] = _windows(row, request)
        card["duration_minutes"] = row["recommended_duration_minutes"]
        if kind == "places":
            card.update(_pick(row, "category", "ticket_required", "booking_required", "availability_status"))
            card["tags"] = category_tags(row["category"])
            card["description"] = row.get("notes")
        else:
            card.update(_pick(row, "meal_types", "price_basis", "reservation_required"))
            card.update(cuisine=original.get("cuisine"), food_type=original.get("food_type"),
                        service_notes=original.get("service_notes"))
            if walk_in:
                card["snapshot_policy"] = "walk-in"
    else:
        card.update(_pick(row, "from_id", "to_id", "mode", "applicable_date", "duration_minutes",
                          "walking_minutes", "availability_status", "departure_windows"))
    return card

