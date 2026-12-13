"""Price confirmed HSL boardings from saved evidence, with shared ticket validity."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from zoneinfo import ZoneInfo

from ..fares import FareCatalog
from .models import ActualMode, RouteStatus


FERRY_STOPS = frozenset({"hsl_1030701", "hsl_1520702"})


@dataclass(frozen=True)
class Boarding:
    route_id: str
    entry_by: datetime
    board_at: datetime
    zones: frozenset[str]


def confirmed_zones(segment):
    # HSL publishes the zone requirement for this exact two-stop corridor.
    # Missing or incomplete geometry is insufficient for other corridors.
    def station_id(value):
        return value.removesuffix("_transit_station") if value else None

    if (segment.line_id == "hsl_1019" and segment.transport_type == "ferry" and segment.boarding and segment.alighting
            and len(segment.stop_ids) == 2 and frozenset(map(station_id, segment.stop_ids)) == FERRY_STOPS
            and frozenset(map(station_id, (segment.boarding.stop_id, segment.alighting.stop_id))) == FERRY_STOPS):
        return frozenset("A")
    return None


def _boardings(route, estimated_routes):
    current = None
    earliest_entry = route.departure_at
    for segment in route.transit_segments:
        begin, end = segment.boarding, segment.alighting
        if (not begin or not end or begin.assumed_schedule is not False or end.assumed_schedule is not False
                or not begin.departure_at or not end.arrival_at):
            return None
        departure = begin.departure_at.astimezone(timezone.utc)
        arrival = end.arrival_at.astimezone(timezone.utc)
        if not earliest_entry <= departure < arrival <= route.arrival_at.astimezone(timezone.utc):
            return None
        zones = confirmed_zones(segment)
        if zones is None:
            # Only the zone requirement may be unknown. Never infer the
            # operator or the timetable from the endpoints of the journey.
            if segment.operator_id != "hsl_HSL":
                return None
            zones = frozenset("ABCDE")
            estimated_routes.add(route.route_id)
        if segment.remain_on:
            if current is None:
                return None
            current = Boarding(route.route_id, current.entry_by, current.board_at, current.zones | zones)
        else:
            if current is not None:
                yield current
            # The exact payment-area entry time is absent from Valhalla. Buying by
            # the preceding arrival (or route start) safely precedes that entry.
            entry = earliest_entry if segment.transport_type in {"metro", "ferry"} else departure
            current = Boarding(route.route_id, entry, departure, zones)
        earliest_entry = arrival
    if current is not None:
        yield current
    return True


def calculate_fares(routes, fares: FareCatalog | None, adults: int):
    """Find the cheapest coverage of ordered boardings using published adult app fares."""
    if type(adults) is not int or adults < 1:
        raise ValueError("Adult count must be a positive integer")

    def unknown(reason):
        return {"status": "unknown", "currency": "EUR", "total_minor": None, "diagnostic": reason, "tickets": []}

    requirements = []
    estimated_routes = set()
    seen = set()
    previous_arrival = None
    for route in sorted(routes, key=lambda route: (route.departure_at is None, route.departure_at, route.route_id)):
        if route.route_id in seen:
            return unknown("duplicate_route")
        seen.add(route.route_id)
        if route.status not in {RouteStatus.OK, RouteStatus.WALK_ONLY}:
            return unknown(str(route.status))
        if not route.departure_at or not route.arrival_at:
            return unknown("missing_route_times")
        if previous_arrival is not None and route.departure_at < previous_arrival:
            return unknown("overlapping_routes")
        previous_arrival = route.arrival_at
        if route.actual_mode == ActualMode.PEDESTRIAN:
            continue
        if route.actual_mode != ActualMode.MULTIMODAL or not route.transit_segments:
            return unknown("unconfirmed_car_cost")
        if fares is None:
            return unknown("missing_fare_catalog")
        boardings = _boardings(route, estimated_routes)
        while True:
            try:
                requirements.append(next(boardings))
            except StopIteration as exc:
                if not exc.value:
                    return unknown("unconfirmed_segment_zones_or_times")
                break

    if len(requirements) > 40:
        return unknown("boarding_limit")
    all_covered = (1 << len(requirements)) - 1
    local = ZoneInfo("Europe/Helsinki") if requirements else None
    states = 0

    @lru_cache(maxsize=None)
    def best(mask):
        nonlocal states
        states += 1
        if states > 30000:
            raise OverflowError
        if mask == all_covered:
            return 0, ()
        i = next(i for i in range(len(requirements)) if not mask & (1 << i))
        subject = requirements[i]
        start = subject.entry_by
        day = start.astimezone(local).date()
        results = []
        for fare in fares.applicable("".join(sorted(subject.zones)), day):
            if fare.ticket_type not in {"single", "day_1", "day_2"}:
                continue
            expiry = start + timedelta(minutes=fare.validity_minutes)
            if subject.board_at >= expiry:
                continue
            covered = sum(1 << j for j, ride in enumerate(requirements) if not mask & (1 << j)
                          and start <= ride.entry_by and ride.board_at < expiry and ride.zones <= set(fare.zones))
            remaining = best(mask | covered)
            if remaining is not None:
                results.append((fare.price.amount_minor + remaining[0],
                               ((fare.id, start, expiry, covered, fare.price.amount_minor),) + remaining[1]))
        return min(results, default=None)

    try:
        result = best(0)
    except OverflowError:
        return unknown("optimization_limit")
    if result is None:
        return unknown("no_app_product_covers_boardings")
    amount, purchases = result
    tickets = []
    for fare_id, start, expiry, covered, unit_price in purchases:
        tickets.append({"fare_id": fare_id, "valid_from": start.astimezone(local).isoformat(),
                        "expires_at": expiry.astimezone(local).isoformat(), "adults": adults,
                        "unit_minor": unit_price, "cost_minor": unit_price * adults,
                        "route_ids": sorted({r.route_id for i, r in enumerate(requirements) if covered & (1 << i)})})
    quote = {"status": "ok", "currency": "EUR", "total_minor": amount * adults, "tickets": tickets}
    if estimated_routes:
        quote.update(status="estimated", basis="HSL_all_zones_ABCDE_for_unknown_zones",
                     estimated_route_ids=sorted(estimated_routes))
    return quote
