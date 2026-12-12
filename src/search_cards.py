"""Model-facing catalog cards. Authoritative rows stay in the tool journal."""

from datetime import timedelta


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

