"""Audit-friendly, deterministic Helsinki measurements. Call after independent validation."""
from dataclasses import dataclass, replace
from datetime import datetime, time, timedelta, timezone
from math import fsum, isfinite
from zoneinfo import ZoneInfo

from .contracts import jsonable
from .profiles_v2 import AXES, DICTIONARY, VERSION, normalize, tokens
from .temporal import ceil_minute, ScheduleQuality

UNKNOWN = (0., 1.)
ZERO = (0., 0.)
ONE = (1., 1.)


def point(x):
    v = min(1., max(0., x))
    return v, v


def average(rows):
    rows = list(rows)
    return tuple(fsum(col)/len(rows) for col in zip(*rows)) if rows else UNKNOWN


def match(values, wanted, *, exhaustive=True):
    if set(values).intersection(wanted):
        return ONE
    return ZERO if values and exhaustive else UNKNOWN


def pace_score(minutes, low, high):
    if minutes < low:
        return point(minutes/low)
    return point(1 - max(0, minutes-high)/high)


def saturation(x, low, high):
    return UNKNOWN if x is None else point((high-x)/(high-low))


def combine(parts, weights):
    lower, upper = (fsum(w*parts[k][side] for k, w in zip(AXES, weights)) for side in (0, 1))
    return dict(lower=lower, upper=upper, width=upper-lower,
                unknown_mass=fsum(w for k, w in zip(AXES, weights) if parts[k][0] != parts[k][1]),
                components=parts, weights=dict(zip(AXES, weights)))


FIELDS = {
    "places": ("category", "environment", "visit_type"),
    "food": ("cuisine", "food_type", "meal_types", "price_basis"),
    "stays": ("accommodation_type", "amenities", "breakfast_included", "free_cancellation", "location_id"),
    "transport": ("mode", "carrier", "route_number"),
}


def card(kind, item):
    fields = {}
    for key in FIELDS[kind]:
        raw = hasattr(item, key)
        value = getattr(item, key) if raw else item.source.original_fields.get(key)
        literal = key in ("price_basis", "location_id", "route_number", "breakfast_included", "free_cancellation")
        fields[key] = dict(field=key if raw else "original_fields."+key, raw=value,
                           value=value if literal else tokens(value),
                           rule="literal" if literal else "NFKC/casefold/split/exact alias")
    return dict(version=VERSION, dictionary=DICTIONARY, catalog=kind, id=item.id, fields=fields)


def lodging_matches(stay, targets):
    values = []
    for target in targets:
        if target in {"breakfast included", "free cancellation"}:
            value = stay[target.replace(" ", "_")]
            values.append(UNKNOWN if value is None else point(int(value)))
        elif target.startswith("type:"):
            values.append(match(stay["accommodation_type"], [target[5:].strip()]))
        else:
            values.append(match(stay["amenities"], [target], exhaustive=False))
    return average(values)


def substantive_events(plan):
    rows = []
    for event in sorted(plan.items, key=lambda x: x.start_at):
        if rows and event.type in ("visit", "meal", "rest"):
            last = rows[-1]
            if (last.end_at == event.start_at and last.type == event.type and last.day == event.day
                    and last.reference_id == event.reference_id and last.booking_id == event.booking_id
                    and last.meal_type == event.meal_type):
                rows[-1] = replace(last, end_at=event.end_at)
                continue
        rows.append(event)
    return rows


def measure(catalogs, request, plan, routes):
    index = {x.id: (kind, x) for kind in FIELDS for x in catalogs[kind].items}
    stay = plan.selected_stay.reference_id
    refs = {stay, *(e.reference_id for e in plan.items if e.type in ("visit", "meal", "transport"))}
    cards = {ref: card(*index[ref]) for ref in sorted(refs)}
    data = {ref: {k: v["value"] for k, v in row["fields"].items()} for ref, row in cards.items()}
    legs, groups, current = [], [], []
    for event in sorted(plan.items, key=lambda x: x.start_at):
        if event.type == "transfer":
            current.append(len(legs))
            legs.append(routes[event.id])
        elif event.type != "buffer" and current:
            if legs[current[0]].origin_id != legs[current[-1]].destination_id:
                groups.append(current)
            current = []
    walking = [x.walking_duration_seconds for x in legs]
    totals = [0.] * ((request.end_date-request.start_date).days+1)
    unique_minutes = totals.copy()
    seen = set()
    visits, meals, trains = [], [], []
    for e in substantive_events(plan):
        if e.type == "visit":
            visits.append(e.reference_id)
            minutes = (e.end_at-e.start_at).total_seconds()/60
            totals[e.day-1] += minutes
            # Credit a place once per day for the minimum desired load.
            # A split visit still contributes its true time to the upper bound.
            if (e.day, e.reference_id) not in seen:
                unique_minutes[e.day-1] += minutes
                seen.add((e.day, e.reference_id))
        elif e.type in ("meal", "included_breakfast"):
            meals.append((e.day, e.meal_type if e.type == "meal" else "breakfast", e.reference_id))
        elif e.type == "transport":
            trains.append(e.reference_id)
    slots = [(day, kind) for day in range(1, len(totals)+1)
             for kind in dict.fromkeys(request.constraints.required_meals or ["any"])]
    return dict(cards=cards, data=data, stay=stay, visits=visits, meals=meals, trains=trains,
                slots=slots, visit_minutes=totals, unique_minutes=unique_minutes,
                walking=None if None in walking else fsum(walking)/60, city_groups=groups,
                legs=[dict(route_id=x.route_id, origin=x.origin_id, destination=x.destination_id,
                           max_continuous_m=x.max_continuous_walking_distance_m,
                           mode=normalize(str(x.actual_mode)), seconds=x.duration_seconds,
                           walking_seconds=x.walking_duration_seconds,
                           lines=[s.line_id or s.line_name for s in x.transit_segments]) for x in legs])


def score(facts, request, prefs, cost):
    prefs.check(request)
    data = facts["data"]
    themes = prefs.themes or prefs.history.liked
    avoided = set(prefs.history.avoid_repeat) - set(request.constraints.required_place_ids)
    visits = set(facts["visits"])-avoided
    coverage = []
    for theme in themes:
        support = [match(data[ref]["category"], [theme]) for ref in visits]
        coverage.append(tuple(max(col) for col in zip(*support)) if support else ZERO)
    food = []
    for day, slot in facts["slots"]:
        ref = next((ref for d, kind, ref in facts["meals"] if d == day and slot in ("any", kind)), None)
        if ref is None:
            food.append(ZERO)
            continue
        food.append(average(match(data[ref].get(key, ()), wanted) for key, wanted in
                            (("food_type", prefs.formats), ("cuisine", prefs.cuisines)) if wanted))
    modes = []
    if prefs.intercity:
        modes.append(average(match(data[ref]["mode"], prefs.intercity) for ref in facts["trains"]))
    if prefs.city_modes:
        modes.append(average(point(all(facts["legs"][i]["mode"] in prefs.city_modes for i in group))
                             for group in facts["city_groups"]))
    parts = dict(C=average(coverage), F=average(food) if prefs.cuisines or prefs.formats else UNKNOWN,
                 H=lodging_matches(data[facts["stay"]], prefs.lodging),
                 P=average(min(pace_score(m, *band), pace_score(u, *band))
                           for m, u, band in zip(facts["visit_minutes"], facts["unique_minutes"], prefs.pace)),
                 E=saturation(cost, prefs.comfortable_minor, request.budget_minor)
                 if prefs.comfortable_minor is not None else UNKNOWN,
                 G=saturation(facts["walking"], *prefs.walking) if prefs.walking else UNKNOWN,
                 M=average(modes))
    return dict(**combine(parts, prefs.weights), version=VERSION, dictionary=DICTIONARY,
                cost_minor=cost, coverage=coverage, meal_matches=food,
                rules=dict(C="distinct category tokens / history", F="first meal per slot",
                           H="selected tariff flags and amenities", P="daily visit interval",
                           E="policy total vs budget", G="route walking seconds", M="actual mode"))


@dataclass(frozen=True)
class Parameters:
    reserve_minutes: int = 5
    night_start: str = "23:00"
    night_end: str = "07:00"
    wait_scale: float = 60.
    near: float = .15
    budget_delta: float = .05
    walking_delta: float = 20.

    def __post_init__(self):
        ScheduleQuality(self.night_start, self.night_end, self.reserve_minutes)
        if (not all(type(v) in (float, int) and isfinite(v) and v > 0
                    for v in (self.wait_scale, self.near, self.budget_delta, self.walking_delta))
                or max(self.near, self.budget_delta) > 1):
            raise ValueError("Invalid v2 diagnostic parameters")


QUALITY_VERSION = "Q2_natural_day"


def quality(plan, request, routes, params, index, *, version=None):
    """No label, reported reserve, or scheduler state contributes to Q."""
    if version not in (None, QUALITY_VERSION):
        raise ValueError("Unknown quality version")
    zone = ZoneInfo(request.timezone)
    hotel = index[plan.selected_stay.reference_id].location_id
    utc = timezone.utc
    cursor = None
    room = False
    place = None
    gaps, reserves, nights = [], [], {}
    leisure = []
    pending = longest_wait = 0
    terminals = {station.id for e in plan.items if e.type == "transport"
                 for station in (index[e.reference_id].from_station, index[e.reference_id].to_station)} if version else set()
    previous = None
    for event in substantive_events(plan):
        if event.type == "buffer":
            continue
        start, end = event.start_at.astimezone(utc), event.end_at.astimezone(utc)
        if cursor is not None:
            seconds = (start-cursor).total_seconds()
            if event.type == "transport":
                seconds -= request.constraints.min_departure_buffer_minutes*60
            if seconds > 0:
                gaps.append(dict(location=place, seconds=seconds, access="occupied_under_policy" if room and place == hotel else "unknown"))
                if version:
                    gap = gaps[-1]
                    if gap["access"] == "occupied_under_policy":
                        gap["kind"] = "room_time"
                    else:
                        gap["kind"] = ("terminal_wait" if place in terminals else
                                       "before_activity" if event.type in ("visit", "meal") else "unallocated")
                        # Moving an unexplained pause across a transfer cannot improve Q.
                        pending += seconds
                        longest_wait = max(longest_wait, pending)
            if event.type in ("visit", "meal") and previous != (event.type, event.reference_id):
                reserves.append((start-ceil_minute(cursor)).total_seconds() >= params.reserve_minutes*60)
        if version and event.type != "transfer":
            pending = 0
        if version and event.type == "visit":
            # Only independently validated, timed visits. A longer self-directed
            # visit is a choice of pace, never credit for an adjacent empty gap.
            site = index[event.reference_id]
            extra = ((end-start).total_seconds() - 60 * site.recommended_duration_minutes
                     if site.recommended_duration_minutes else 0)
            if extra > 0 and any(slot.start_at <= start and end <= slot.end_at
                                 for day in site.opening_hours for slot in (day.intervals or ())):
                leisure.append(dict(event=event.id, location=site.id, extra_visit_seconds=extra))
        if event.type == "rest":
            local = start.astimezone(zone).date()
            lo = datetime.combine(local, time.fromisoformat(params.night_start), zone)
            hi = datetime.combine(local+timedelta(days=1), time.fromisoformat(params.night_end), zone)
            if version:
                # Count the longest uninterrupted overlap, not a sum of naps.
                overlap = max(timedelta(), min(end, hi.astimezone(utc))-max(start, lo.astimezone(utc)))
                nights[local] = max(nights.get(local, 0.), overlap / (hi.astimezone(utc)-lo.astimezone(utc)))
            else:
                nights[local] = nights.get(local, True) and lo <= start and end <= hi
        if event.type == "check_in":
            room = True
        elif event.type == "check_out":
            room = False
        if event.type == "transfer":
            route = routes[event.id]
            end = route.arrival_at.astimezone(utc)
            place = route.destination_id
        elif event.type == "transport":
            place = index[event.reference_id].to_station.id
        else:
            place = hotel if event.reference_id == plan.selected_stay.reference_id else event.reference_id
        cursor, previous = end, (event.type, event.reference_id)
    longest = max((x["seconds"] for x in gaps if x["access"] == "unknown"), default=0)/60
    if version:
        longest = longest_wait / 60
    r = sum(reserves)/len(reserves) if reserves else None
    n = (sum(nights.get(request.start_date+timedelta(days=i), False) for i in range(request.nights))
         / request.nights if nights and request.nights else None)
    q = None if None in (r, n) else (r+n+point(1-longest/params.wait_scale)[0])/3
    result = dict(Q=q, R=r, N=n, L=longest, gaps=gaps, parameters=jsonable(params))
    if version:
        result.update(version=version, planned_leisure=leisure)
    return result
