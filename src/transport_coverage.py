"""Bounded public search support. This module does not rank or pair offers."""
from datetime import datetime, time
import json
from statistics import median
from zoneinfo import ZoneInfo


def minute(clock):
    return clock.hour*60 + clock.minute


def clock(minutes):
    return f"{minutes//60:02}:{minutes%60:02}"


def arrival_gaps(registry, tickets):
    """Public first-day opening windows. No venue selection, routing or eligibility grants."""
    day = registry.request.start_date
    windows = []
    for place in registry.catalogs["places"].items:
        hours = next((h for h in place.opening_hours if h.date == day), None)
        if hours and hours.status == "open":
            windows.append(hours.intervals)
    gaps = {}
    for ticket in tickets:
        if ticket["direction"] != "outbound" or not ticket.get("arrival_at"):
            continue
        arrival = datetime.fromisoformat(ticket["arrival_at"])
        waits = []
        for slots in windows:
            options = [max(0, (s.start_at-arrival).total_seconds()/60) for s in slots
                       if (s.end_at-max(s.start_at, arrival)).total_seconds() >= 60]
            if options:
                waits.append(min(options))
        gaps[ticket["id"]] = [len(waits), round(median(waits), 1) if waits else None]
    return dict(columns=["possible_first_visits", "median_gap_minutes"], rows=gaps,
                basis="Arrival to opening, before walking or choosing a duration. "
                      "Check the actual first stop. A large gap risks hours of waiting.") if gaps else None


def last_day(registry, meal_bounds, return_by=None):
    request = registry.request
    day, constraints = request.end_date, request.constraints
    visits = constraints.activities_on_both_dates or constraints.min_visit_minutes_per_day > 0
    slots = [v for k, v in meal_bounds.items() if k.startswith(day.isoformat()+"/")]
    opening = []
    unknown = 0
    if visits:
        for item in registry.catalogs["places"].items:
            hours = next((h for h in item.opening_hours if h.date == day), None)
            if not hours or hours.status == "unknown":
                unknown += 1
            if hours and hours.status == "closed":
                continue
            if hours and hours.intervals:
                opening.append(min(minute(t.start_at) for t in hours.intervals))
    visit_min = max(constraints.min_visit_minutes_per_day, int(visits))
    meal_min = sum(v["minutes"] or 0 for v in slots)
    buffer = constraints.min_departure_buffer_minutes
    floor = visit_min + meal_min + buffer
    ceiling = minute(time.fromisoformat(return_by)) if return_by else 1439
    return dict(date=day.isoformat(), obligations=bool(visits or slots), visit_minutes=visit_min,
                meal_minutes=meal_min, buffer_minutes=buffer, unknown_hours=unknown,
                optimistic_minutes_from_midnight=floor, arrive_home_by=return_by,
                suggested_departure_minute=min(ceiling, int(median(opening) if opening else ceiling/2)+floor))


def check_return(request, ticket, return_by):
    if not return_by:
        return
    deadline = datetime.combine(request.end_date, time.fromisoformat(return_by), ZoneInfo(request.timezone))
    if not ticket.arrival_at:
        raise ValueError("unknown_return_arrival")
    if ticket.arrival_at > deadline:
        raise ValueError("return_after_public_deadline")


def cover(registry, evidence, bounds, return_by=None, *, revisit=False):
    rt = registry.runtime
    info = last_day(registry, bounds, return_by)
    ceiling = minute(time.fromisoformat(return_by)) if return_by else 1439
    rows = evidence.offers["transport"]
    def visible():
        return sorted(minute(datetime.fromisoformat(row["departure_at"])) for row in rows.values()
                      if row["direction"] == "return" and row["service_date"] == info["date"]
                      and row.get("departure_at"))
    times = visible()
    queries = []
    if info["obligations"] or revisit:
        target = info["suggested_departure_minute"]
        if not times or times[-1]-times[0] < ceiling/4 or times[-1] < target or revisit:
            # One page in each of two new ranges. Keep all previously observed offers.
            cuts = [target, (target+ceiling)//2] if times else [0, target]
            if times and (times[0] >= target or target == ceiling):
                cuts = [0, times[0]//2]
            if revisit and times:
                cuts = [(times[-1]+ceiling)//2, max(0, target-ceiling//8)]
            for lower in dict.fromkeys(min(x, ceiling) for x in cuts):
                filters = dict(direction="return", service_date=info["date"],
                               departure_time_from=clock(lower), departure_time_to=clock(ceiling))
                args = dict(filters_json=json.dumps(filters), limit=min(6, rt.limits.search_page_size), offset=0)
                if getattr(registry, "planning", None) is None:
                    rt.attempt_tool()
                start = len(rt.events)
                page = registry.execute("search_transport", args, actor="coverage", model_page=True)
                evidence.collect(rt.events[start:])
                queries.append(dict(filters=filters, total=page.get("total"), error=page.get("error"),
                                    ids=[x["id"] for x in page.get("items", [])]))
    deadline = datetime.combine(registry.request.end_date, time.fromisoformat(return_by),
                                ZoneInfo(registry.request.timezone)) if return_by else None
    eligible = [row for row in rows.values() if row["direction"] == "return"
                and row["service_date"] == info["date"] and row.get("departure_at") and row.get("arrival_at")
                and (not deadline or datetime.fromisoformat(row["arrival_at"]) <= deadline)]
    info.update(searches=queries, observed_departures=[clock(x) for x in visible()],
                status="observed" if eligible else "insufficient_evidence",
                target_window_seen=any(minute(datetime.fromisoformat(row["departure_at"])) >=
                                       info["suggested_departure_minute"] for row in eligible),
                guidance="Opening times and suggested durations guide exploration only. Verify each program separately.")
    rt.event("coverage", "transport_coverage", **info)
    return info
