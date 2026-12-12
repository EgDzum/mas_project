"""Independent checks of transfers referenced by an itinerary."""

from datetime import datetime, time, timedelta, timezone
from collections import defaultdict
from zoneinfo import ZoneInfo

from ..routing.evidence import MODES
from ..routing.exceptions import RoutingError
from ..routing.models import RouteStatus
from ..routing.hsl import calculate_fares
from ..schemas import DynamicTransferEvent, PILOT_CATALOG_VERSION, Problem, parse_event


def resolve_routes(catalogs, request, plan, evidence):
    routes, errors = {}, []
    for event in plan.items:
        if event.type != "transfer":
            continue
        if not isinstance(event, DynamicTransferEvent):
            if catalogs["transfers"].schema_version == PILOT_CATALOG_VERSION:
                errors.append(Problem("DYNAMIC_ROUTE_REQUIRED", "Pilot transfers require saved route evidence", object_id=event.id))
            continue
        if evidence is None or evidence.manifest["dataset_id"] != request.snapshot_id:
            errors.append(Problem("ROUTE_EVIDENCE_MISSING", "Trusted route store for this snapshot is required", object_id=event.id))
            continue
        if event.id in routes:
            errors.append(Problem("DUPLICATE_EVENT_ID", "Dynamic transfer event ID is duplicated", object_id=event.id))
            continue
        try:
            routes[event.id] = evidence.resolve(event.reference_id)
        except RoutingError as exc:
            errors.append(Problem(exc.code.upper(), str(exc), object_id=event.id))
    return routes, errors


def check_route(event, route, start, end, request):
    errors, unknown = [], []

    def fail(code, message):
        errors.append(Problem(code, message, object_id=event.id))

    if (route.origin_id, route.destination_id) != (event.origin_id, event.destination_id):
        fail("ROUTE_ENDPOINTS", "Transfer endpoints or direction differ from the saved route")
    if route.requested_mode != MODES[event.mode]:
        fail("ROUTE_MODE", "Transfer mode differs from the saved request")
    if event.quantity != request.adults:
        fail("WRONG_QUANTITY", "City transfer quantity must equal the number of adults")
    if route.departure_at is None or route.departure_at.astimezone(timezone.utc) != start.astimezone(timezone.utc):
        fail("ROUTE_DEPARTURE", "Transfer must start at the saved departure instant")
    elapsed = (end.astimezone(timezone.utc) - start.astimezone(timezone.utc)).total_seconds()
    if (route.arrival_at is None or elapsed < route.duration_seconds - 0.0000005
            or end.astimezone(timezone.utc) < route.arrival_at.astimezone(timezone.utc)):
        fail("ROUTE_TOO_SHORT", "Transfer ends before the saved arrival or travel duration")
    if route.status == RouteStatus.WALKING_LIMIT_EXCEEDED:
        fail("ROUTE_WALKING_LIMIT", "Saved route exceeds its walking constraints")
    elif route.status not in {RouteStatus.OK, RouteStatus.WALK_ONLY}:
        unknown.append(Problem("ROUTE_UNCONFIRMED", f"Route status: {route.status}", object_id=event.id))
    if route.walking_duration_seconds is None:
        unknown.append(Problem("UNKNOWN_WALKING", "Saved walking duration is unknown", object_id=event.id))
    return errors, unknown


def walking_by_date(route, zone):
    """Use an upper bound per civil day when walking times inside a ride are unavailable."""
    if route.walking_duration_seconds is None or route.departure_at is None or route.arrival_at is None:
        return
    begin = route.departure_at.astimezone(timezone.utc)
    end = route.arrival_at.astimezone(timezone.utc)
    while begin < end:
        day = begin.astimezone(zone).date()
        midnight = datetime.combine(day + timedelta(days=1), time.min, zone).astimezone(timezone.utc)
        stop = min(end, midnight)
        yield day, min(route.walking_duration_seconds, (stop - begin).total_seconds()) / 60
        begin = stop


def validate_city_fragment(catalogs, request, evidence, start_location_id, items):
    """Check an ordered city-only fragment of transfers and visits independently of trip coverage."""
    from types import SimpleNamespace

    start_location = evidence.locations.resolve(start_location_id)
    if start_location.city != request.destination_city or request.timezone != evidence.manifest["pilot"]["timezone"]:
        raise ValueError("City fragment must use the destination and timezone of the snapshot")
    events = [parse_event(item, f"items[{i}]") for i, item in enumerate(items)]
    routes, errors = resolve_routes(catalogs, request, SimpleNamespace(items=events), evidence)
    if not events or len({event.id for event in events}) != len(events):
        errors.append(Problem("INVALID_FRAGMENT", "Fragment must contain distinct event IDs"))
    zone = ZoneInfo(request.timezone)
    place_by_id = {place.id: place for place in catalogs["places"].items}
    unknown, walking, visits_minor = [], defaultdict(float), 0
    location, previous_end = start_location_id, None
    for event in events:
        def fail(code, message):
            errors.append(Problem(code, message, object_id=event.id))

        if not event.start_at or not event.end_at or event.end_at <= event.start_at:
            fail("INVALID_INTERVAL", "A city fragment requires a complete positive interval")
            continue
        start, end = event.start_at.astimezone(zone), event.end_at.astimezone(zone)
        if previous_end and event.start_at < previous_end:
            fail("EVENT_OVERLAP", "Fragment events overlap or are out of order")
        previous_end = event.end_at
        if not request.start_date <= start.date() <= request.end_date or event.day != (start.date() - request.start_date).days + 1:
            fail("EVENT_DAY", "Event date lies outside the scenario or disagrees with day")
        if isinstance(event, DynamicTransferEvent):
            route = routes.get(event.id)
            if route is None:
                continue
            if location != route.origin_id:
                fail("LOCATION_DISCONTINUITY", "Transfer does not begin at the previous location")
            errs, missing = check_route(event, route, start, end, request)
            errors.extend(errs)
            unknown.extend(missing)
            for day, minutes in walking_by_date(route, zone):
                walking[day] += minutes
            location = route.destination_id
            continue
        place = place_by_id.get(event.reference_id) if event.type == "visit" else None
        if place is None or place.city != request.destination_city or location != place.id:
            fail("LOCATION_DISCONTINUITY", "Visit must refer to a place at the current location")
            continue
        if event.quantity != request.adults or place.recommended_duration_minutes is None or (
                event.end_at - event.start_at).total_seconds() < 60 * place.recommended_duration_minutes:
            fail("VISIT_REQUIREMENTS", "Visit quantity or duration differs from catalog requirements")
        hours = next((h for h in place.opening_hours if h.date == start.date()), None)
        if hours is None or hours.status == "unknown":
            unknown.append(Problem("UNKNOWN_OPENING_HOURS", "Visit hours unknown", object_id=event.id))
        elif not any(start >= i.start_at and end <= i.end_at for i in hours.intervals):
            fail("OUTSIDE_OPENING_HOURS", "Visit outside saved hours")
        if place.booking_required is not False or event.booking_id is not None:
            unknown.append(Problem("BOOKING_UNCONFIRMED", "Fragment scope requires a visit without reservation", object_id=event.id))
        if place.price.amount_minor is None or place.price.includes_mandatory_fees is not True or place.price.price_kind not in {"listed", "free"}:
            unknown.append(Problem("UNKNOWN_FULL_PRICE", "Visit price is not confirmed", object_id=event.id))
        elif place.price.currency != request.currency or place.price.price_unit != "adult_visit":
            fail("INVALID_PRICE_UNIT", "Visit price is not applicable")
        else:
            visits_minor += place.price.amount_minor * request.adults
    limit = request.constraints.max_walking_minutes_per_day
    if limit is not None and any(minutes > limit for minutes in walking.values()):
        errors.append(Problem("WALKING_LIMIT", "Daily walking limit exceeded"))
    fare = calculate_fares(tuple(routes.values()), evidence.fares, request.adults) if not errors else None
    if fare is not None and fare["total_minor"] is None:
        unknown.append(Problem("UNKNOWN_HSL_FARE", fare["diagnostic"]))
    if request.currency != "EUR":
        errors.append(Problem("INVALID_PRICE_UNIT", "HSL city fragment requires EUR"))
    total = None if errors or unknown else visits_minor + fare["total_minor"]
    if total is not None and request.budget_minor is not None and total > request.budget_minor:
        errors.append(Problem("BUDGET_EXCEEDED", "City fragment exceeds the request budget"))
    return {"scope": "city_fragment", "status": "failed" if errors else "incomplete" if unknown else "passed",
            "violations": [p.to_dict() for p in errors], "incomplete_data": [p.to_dict() for p in unknown],
            "total_minor": None if errors else total, "city_fares": fare,
            "walking_minutes_by_date": {day.isoformat(): minutes for day, minutes in sorted(walking.items())}}
