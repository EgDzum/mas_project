"""Fixed-order time propagation. No choice of offers, ordering or modes."""
from contextlib import nullcontext
from dataclasses import dataclass, field, replace
from datetime import date, datetime, time, timedelta, timezone
import json
from time import monotonic
from typing import Literal

from .architectures.decision_checks import DecisionChecks
from .architectures.decisions import (
    ACTIVITY_KINDS, DECISION_SCHEMAS, MODES, ActivitiesDecision, ActivityChoice, DecisionIssue,
    ItineraryDecision, ItineraryEvent, StageResult, StayDecision, TransportDecision, WorkflowState,
    schema_issues, unhandled_luggage,
)
from .architectures.plan_compiler import Compilation, PlanCompiler, check_public_request, decision_binding
from .contracts import digest, jsonable
from .checks.dynamic_routes import walking_by_date
from .routing.hsl import calculate_fares
from .runtime import LimitExceeded
from .routing.service import RoutingService

UTC = timezone.utc
MINUTE = timedelta(minutes=1)
HOTEL = ("check_in", "check_out", "rest", "luggage_drop", "luggage_pickup")
MEAL_WINDOWS = {"breakfast": ("07:00", "10:30"), "lunch": ("12:00", "15:00"),
                "dinner": ("17:30", "21:00")}


def ceil_minute(t):
    base = t.replace(second=0, microsecond=0)
    return base if t == base else (base.astimezone(UTC) + MINUTE).astimezone(t.tzinfo)


@dataclass(frozen=True)
class ScheduleQuality:
    night_start: str = "23:00"
    night_end: str = "07:00"
    reserve_minutes: int = 5
    user_night_start: str | None = None

    def __post_init__(self):
        for value in (self.night_start, self.night_end, self.start):
            if type(value) is not str or time.fromisoformat(value).strftime("%H:%M") != value:
                raise ValueError("Expected local HH:MM")
        if min(self.start, self.night_start) <= self.night_end:
            raise ValueError("Night window must cross midnight")
        if type(self.reserve_minutes) is not int or not 0 <= self.reserve_minutes < 1440:
            raise ValueError("Invalid practical reserve")

    @property
    def start(self):
        return self.night_start if self.user_night_start is None else self.user_night_start


@dataclass(frozen=True)
class Stop:
    key: str
    kind: str
    day: date
    minutes: int
    mode: str  # incoming leg, used only when locations differ
    offer_id: str | None = None
    meal_type: str | None = None
    booking_id: str | None = None
    earliest: datetime | None = None
    latest: datetime | None = None  # inclusive latest start
    depart_at: datetime | None = None  # hard incoming departure


@dataclass(frozen=True)
class PlanningIntent:
    transport: TransportDecision
    stay: StayDecision | None = None
    stops: tuple[Stop, ...] = ()
    return_mode: str | None = None
    return_depart_at: datetime | None = None

    def __post_init__(self):
        if not isinstance(self.transport, TransportDecision) or (
                self.stay is not None and not isinstance(self.stay, StayDecision)):
            raise ValueError("Expected typed ticket and stay decisions")
        if type(self.stops) is not tuple or not all(isinstance(s, Stop) for s in self.stops):
            raise ValueError("Expected immutable tuple of stops")


@dataclass(frozen=True)
class Diagnostic:
    code: str
    keys: tuple[str, ...]
    observed: object
    required: object
    deficit_minutes: float | None = None
    deficit_minor: int | None = None
    offer_ids: tuple[str, ...] = ()
    route_ids: tuple[str, ...] = ()


@dataclass
class TravelState:
    intent: PlanningIntent
    version: int
    request_version: int
    snapshot_id: str
    currency: str
    status: Literal["partial_scheduled", "scheduled", "unknown", "conflict", "resource_limit"] = "unknown"
    arrival: datetime | None = None
    departure: datetime | None = None
    terminal_in: str | None = None
    terminal_out: str | None = None
    cutoff: datetime | None = None
    buffer_minutes: int = 0
    stay_location: str | None = None
    check_in_from: datetime | None = None
    check_out_until: datetime | None = None
    rest_minutes_per_night: int = 0
    costs_minor: dict[str, int | None] = field(default_factory=dict)
    estimated_keys: list[str] = field(default_factory=list)
    walking_minutes: dict[str, float] = field(default_factory=dict)
    remaining_minor: int | None = None
    pending: list[DecisionIssue] = field(default_factory=list)
    windows: dict[str, list[tuple[datetime, datetime]]] = field(default_factory=dict)
    latest_starts: dict[str, datetime] = field(default_factory=dict)
    events: list[ItineraryEvent] = field(default_factory=list)
    route_ids: list[str] = field(default_factory=list)
    potential_gaps: list[tuple[str, datetime, datetime]] = field(default_factory=list)
    waits: list[dict] = field(default_factory=list)
    quality_notes: list[str] = field(default_factory=list)
    hotel_breakfast: dict | None = None
    diagnostic: Diagnostic | None = None
    candidate: Compilation | None = None

    def reserve(self, minutes, minor):
        """What-if only. No assumed meal price, travel duration or placement."""
        if any(type(x) is not int or x < 0 for x in (minutes, minor)):
            raise ValueError("Nonnegative integer minutes and minor units required")
        return {"potential_gaps": [gap for gap in self.potential_gaps
                                   if gap[2].astimezone(UTC) - gap[1].astimezone(UTC) >= minutes * MINUTE],
                "remaining_minor": None if self.remaining_minor is None else self.remaining_minor - minor}


class _StopCalculation(Exception):
    pass


class TemporalScheduler:
    def __init__(self, registry, *, shift_checkout=False, quality=None):
        self.registry = registry
        self.shift_checkout = shift_checkout
        self.runtime = registry.runtime
        self.quality = quality if quality is not None else self.runtime.schedule_quality
        if self.quality is not None and not isinstance(self.quality, ScheduleQuality):
            raise TypeError("Expected ScheduleQuality")
        self.compiler = PlanCompiler(registry)
        self.version = 0

    def schedule(self, intent: PlanningIntent, *, complete=False) -> TravelState:
        if type(complete) is not bool:
            raise ValueError("complete must be boolean")
        self.version += 1
        routing = self.registry.routing
        with routing.route_series() if isinstance(routing, RoutingService) else nullcontext():
            return self._schedule(intent, complete)

    def _schedule(self, intent, complete):
        quality = self.quality
        first = _Pass(self, intent, complete, quality)
        original = first.run()
        if (first.deferred and original.status in {"conflict", "unknown"}
                and original.diagnostic.code not in {"dataset_mismatch", "server_unavailable"}):
            # One bounded fallback for downstream conflicts, including changed dated legs.
            reason = original.diagnostic.code
            quality = None
            original = _Pass(self, intent, complete, quality).run()
            original.quality_notes.append(f"Preferred timing dropped after {reason}")
        if not self.shift_checkout or original.status not in {"scheduled", "partial_scheduled"}:
            return original
        # One optional trial. Never change the author's earliest/latest or requested departure.
        stops = intent.stops
        index = next((i for i, stop in enumerate(stops) if stop.kind == "check_out"), None)
        if index is None or index + 1 == len(stops):
            return original
        checkout, following = stops[index:index+2]
        position = next(i for i, event in enumerate(original.events) if event.kind == "check_out")
        event, leg = original.events[position:position+2]
        if leg.kind != "transfer":
            return original
        start = event.start_at.astimezone(UTC)
        arrival = self.registry.route_evidence.resolve(leg.route_id).arrival_at.astimezone(UTC)
        next_start = original.events[position+2].start_at.astimezone(UTC)
        slack = next_start - arrival
        if quality and following.kind in ACTIVITY_KINDS:
            slack -= quality.reserve_minutes * MINUTE
        if slack < MINUTE:
            return original
        latest = original.latest_starts[checkout.key]
        if following.depart_at:
            latest = min(latest, following.depart_at.astimezone(UTC) - checkout.minutes * MINUTE)
        delay = min(slack, latest-start) // MINUTE
        log = dict(version=original.version, wait_seconds=(next_start-arrival).total_seconds(), old_route=leg.route_id,
                   old_checkout=event.start_at, requested_delay_minutes=delay)
        if delay <= 0 or following.depart_at:
            self.runtime.event("temporal", "checkout_wait", **log, outcome="fixed_window")
            return original
        self.runtime.event("temporal", "checkout_baseline", state=original)
        trial = _Pass(self, intent, complete, quality)
        trial.checkout_floor = start + delay * MINUTE
        try:
            shifted = trial.run()
            exhausted = shifted.diagnostic.observed if shifted.status == "resource_limit" else None
        except LimitExceeded as exc:
            # Admission of the second pass can fail before it creates a state.
            exhausted = str(exc)
        if exhausted is not None:
            # Only the optional pass failed. Preserve the immutable first result
            # through the ordinary publication, validation and receipt path.
            # Never reset counters or recover past a global safety stop.
            self.runtime.check()
            if exhausted not in ("schedule_attempts", "compiler_attempts", "valhalla_http_attempts"):
                raise LimitExceeded(exhausted)
            self.runtime.event("temporal", "checkout_wait", **log, outcome="baseline_retained",
                               exhausted=exhausted)
            return original
        if shifted.diagnostic and shifted.diagnostic.code == "dataset_mismatch":
            return shifted
        if not quality:
            shifted.quality_notes.extend(original.quality_notes)
        use = False
        if shifted.status == original.status:
            moved = shifted.events[position+1]
            new_arrival = self.registry.route_evidence.resolve(moved.route_id).arrival_at.astimezone(UTC)
            log.update(new_checkout=shifted.events[position].start_at, new_route=moved.route_id,
                       new_wait_seconds=(next_start-new_arrival).total_seconds())
            use = (arrival < new_arrival <= next_start and shifted.events[position+2:] == original.events[position+2:]
                   and shifted.remaining_minor == original.remaining_minor)
            if use and complete:
                from .checks import validate_trip
                from .checks.snapshot_feasibility import assess_snapshot
                reg = self.registry
                report = validate_trip(reg.catalogs, reg.request, shifted.candidate.plan, context=reg.context,
                                       route_evidence=reg.route_evidence).to_dict()
                use = report["exit_code"] == 0 or bool(reg.snapshot_policy and assess_snapshot(
                    reg.catalogs, reg.request, shifted.candidate.plan, report, reg.snapshot_policy)["status"] == "passed")
        self.runtime.event("temporal", "checkout_wait", **log, outcome="shifted" if use else "retained",
                           trial_status=shifted.status, diagnostic=shifted.diagnostic)
        return shifted if use else original


class _Pass:
    def __init__(self, scheduler, intent, complete, quality=None):
        self.quality = quality
        self.deferred = False
        self.registry = scheduler.registry
        from .checks.snapshot_feasibility import PILOT
        self.natural = self.registry.snapshot_policy == PILOT
        self.runtime = scheduler.runtime
        self.compiler = scheduler.compiler
        self.r = self.registry.request
        self.flow = WorkflowState(self.r, self.registry.request_version)
        self.checks = DecisionChecks(self.flow, self.registry)
        self.zone = self.checks.zone
        self.rows = self.checks.catalogs
        self.intent = intent
        self.complete = complete
        self.state = TravelState(intent, scheduler.version, self.flow.request_version,
                                 self.r.snapshot_id, self.r.currency)
        self.routes = []
        self.routing_seconds = 0.0
        self.checkout_floor = None

    def stop(self, code, observed, required, *keys, status="conflict", minutes=None, minor=None):
        s, t = self.state, self.intent.transport
        refs = [t.outbound_id, t.return_id]
        if self.intent.stay:
            refs.append(self.intent.stay.offer_id)
        refs.extend(x.offer_id for x in self.intent.stops if x.offer_id and (not keys or x.key in keys))
        s.status = status
        s.diagnostic = Diagnostic(code, keys, observed, required, minutes, minor, tuple(refs), tuple(s.route_ids))
        raise _StopCalculation

    def run(self):
        started = monotonic()
        counts = self.runtime.counts
        self.runtime.planning_attempt("schedule_attempts")
        s = self.state
        try:
            self.runtime.check()
            self.prepare()
            if self.intent.stops:
                self.backward()
                self.forward()
            self.runtime.check()
            s.status = "scheduled" if self.complete else "partial_scheduled"
        except _StopCalculation:
            pass
        except LimitExceeded as exc:
            s.status = "resource_limit"
            s.diagnostic = Diagnostic("resource_limit", (), str(exc), "Runtime limits", route_ids=tuple(s.route_ids))
        if s.status != "scheduled":
            s.candidate = None
        elapsed = monotonic() - started
        counts["schedule_seconds"] = counts.get("schedule_seconds", 0) + elapsed
        counts["schedule_route_seconds"] = counts.get("schedule_route_seconds", 0) + self.routing_seconds
        self.runtime.event("temporal", "schedule", version=s.version, complete=self.complete,
                           intent_hash=digest(self.intent), status=s.status, diagnostic=s.diagnostic,
                           route_ids=s.route_ids, seconds=elapsed, routing_seconds=self.routing_seconds,
                           state_bytes=len(json.dumps(jsonable(s), ensure_ascii=False).encode()))
        return s

    def stage(self, name, value):
        self.flow.stages[name] = StageResult(name, "completed", self.state.version, value)

    def verify(self, name, value):
        data = jsonable(value)
        issues = schema_issues(name, data, DECISION_SCHEMAS[name])
        if not issues:
            _, issues = self.checks.validate(name, data)
        for i in issues:
            if i.code in {"daily_visit_missing", "daily_meal_missing", "required_meal_missing",
                          "required_visit_missing", "empty_activities"}:
                self.state.pending.append(i)
                continue
            keys = [name]
            if name == "activities" and len(i.field) > 1 and isinstance(i.field[1], int):
                keys = [[x.key for x in self.intent.stops if x.kind in ACTIVITY_KINDS][i.field[1]]]
            unknown = i.code in {"opening_hours_unknown", "duration_unknown", "stay_time_unknown",
                                 "transport_timetable", "unknown_location"} or (
                                     i.code == "stay_capacity" and i.actual is None)
            self.stop(i.code, i.details or i.actual, i.expected, *keys,
                      status="unknown" if unknown else "conflict",
                      minutes=(i.details or {}).get("missing_minutes"),
                      minor=i.actual - self.r.budget_minor if i.code == "quoted_budget_exceeded" else None)
        self.stage(name, value)

    def charge(self, key, amount):
        s = self.state
        s.costs_minor[key] = amount
        if amount is None or self.r.budget_minor is None:
            s.remaining_minor = None
            self.stop("unknown_cost", key, "Known applicable quote and budget", key, status="unknown")
        s.remaining_minor = self.r.budget_minor - sum(s.costs_minor.values())
        if s.remaining_minor < 0:
            self.stop("budget", sum(s.costs_minor.values()), self.r.budget_minor, key, minor=-s.remaining_minor)

    def quote(self, key, offer, units):
        price = offer.price
        if price.price_kind == "estimated":
            self.state.estimated_keys.append(key)
        self.charge(key, price.amount_minor * units if price.amount_minor is not None
                    and price.currency == self.r.currency else None)

    def moment(self, day, clock="00:00"):
        return datetime.combine(day, time.fromisoformat(clock), self.zone)

    def prepare(self):
        s, a, r = self.state, self.intent, self.r
        issue = check_public_request(self.flow, self.registry)
        if issue:
            self.stop(issue.code, issue.observed, issue.required)
        self.verify("transport", a.transport)
        out, back = (self.rows["transport"][ref] for ref in (a.transport.outbound_id, a.transport.return_id))
        s.arrival, s.departure = out.arrival_at.astimezone(self.zone), back.departure_at.astimezone(self.zone)
        s.terminal_in, s.terminal_out = out.to_station.id, back.from_station.id
        s.buffer_minutes = r.constraints.min_departure_buffer_minutes
        s.cutoff = (s.departure.astimezone(UTC) - s.buffer_minutes * MINUTE).astimezone(self.zone)
        if s.cutoff.astimezone(UTC) < s.arrival.astimezone(UTC):
            self.stop("terminal_window", s.arrival, s.cutoff, "transport",
                      minutes=(s.arrival.astimezone(UTC)-s.cutoff.astimezone(UTC))/MINUTE)
        self.quote("outbound", out, r.adults)
        self.quote("return", back, r.adults)
        s.rest_minutes_per_night = max(r.constraints.min_rest_minutes_per_night, int(r.constraints.rest_required))
        if a.stay:
            self.verify("stay", a.stay)
            stay = self.rows["stays"][a.stay.offer_id]
            s.stay_location = stay.location_id
            s.hotel_breakfast = dict(offer_id=stay.id, source="stays.breakfast_included",
                                     hours_source="stays.breakfast_hours",
                                     included=stay.breakfast_included, hours=stay.breakfast_hours or None)
            s.check_in_from = self.moment(stay.check_in_date, stay.check_in_from)
            s.check_out_until = self.moment(stay.check_out_date, stay.check_out_until)
            self.quote("stay", stay, a.stay.rooms * r.nights if stay.price.price_unit == "room_night" else 1)
        elif a.stops or self.complete:
            self.stop("missing_stay", None, "Select a stay before ordering stops")
        else:
            s.pending.append(DecisionIssue("missing_stay", "stay", (), None, "Select a stay"))
        self.structure()
        choices = tuple(ActivityChoice(x.kind, x.offer_id, x.day.isoformat(), x.meal_type, x.booking_id)
                        for x in a.stops if x.kind in ACTIVITY_KINDS)
        if choices:
            self.verify("activities", ActivitiesDecision(choices))
        else:
            def missing(code, *args):
                s.pending.append(DecisionIssue(code, "activities", *args))
            self.checks._activity_coverage((), missing)
        if self.complete and s.pending:
            i = s.pending[0]
            self.stop(i.code, i.actual, i.expected, i.stage)
        if not a.stops:
            s.potential_gaps.append((s.terminal_in, s.arrival, s.cutoff))
        for x in a.stops:
            self.windows(x)

    def structure(self):
        s, a, r = self.state, self.intent, self.r
        if (a.return_mode is not None and a.return_mode not in MODES) or (a.stops and a.return_mode is None):
            self.stop("return_mode", a.return_mode, MODES, "return")
        seen, bookings = set(), set()
        kinds = []
        for x in a.stops:
            if (type(x.key) is not str or not x.key.strip() or x.key in seen or x.kind not in HOTEL + ACTIVITY_KINDS
                    or type(x.day) is not date or not r.start_date <= x.day <= r.end_date or x.mode not in MODES
                    or type(x.minutes) is not int or not 1 <= x.minutes <= 10080):
                self.stop("invalid_stop", x, "Unique key, trip date, kind, minutes and mode", x.key)
            seen.add(x.key)
            if x.kind in HOTEL and any(v is not None for v in (x.offer_id, x.booking_id, x.meal_type)):
                self.stop("hotel_fields", x, "Stay inherited from intent", x.key)
            if x.booking_id and isinstance(x.booking_id, str) and isinstance(x.offer_id, str):
                pair = (x.offer_id, x.booking_id)
                if pair in bookings:
                    self.stop("booking_reused", pair, "Distinct confirmation", x.key)
                bookings.add(pair)
            for stamp in (x.earliest, x.latest, x.depart_at):
                self.check_time(stamp, x.key)
            if x.earliest and x.latest and x.earliest.astimezone(UTC) > x.latest.astimezone(UTC):
                self.stop("hard_window", x.earliest, x.latest, x.key)
            if x.kind == "rest" and ("check_in" not in kinds or "check_out" in kinds):
                self.stop("rest_outside_stay", x.kind, "Occupied room", x.key)
            if x.kind in ("check_in", "check_out"):
                expected = r.start_date if x.kind == "check_in" else r.end_date
                if x.day != expected or x.kind in kinds or (x.kind == "check_out" and "check_in" not in kinds):
                    self.stop("stay_order", x, expected, x.key)
            kinds.append(x.kind)
        self.check_time(a.return_depart_at, "return")
        luggage = [k for k in kinds if k.startswith("luggage")]
        if luggage:
            hotel = self.rows["stays"][a.stay.offer_id]
            from .checks.snapshot_feasibility import PILOT
            if (hotel.luggage_storage_available is None and self.registry.snapshot_policy == PILOT
                    and not r.constraints.luggage_required):
                s.quality_notes.append("Optional luggage storage unconfirmed. Verify availability and surcharge.")
            elif hotel.luggage_storage_available is not True:
                self.stop("storage", hotel.luggage_storage_available, True, "stay",
                          status="unknown" if hotel.luggage_storage_available is None else "conflict")
            if luggage != ["luggage_drop", "luggage_pickup"]:
                self.stop("luggage_order", luggage, "Drop before pickup", "stay")
        needs_storage = r.constraints.luggage_required and unhandled_luggage(kinds)
        if needs_storage and luggage:
            self.stop("luggage_sequence", luggage, "Storage must cover activities outside the occupied stay", "stay")
        for kind in ("check_in", "check_out", *(("luggage_drop", "luggage_pickup") if needs_storage else ())):
            if kind not in kinds:
                s.pending.append(DecisionIssue("missing_" + kind, "stay", (), None, kind))
        for i in range(r.nights + 1):
            day = r.start_date + timedelta(days=i)
            for kind, minimum in (("visit", r.constraints.min_visit_minutes_per_day),
                                  ("rest", s.rest_minutes_per_night if i < r.nights else 0)):
                actual = sum(x.minutes for x in a.stops if x.kind == kind and x.day == day)
                if actual < minimum:
                    if self.complete:
                        self.stop("insufficient_" + kind, actual, minimum, day.isoformat(), minutes=minimum-actual)
                    s.pending.append(DecisionIssue("insufficient_" + kind, kind, (day.isoformat(),), actual, str(minimum)))

    def check_time(self, stamp, key):
        if stamp is not None and (not isinstance(stamp, datetime) or stamp.utcoffset() is None
                                  or stamp.second or stamp.microsecond):
            self.stop("invalid_time", stamp, "Offset-aware exact minute", key)

    def windows(self, x):
        """Inclusive feasible start ranges, before accounting for other stops."""
        s = self.state
        length = x.minutes * MINUTE
        midnight = self.moment(x.day + timedelta(days=1)).astimezone(UTC)
        lo = max(self.moment(x.day).astimezone(UTC), s.arrival.astimezone(UTC))
        hi = min(midnight - MINUTE, s.cutoff.astimezone(UTC) - length)
        if x.earliest:
            lo = max(lo, x.earliest.astimezone(UTC))
        if x.latest:
            hi = min(hi, x.latest.astimezone(UTC))
        if x.kind == "check_in":
            lo = max(lo, s.check_in_from.astimezone(UTC))
        if x.kind == "check_out":
            hi = min(hi, s.check_out_until.astimezone(UTC) - length)
            if self.checkout_floor is not None:
                lo = max(lo, self.checkout_floor)
        if x.kind == "rest":
            lo = max(lo, midnight - length)
        spans = [(lo, hi)]
        if x.kind in ACTIVITY_KINDS:
            item = self.rows["places" if x.kind == "visit" else "food"][x.offer_id]
            self.quote("stop:" + x.key, item, self.r.adults)
            if item.recommended_duration_minutes and x.minutes < item.recommended_duration_minutes:
                s.quality_notes.append(f"{x.key}: {x.minutes} min, suggested {item.recommended_duration_minutes}")
            if x.booking_id:
                booking = next(b for b in item.booking_confirmations if b.id == x.booking_id)
                lo = max(lo, booking.start_at.astimezone(UTC))
                hi = min(hi, booking.end_at.astimezone(UTC) - length)
            spans = [(max(lo, slot.start_at.astimezone(UTC)), min(hi, slot.end_at.astimezone(UTC) - length))
                     for slot in self.checks._hours(item, x.day).intervals]
        ranges = [(ceil_minute(start), end) for start, end in sorted(spans) if ceil_minute(start) <= end]
        if not ranges:
            self.stop("empty_window", spans, x.minutes, x.key,
                      minutes=min(((ceil_minute(start)-end)/MINUTE for start, end in spans), default=None))
        s.windows[x.key] = ranges

    def backward(self):
        # Zero travel is ONLY an optimistic bound. Check the suffix before any HTTP.
        s = self.state
        previous = s.terminal_in
        for x in self.intent.stops:
            point = x.offer_id or s.stay_location
            if x.depart_at and point == previous:
                self.stop("no_incoming_leg", point, "Distinct endpoints for fixed departure", x.key)
            previous = point
        if self.intent.return_depart_at and previous == s.terminal_out:
            self.stop("no_incoming_leg", previous, "Distinct endpoints for fixed departure", "return")
        bound = s.cutoff.astimezone(UTC)
        if self.intent.return_depart_at:
            fixed = self.intent.return_depart_at.astimezone(UTC)
            if fixed > bound:
                self.stop("return_deadline", fixed, bound, "return", minutes=(fixed-bound)/MINUTE)
            bound = fixed
        for x in reversed(self.intent.stops):
            latest = bound - x.minutes * MINUTE
            if x.depart_at:
                first = x.depart_at.astimezone(UTC)
            else:
                first = s.arrival.astimezone(UTC)
            possible = [min(end, latest) for start, end in s.windows[x.key]
                        if max(first, start) <= min(end, latest)]
            if not possible:
                deficit = min((max(first, start)-min(end, latest))/MINUTE for start, end in s.windows[x.key])
                self.stop("time_lower_bound", {"windows": s.windows[x.key], "earliest": first},
                          {"finish_by": bound, "minutes": x.minutes, "optimistic_travel_minutes": 0},
                          x.key, *s.latest_starts, "return", minutes=deficit)
            s.latest_starts[x.key] = max(possible)
            bound = first if x.depart_at else max(possible)

    def transfer(self, origin, destination, now, mode, fixed, key):
        s = self.state
        if origin == destination:
            if fixed:
                self.stop("no_incoming_leg", origin, "Distinct endpoints for fixed departure", key)
            return now
        start = ceil_minute(now) if fixed is None else fixed.astimezone(UTC)
        if start < now:
            self.stop("missed_departure", now, start, key, status="unknown", minutes=(now-start)/MINUTE)
        if start > now:
            self.gap(origin, now, start, "between_activities")
        leg = ItineraryEvent("transfer", None, start.astimezone(self.zone), None, mode, None)
        self.runtime.check()
        began = monotonic()
        try:
            route, issue = self.compiler._route(leg, len(s.events), origin, destination)
            # Keep the original route if a later departure cannot be verified.
            cutoff = None
            if (self.natural and self.quality and not issue and fixed is None
                    and route.walking_duration_seconds is not None):
                if key == "return" and self.intent.stops[-1].kind in ACTIVITY_KINDS:
                    cutoff = s.cutoff.astimezone(UTC)
                elif origin == s.stay_location and key in s.windows and self.in_room(origin):
                    cutoff = next((lo for lo, hi in s.windows[key] if route.arrival_at <= hi), None)
            if cutoff:
                spare = (cutoff - route.arrival_at.astimezone(UTC)) // MINUTE
                delay = spare - self.quality.reserve_minutes
                if delay >= 15 and start.astimezone(self.zone).date() == (start + delay * MINUTE).astimezone(self.zone).date():
                    later = start + delay * MINUTE
                    trial = replace(leg, start_at=later.astimezone(self.zone))
                    alternative, error = self.compiler._route(trial, len(s.events), origin, destination)
                    if error and error.code == "dataset_mismatch":
                        self.stop(error.code, error, "Applicable graph", key, status="unknown")
                    if (not error and route.arrival_at < alternative.arrival_at <= cutoff
                            and alternative.actual_mode == route.actual_mode
                            and alternative.walking_duration_seconds is not None
                            and alternative.walking_duration_seconds <= route.walking_duration_seconds
                            and (mode == "walk" or self.same_fare(route, alternative))):
                        self.gap(origin, start, later, "unallocated_before_return" if key == "return" else "before_opening")
                        leg, route = trial, alternative
        finally:
            self.routing_seconds += monotonic() - began
        if issue:
            self.stop(issue.code, issue, "Exact dated route", key, status="unknown")
        self.routes.append(route)
        s.route_ids.append(route.route_id)
        s.events.append(replace(leg, route_id=route.route_id))
        for day, minutes in walking_by_date(route, self.zone):
            label = day.isoformat()
            s.walking_minutes[label] = s.walking_minutes.get(label, 0) + minutes
            limit = self.r.constraints.max_walking_minutes_per_day
            if limit is not None and s.walking_minutes[label] > limit:
                self.stop("walking_limit", s.walking_minutes[label], limit, key,
                          status="unknown", minutes=s.walking_minutes[label]-limit)
        return route.arrival_at.astimezone(UTC)

    def same_fare(self, original, later):
        def total(last):
            return calculate_fares([*self.routes, last], self.registry.route_evidence.fares,
                                   self.r.adults)["total_minor"]
        price = total(later)
        return price is not None and price == total(original)

    def in_room(self, place):
        return (place == self.state.stay_location and
                any(e.kind == "check_in" for e in self.state.events) and
                not any(e.kind == "check_out" for e in self.state.events))

    def gap(self, place, now, start, kind, key=None, rounding=0, reserve=0, opens=None):
        if start <= now:
            return
        s = self.state
        s.potential_gaps.append((place, now, start))
        room = self.in_room(place)
        s.waits.append(dict(location_id=place, start=now.astimezone(self.zone), end=start.astimezone(self.zone),
                            kind="occupied_room" if room else kind, before_key=key,
                            access="scheduled_stay" if room else "indoor_access_unknown",
                            seconds=(start-now).total_seconds(), rounding_seconds=rounding,
                            reserve_seconds=reserve, opening_at=opens))

    def preferred(self, x, now, earliest, latest):
        quality = self.quality
        if not quality:
            return earliest
        if x.kind == "rest":
            target = self.moment(x.day, quality.start).astimezone(UTC)
            end = self.moment(x.day + timedelta(days=1), quality.night_end).astimezone(UTC)
            if self.natural:
                # Preserve duration. Longer nights can start before the core night.
                if quality.user_night_start is None:
                    target = min(target, end - x.minutes * MINUTE)
                preferred = min(latest, max(earliest, target))
                self.deferred |= preferred > earliest
                return preferred
            preferred = max(earliest, target)
            if preferred > latest or preferred + x.minutes * MINUTE > end:
                self.state.quality_notes.append(f"{x.key}: night window unavailable, earliest feasible start")
                return earliest
        elif x.kind in ACTIVITY_KINDS:
            preferred = max(earliest, ceil_minute(now) + quality.reserve_minutes * MINUTE)
            if self.natural and x.meal_type in MEAL_WINDOWS:
                target = self.moment(x.day, MEAL_WINDOWS[x.meal_type][0]).astimezone(UTC)
                # Don't create a long queue outside a cafe to hit a soft window.
                if preferred < target <= preferred + 15 * MINUTE and any(
                        lo <= preferred <= target <= min(hi, latest) for lo, hi in self.state.windows[x.key]):
                    preferred = target
            if not any(lo <= earliest <= preferred <= min(hi, latest) for lo, hi in self.state.windows[x.key]):
                self.state.quality_notes.append(f"{x.key}: insufficient slack for full reserve")
                return earliest
        else:
            return earliest
        self.deferred |= preferred > earliest
        return preferred

    def forward(self):
        s, a = self.state, self.intent
        now, place = s.arrival.astimezone(UTC), s.terminal_in
        s.events.append(ItineraryEvent("outbound", None, None, None, None, None))
        activity = 0
        for x in a.stops:
            destination = x.offer_id or s.stay_location
            now = self.transfer(place, destination, now, x.mode, x.depart_at, x.key)
            place = destination
            latest = s.latest_starts[x.key]
            start = next((max(lo, ceil_minute(now)) for lo, hi in s.windows[x.key]
                          if max(lo, ceil_minute(now)) <= min(hi, latest)), None)
            if start is None:
                fixed = x.depart_at and x.latest and x.earliest == x.latest
                self.stop("arrival_window", now, latest, x.key, status="conflict" if fixed else "unknown",
                          minutes=(now-latest)/MINUTE)
            start = self.preferred(x, now, start, latest)
            kind, opens = "between_activities", None
            reserve = 0
            if x.kind in ACTIVITY_KINDS:
                item = self.rows["places" if x.kind == "visit" else "food"][x.offer_id]
                opens = next(slot.start_at for slot in self.checks._hours(item, x.day).intervals
                             if slot.start_at <= start and start + x.minutes * MINUTE <= slot.end_at)
                if now < opens:
                    kind = "before_opening"
                if self.quality:
                    reserve = min(self.quality.reserve_minutes * 60, (start-ceil_minute(now)).total_seconds())
            elif x.kind == "check_in" and now < s.check_in_from:
                kind = "before_check_in"
            self.gap(place, now, start, kind, x.key, (ceil_minute(now)-now).total_seconds(), reserve, opens)
            index = activity if x.kind in ACTIVITY_KINDS else None
            activity += int(index is not None)
            s.events.append(ItineraryEvent(x.kind, index, start.astimezone(self.zone), x.minutes, None, None))
            now = start + x.minutes * MINUTE
        now = self.transfer(place, s.terminal_out, now, a.return_mode, a.return_depart_at, "return")
        end = s.cutoff.astimezone(UTC)
        if now > end:
            self.stop("terminal_arrival", now, end, "return",
                      status="conflict" if a.return_depart_at else "unknown", minutes=(now-end)/MINUTE)
        if now < end:
            self.gap(s.terminal_out, now, end, "before_terminal_buffer")
        if s.buffer_minutes:
            s.events.append(ItineraryEvent("buffer", None, s.cutoff, s.buffer_minutes, None, None))
        s.events.append(ItineraryEvent("return", None, None, None, None, None))
        fares = calculate_fares(self.routes, self.registry.route_evidence.fares, self.r.adults)
        if fares["total_minor"] is None or (fares.get("status") == "estimated" and not self.natural):
            s.remaining_minor = None
            self.stop("unknown_fare", fares, "Confirmed route and applicable city fare", "city", status="unknown")
        if fares.get("status") == "estimated":
            s.estimated_keys.append("city")
            s.quality_notes.append("Estimated HSL cost uses ABCDE coverage because exact zones are unknown.")
        self.charge("city", fares["total_minor"])
        if self.complete:
            self.stage("itinerary", ItineraryDecision(tuple(s.events)))
            self.flow.itinerary_binding = decision_binding(self.flow, self.registry.catalogs)
            compiled = self.compiler.compile(self.flow, s.version)
            if compiled.issues:
                self.stop("compile", compiled.issues, "Materialized candidate", status="unknown")
            points = [s.terminal_in, *(x.offer_id or s.stay_location for x in a.stops), s.terminal_out]
            if not preserves_intent(a, compiled.payload, points=points) or compiled.route_ids != s.route_ids:
                self.stop("projection", compiled.candidate_id, "Unchanged author choices", status="unknown")
            compiled.provenance.update(intent_hash=digest(a), request_version=s.request_version)
            s.candidate = compiled


def preserves_intent(intent, plan, *, points=None):
    """Check the materialized public payload, independently of generated activity indices."""
    stay = plan["selected_stay"]
    if (stay["reference_id"], stay["rooms"]) != (intent.stay.offer_id, intent.stay.rooms):
        return False
    rows = plan["items"]
    if len(rows) < 2 or (rows[0]["type"], rows[-1]["type"], rows[0]["reference_id"], rows[-1]["reference_id"]) != (
            "transport", "transport", intent.transport.outbound_id, intent.transport.return_id):
        return False
    i = 1
    for j, x in enumerate((*intent.stops, None)):
        mode = x.mode if x else intent.return_mode
        fixed = x.depart_at if x else intent.return_depart_at
        if i >= len(rows):
            return False
        moving = rows[i]["type"] == "transfer"
        if points is not None:
            if moving != (points[j] != points[j+1]):
                return False
            if moving and (rows[i]["origin_id"], rows[i]["destination_id"]) != (points[j], points[j+1]):
                return False
        if moving:
            if rows[i]["mode"] != mode or (fixed and datetime.fromisoformat(rows[i]["start_at"]) != fixed):
                return False
            i += 1
        elif fixed:
            return False
        if x is None:
            return i == len(rows)-1 or (i == len(rows)-2 and rows[i]["type"] == "buffer")
        if i >= len(rows):
            return False
        row = rows[i]
        start, end = (datetime.fromisoformat(row[k]) for k in ("start_at", "end_at"))
        if ((row["type"], row["reference_id"], row.get("meal_type"), row.get("booking_id")) !=
                (x.kind, x.offer_id or intent.stay.offer_id, x.meal_type, x.booking_id)
                or start.date() != x.day or end.astimezone(UTC)-start.astimezone(UTC) != x.minutes * MINUTE
                or (x.earliest and start < x.earliest) or (x.latest and start > x.latest)):
            return False
        i += 1
