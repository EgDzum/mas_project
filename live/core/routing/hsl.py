"""Live fare adapter. Only explicitly documented flat per-boarding fares."""

from .models import ActualMode, RouteStatus
from zoneinfo import ZoneInfo


def calculate_fares(routes, fares, adults):
    def result(reason=None):
        return dict(
            status="unknown" if reason else "ok",
            currency=fares["currency"],
            total_minor=None if reason else sum(t["cost_minor"] for t in tickets),
            tickets=[] if reason else tickets,
            diagnostic=reason,
        )

    tickets, seen, end = [], set(), None
    if type(adults) is not int or adults < 1:
        raise ValueError("Invalid passenger count")
    if any(not r.departure_at or not r.arrival_at for r in routes):
        return result("missing_route_times")
    for route in sorted(routes, key=lambda x: x.departure_at):
        if route.route_id in seen or end and end > route.departure_at:
            return result("duplicate_or_overlapping_routes")
        seen.add(route.route_id)
        end = route.arrival_at
        if route.status not in {RouteStatus.OK, RouteStatus.WALK_ONLY}:
            return result("route_not_confirmed")
        if route.actual_mode == ActualMode.PEDESTRIAN:
            continue
        if route.actual_mode != ActualMode.MULTIMODAL or not route.transit_segments:
            return result("unconfirmed_vehicle_price")
        last, operator = route.departure_at, None
        for seg in route.transit_segments:
            a, b = seg.boarding, seg.alighting
            if (
                not a
                or not b
                or a.assumed_schedule is not False
                or b.assumed_schedule is not False
                or not a.departure_at
                or not b.arrival_at
                or not last <= a.departure_at < b.arrival_at <= end
            ):
                return result("unconfirmed_schedule")
            last = b.arrival_at
            if seg.remain_on:
                if not operator or operator != seg.operator_id:
                    return result("unknown_continuation")
                continue
            operator = seg.operator_id
            day = (
                a.departure_at.astimezone(ZoneInfo(fares["timezone"]))
                .date()
                .isoformat()
            )
            matches = [
                f
                for f in fares["products"]
                if operator
                and f["operator_id"] == operator
                and f["valid_from"] <= day <= f["valid_until"]
            ]
            if len(matches) != 1:
                return result("missing_or_ambiguous_regional_fare")
            f = matches[0]
            tickets.append(
                dict(
                    fare_id=f["id"],
                    adults=adults,
                    unit_minor=f["amount_minor"],
                    cost_minor=adults * f["amount_minor"],
                    route_ids=[route.route_id],
                    source_url=f["source_url"],
                    checked_at=f["checked_at"],
                )
            )
    return result()
