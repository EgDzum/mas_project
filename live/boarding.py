"""Live-only, conservative interpretation of source-backed travel conditions."""

from datetime import datetime, timedelta, timezone
from math import ceil
import re

UTC = timezone.utc

# Only complete, unambiguous clauses. Mixed classes, negations and ranges need review.
DURATION = r"(?P<count>\d{1,3})\s*(?P<unit>hours?|hrs?|minutes?|mins?)"
DEADLINE = re.compile(
    r"(?P<action>check[ -]?in|bag(?:gage)? drop|ticket gates?|boarding(?: gates?)?|passport control|security|registration|gates?) (?:closes?|ends?|must be completed)(?: at least)? "
    + DURATION
    + r" before (?:scheduled )?departure"
)
ARRIVE = re.compile(
    r"(?P<action>(?:you must |please |we recommend you )?arrive) (?:at least )?"
    + DURATION
    + r" before (?:scheduled )?departure"
)
CONNECTION = re.compile(
    r"(?P<action>minimum (?:connection|transfer) time):? +" + DURATION
)


def conditions(quote):
    result = dict(deadlines={}, recommended=None, connection=None, unparsed=False)
    for line in re.split(r"[.;\n]+", (quote or "").casefold()):
        line = " ".join(line.split())
        if not line:
            continue
        match = (
            DEADLINE.fullmatch(line)
            or ARRIVE.fullmatch(line)
            or CONNECTION.fullmatch(line)
        )
        if not match:
            result["unparsed"] = True
            continue
        minutes = int(match["count"]) * (60 if match["unit"].startswith("h") else 1)
        key = match["action"]
        if key.startswith("minimum"):
            result["connection"] = max(result["connection"] or 0, minutes)
        elif key.endswith("arrive") and not key.startswith("you must"):
            result["recommended"] = max(result["recommended"] or 0, minutes)
        else:
            result["deadlines"][key] = max(minutes, result["deadlines"].get(key, 0))
    return result


def cutoff(departure, rule, user_minutes=0):
    # All deadlines are relative to the same departure. Never add them together.
    minutes = max([user_minutes, *rule["deadlines"].values()])
    return (departure.astimezone(UTC) - timedelta(minutes=minutes)).astimezone(
        departure.tzinfo
    )


def connection(
    arrival, departure, walk_seconds, rule, *, international=None, change=False
):
    """Minimum interchange is arrival-to-departure. Walking precedes the boarding deadline."""
    if arrival.utcoffset() is None or departure.utcoffset() is None:
        raise ValueError("Missing UTC offset")
    if walk_seconds is not None and (
        type(walk_seconds) not in (int, float) or not 0 <= walk_seconds < float("inf")
    ):
        raise ValueError("Unverified transfer time")
    gap = (departure.astimezone(UTC) - arrival.astimezone(UTC)).total_seconds()
    deadline = cutoff(departure, rule)
    required = max(
        (rule["connection"] or 0) * 60,
        (walk_seconds or 0) + max(rule["deadlines"].values(), default=0) * 60,
    )
    unknown = []
    if walk_seconds is None and change:
        unknown.append("terminal_transfer_time")
    if international is None and not rule["deadlines"]:
        unknown.append("border_scope")
    if international is not False and not rule["deadlines"]:
        unknown.append("international_boarding_conditions")
    if rule["unparsed"]:
        unknown.append("unparsed_conditions")
    return dict(
        status="conflict"
        if gap < required
        else "unknown"
        if unknown
        else "meets_known_minima",
        gap_seconds=gap,
        walking_seconds=walk_seconds,
        minimum_seconds=required,
        shortfall_seconds=max(0, required - gap),
        latest_arrival=deadline.isoformat(),
        below_recommendation=bool(
            rule["recommended"]
            and walk_seconds is not None
            and gap - walk_seconds < rule["recommended"] * 60
        ),
        unknown=unknown,
    )


def interchanges(legs, rules=None):
    """Rules are keyed by actual tripId. MOTIS zones are not evidence of borders."""
    rows = []
    previous = None
    walk = None
    for leg in legs:
        if leg["mode"] == "WALK":
            walk = (walk or 0) + leg["duration"]
            continue
        if previous and not leg.get("interlineWithPreviousLeg"):
            a, b = previous["to"], leg["from"]
            changed = a["stopId"] != b["stopId"]
            scope = [b.get("country"), leg["to"].get("country")]
            rule = conditions((rules or {}).get(leg["tripId"]))
            check = connection(
                datetime.fromisoformat(previous["endTime"]),
                datetime.fromisoformat(leg["startTime"]),
                walk,
                rule,
                international=scope[0] != scope[1] if all(scope) else None,
                change=changed,
            )
            rows.append(
                dict(
                    arrival_stop=a["name"],
                    departure_stop=b["name"],
                    trip_id=leg["tripId"],
                    change=changed,
                    **check,
                )
            )
        previous = leg
        walk = None
    return rows


def match_connections(rail, first, last, departure, arrival, services):
    """Match one exact, ordered subset of a witnessed timetable, excluding local feeders."""
    from .geo import norm

    if not services or len(services) < 2 or not rail.get("route_ids"):
        return []
    matches = []
    for route_id, legs in zip(rail["route_ids"], rail["connections"], strict=True):
        changes = rail["interchange_screening"][route_id]
        if len(changes) != len(legs) - 1:
            continue  # no inference about through-carriages
        for start in range(len(legs) - len(services) + 1):
            part = legs[start : start + len(services)]
            if (
                norm(part[0]["origin"]) != norm(first)
                or norm(part[-1]["destination"]) != norm(last)
                or datetime.fromisoformat(part[0]["departure"]) != departure
                or datetime.fromisoformat(part[-1]["arrival"]) != arrival
                or [s["service"] for s in part] != [s["service"] for s in services]
            ):
                continue
            matches.append(
                [
                    dict(
                        arrival=a["arrival"],
                        departure=b["departure"],
                        origin=a["destination"],
                        destination=b["origin"],
                        change=changes[i]["change"],
                        walking_seconds=changes[i]["walking_seconds"],
                        quote=services[i - start + 1]["quote"],
                        route_id=route_id,
                    )
                    for i, (a, b) in enumerate(zip(part, part[1:]), start)
                ]
            )
    return matches[0] if len(matches) == 1 else []


def evaluate_change(data):
    return connection(
        datetime.fromisoformat(data["arrival"]),
        datetime.fromisoformat(data["departure"]),
        data["walking_seconds"],
        conditions(data["quote"]),
        change=data["change"],
    )


def required(offer):
    data = offer.source.original_fields
    return conditions(data.get("boarding_conditions"))


def install_scheduler():
    # Only the private module loaded under live.core is adapted.
    from .core import temporal

    if getattr(temporal._Pass, "live_boarding", False):
        return

    from .core.architectures import sequential, sequential_pool
    original = sequential.reserve_issue

    def live_reserve(state, bounds, zone):
        city = state.costs_minor.get("city", 0)
        if state.remaining_minor is not None and city is not None:
            return original(state, bounds, zone)
        # Missing balance: keep the original meal-time test without pricing unknowns.
        from datetime import date, datetime, time, timedelta, timezone
        from zoneinfo import ZoneInfo
        for day in sorted({key.split("/")[0] for key in bounds}):
            start = datetime.combine(date.fromisoformat(day), time.min, ZoneInfo(zone))
            lo = max(start, state.arrival)
            hi = min(start + timedelta(days=1), state.cutoff)
            minutes = (hi.astimezone(timezone.utc) - lo.astimezone(timezone.utc)).total_seconds() / 60
            meals = sum(row["minutes"] or 0 for key, row in bounds.items() if key.startswith(day + "/"))
            visits = sum(x.minutes for x in state.intent.stops if x.day.isoformat() == day and x.kind == "visit")
            if visits + meals > minutes:
                return {"code": "meal_time_reserve", "date": day, "available_minutes": minutes,
                        "visits": visits, "minimum_meals": meals}

    sequential.reserve_issue = sequential_pool.reserve_issue = live_reserve

    class BoardingPass(temporal._Pass):
        live_boarding = True

        def conditional(self):
            return getattr(self.registry, "conditional_live", False)

        def charge(self, key, amount):
            if not self.conditional():
                return super().charge(key, amount)
            s = self.state
            s.costs_minor[key] = amount
            subtotal = sum(v for v in s.costs_minor.values() if v is not None)
            if self.r.budget_minor is not None and subtotal > self.r.budget_minor:
                self.stop(
                    "budget",
                    subtotal,
                    self.r.budget_minor,
                    key,
                    minor=subtotal - self.r.budget_minor,
                )
            s.remaining_minor = (
                None
                if None in s.costs_minor.values() or self.r.budget_minor is None
                else self.r.budget_minor - subtotal
            )

        def stop(self, code, observed, required, *keys, **kw):
            if (
                code == "unknown_fare"
                and self.conditional()
                and observed.get("diagnostic") == "missing_or_ambiguous_regional_fare"
            ):
                self.state.quality_notes.append(
                    "City ticket price unknown. Verify budget before travel."
                )
                return
            return super().stop(code, observed, required, *keys, **kw)

        def structure(self):
            s = self.state
            offer = self.rows["transport"][self.intent.transport.return_id]
            rule = required(offer)
            buffer = s.buffer_minutes
            if (
                offer.source.original_fields.get("conditional")
                and not rule["deadlines"]
            ):
                # Explicit planning allowance, never a carrier rule.
                buffer = max(
                    buffer,
                    180
                    if offer.mode == "flight"
                    else 90
                    if offer.source.original_fields.get("international")
                    else 30,
                )
            deadline = cutoff(s.departure, rule, buffer)
            if deadline.astimezone(UTC) < s.cutoff.astimezone(UTC):
                s.cutoff = deadline
                s.buffer_minutes = ceil(
                    (
                        s.departure.astimezone(UTC) - deadline.astimezone(UTC)
                    ).total_seconds()
                    / 60
                )
                if deadline.astimezone(UTC) < s.arrival.astimezone(UTC):
                    self.stop("boarding_window", s.arrival, deadline, "transport")
            return super().structure()

    temporal._Pass = BoardingPass


def check_boarding(catalogs, request, plan):
    from .core.schemas import Problem, CheckResult

    offers = {o.id: o for o in catalogs["transport"].items}
    events = sorted(
        (e for e in plan.items if e.start_at and e.end_at),
        key=lambda e: e.start_at.astimezone(UTC),
    )
    issues, missing, notes = [], [], []
    for i, e in enumerate(events):
        if e.type != "transport" or e.reference_id not in offers:
            continue
        offer = offers[e.reference_id]
        fields = offer.source.original_fields
        if not {
            "boarding_policy",
            "international",
            "direct_service",
        }.intersection(fields) and not fields.get("boarding_conditions"):
            continue  # historic catalog without live boarding policy
        rule = required(offer)
        if not offer.departure_at:
            continue
        abroad = fields.get("international")
        if rule["unparsed"] or (
            (abroad is not False or offer.mode == "flight") and not rule["deadlines"]
        ):
            missing.append(
                Problem(
                    "UNKNOWN_BOARDING_CONDITIONS",
                    "Check applicable carrier, international and passenger conditions",
                    object_id=e.id,
                )
            )
        transfers = fields.get("interchanges", [])
        for link in transfers:
            check = evaluate_change(link)
            message = f"{link['origin']} → {link['destination']}: {check}"
            notes.append(message)
            if check["status"] == "conflict":
                issues.append(Problem("INTERCHANGE_DEADLINE", message, object_id=e.id))
            elif check["status"] == "unknown":
                missing.append(
                    Problem("UNKNOWN_INTERCHANGE_REQUIREMENTS", message, object_id=e.id)
                )
        if not transfers and fields.get("direct_service") is not True:
            missing.append(
                Problem(
                    "UNKNOWN_INTERCHANGES",
                    "No verified direct service or complete transfer evidence",
                    object_id=e.id,
                )
            )
        deadline = cutoff(
            offer.departure_at,
            rule,
            request.constraints.min_departure_buffer_minutes
            if offer.direction == "return"
            else 0,
        )
        notes.append(
            f"{offer.id}: latest terminal arrival {deadline.isoformat()}"
            if rule["deadlines"]
            else f"{offer.id}: no confirmed carrier deadline"
        )
        if rule["recommended"]:
            notes.append(
                f"Recommended arrival {rule['recommended']} min before departure"
            )
        if offer.direction == "outbound" and i == 0:
            notes.append(
                "Origin access outside plan. Arrive independently before required cutoff."
            )
            continue
        j = i - 1
        while (
            j >= 0
            and events[j].type == "buffer"
            and events[j].reference_id == offer.from_station.id
        ):
            j -= 1
        if (
            j < 0
            or events[j].type != "transfer"
            or getattr(events[j], "destination_id", None) != offer.from_station.id
        ):
            missing.append(
                Problem(
                    "UNKNOWN_TERMINAL_ARRIVAL",
                    "No evidenced arrival at boarding point",
                    object_id=e.id,
                )
            )
        elif events[j].end_at.astimezone(UTC) > deadline.astimezone(UTC):
            issues.append(
                Problem(
                    "BOARDING_DEADLINE",
                    f"Required by {deadline.isoformat()}; arrived "
                    + events[j].end_at.isoformat(),
                    object_id=e.id,
                )
            )
    if notes:
        return CheckResult(
            "boarding",
            "failed" if issues else "incomplete" if missing else "passed",
            " | ".join(notes),
            issues,
            missing,
        )
