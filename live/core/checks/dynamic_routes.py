"""Independent checks of transfers referenced by an itinerary."""

from collections import defaultdict
from zoneinfo import ZoneInfo

from ..routing.hsl import calculate_fares
from ..schemas import DynamicTransferEvent, Problem, parse_event


from ..base_checks.dynamic_routes import resolve_routes, check_route, walking_by_date


def validate_city_fragment(catalogs, request, evidence, start_location_id, items):
    """Check an ordered city-only fragment of transfers and visits independently of trip coverage."""
    from types import SimpleNamespace

    start_location = evidence.locations.resolve(start_location_id)
    if (
        start_location.city != request.destination_city
        or request.timezone != evidence.manifest["pilot"]["timezone"]
    ):
        raise ValueError(
            "City fragment must use the destination and timezone of the snapshot"
        )
    events = [parse_event(item, f"items[{i}]") for i, item in enumerate(items)]
    routes, errors = resolve_routes(
        catalogs, request, SimpleNamespace(items=events), evidence
    )
    if not events or len({event.id for event in events}) != len(events):
        errors.append(
            Problem("INVALID_FRAGMENT", "Fragment must contain distinct event IDs")
        )
    zone = ZoneInfo(request.timezone)
    place_by_id = {place.id: place for place in catalogs["places"].items}
    unknown, walking, visits_minor = [], defaultdict(float), 0
    location, previous_end = start_location_id, None
    for event in events:

        def fail(code, message):
            errors.append(Problem(code, message, object_id=event.id))

        if not event.start_at or not event.end_at or event.end_at <= event.start_at:
            fail(
                "INVALID_INTERVAL",
                "A city fragment requires a complete positive interval",
            )
            continue
        start, end = event.start_at.astimezone(zone), event.end_at.astimezone(zone)
        if previous_end and event.start_at < previous_end:
            fail("EVENT_OVERLAP", "Fragment events overlap or are out of order")
        previous_end = event.end_at
        if (
            not request.start_date <= start.date() <= request.end_date
            or event.day != (start.date() - request.start_date).days + 1
        ):
            fail(
                "EVENT_DAY",
                "Event date lies outside the scenario or disagrees with day",
            )
        if isinstance(event, DynamicTransferEvent):
            route = routes.get(event.id)
            if route is None:
                continue
            if location != route.origin_id:
                fail(
                    "LOCATION_DISCONTINUITY",
                    "Transfer does not begin at the previous location",
                )
            errs, missing = check_route(event, route, start, end, request)
            errors.extend(errs)
            unknown.extend(missing)
            for day, minutes in walking_by_date(route, zone):
                walking[day] += minutes
            location = route.destination_id
            continue
        place = place_by_id.get(event.reference_id) if event.type == "visit" else None
        if (
            place is None
            or place.city != request.destination_city
            or location != place.id
        ):
            fail(
                "LOCATION_DISCONTINUITY",
                "Visit must refer to a place at the current location",
            )
            continue
        if event.quantity != request.adults:
            fail("VISIT_REQUIREMENTS", "Visit quantity differs from group size")
        hours = next((h for h in place.opening_hours if h.date == start.date()), None)
        if hours is None or hours.status == "unknown":
            unknown.append(
                Problem(
                    "UNKNOWN_OPENING_HOURS", "Visit hours unknown", object_id=event.id
                )
            )
        elif not any(start >= i.start_at and end <= i.end_at for i in hours.intervals):
            fail("OUTSIDE_OPENING_HOURS", "Visit outside saved hours")
        if place.booking_required is not False or event.booking_id is not None:
            unknown.append(
                Problem(
                    "BOOKING_UNCONFIRMED",
                    "Fragment scope requires a visit without reservation",
                    object_id=event.id,
                )
            )
        if (
            place.price.amount_minor is None
            or place.price.includes_mandatory_fees is not True
            or place.price.price_kind not in {"listed", "free"}
        ):
            unknown.append(
                Problem(
                    "UNKNOWN_FULL_PRICE",
                    "Visit price is not confirmed",
                    object_id=event.id,
                )
            )
        elif (
            place.price.currency != request.currency
            or place.price.price_unit != "adult_visit"
        ):
            fail("INVALID_PRICE_UNIT", "Visit price is not applicable")
        else:
            visits_minor += place.price.amount_minor * request.adults
    limit = request.constraints.max_walking_minutes_per_day
    if limit is not None and any(minutes > limit for minutes in walking.values()):
        errors.append(Problem("WALKING_LIMIT", "Daily walking limit exceeded"))
    fare = (
        calculate_fares(tuple(routes.values()), evidence.fares, request.adults)
        if not errors
        else None
    )
    if fare is not None and fare["total_minor"] is None:
        unknown.append(Problem("UNKNOWN_CITY_FARE", fare["diagnostic"]))
    elif fare is not None and fare["status"] == "estimated":
        unknown.append(
            Problem(
                "ESTIMATED_CITY_FARE", "CITY cost estimated with regional fare estimate"
            )
        )
    if evidence.fares["currency"] != request.currency:
        errors.append(
            Problem(
                "INVALID_PRICE_UNIT", "CITY city fragment requires matching currency"
            )
        )
    total = None if errors or unknown else visits_minor + fare["total_minor"]
    if (
        total is not None
        and request.budget_minor is not None
        and total > request.budget_minor
    ):
        errors.append(
            Problem("BUDGET_EXCEEDED", "City fragment exceeds the request budget")
        )
    return {
        "scope": "city_fragment",
        "status": "failed" if errors else "incomplete" if unknown else "passed",
        "violations": [p.to_dict() for p in errors],
        "incomplete_data": [p.to_dict() for p in unknown],
        "total_minor": None if errors else total,
        "city_fares": fare,
        "walking_minutes_by_date": {
            day.isoformat(): minutes for day, minutes in sorted(walking.items())
        },
    }
