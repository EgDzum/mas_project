"""Materialize authored decisions using pinned catalog and routing evidence."""

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from math import ceil
from zoneinfo import ZoneInfo

from ..contracts import digest, jsonable
from ..routing.client import meter_routing
from ..routing.evidence import MODES
from ..routing.exceptions import RoutingError
from ..routing.models import RouteOptions, RouteRequest, RouteStatus
from ..schemas import ManualPlan, parse_plan
from .decision_checks import DecisionChecks
from .decisions import (DECISION_SCHEMAS, ActivitiesDecision, ItineraryDecision, StayDecision,
                        TransportDecision, schema_issues)


DECISION_TYPES = {"transport": TransportDecision, "stay": StayDecision,
                  "activities": ActivitiesDecision, "itinerary": ItineraryDecision}


def decision_binding(state, catalogs):
    return digest({"request": state.request, "request_version": state.request_version,
                   "catalogs": catalogs, "decisions": {
                       name: (state.stages[name].version, state.stages[name].decision)
                       for name in DECISION_TYPES
                   }})


@dataclass(frozen=True)
class CompileIssue:
    code: str
    observed: object
    required: str
    stage: str = "itinerary"
    field: tuple = ()
    event_index: int | None = None
    affected_ids: tuple = ()
    route: dict | None = None
    repairable: bool = True
    details: dict | None = None


def check_public_request(state, registry):
    request = state.request
    evidence = registry.route_evidence
    if (state.request_version != registry.request_version or request != registry.request or evidence is None
            or evidence.manifest["dataset_id"] != request.snapshot_id
            or any(doc.snapshot_id != request.snapshot_id for doc in registry.catalogs.values())):
        return CompileIssue("stale_request", state.request_version, "Current request, version and snapshot", repairable=False)
    if (request.is_template or request.nights != (request.end_date - request.start_date).days
            or request.nights < 1 or request.adults < 1):
        return CompileIssue("invalid_public_request", request.id, "Concrete overnight trip with a valid group", repairable=False)
    return None


@dataclass
class Compilation:
    candidate_id: str
    version: int
    plan: ManualPlan | None = None
    payload: dict | None = None
    route_ids: list[str] = field(default_factory=list)
    provenance: dict = field(default_factory=dict)
    issues: list[CompileIssue] = field(default_factory=list)


@dataclass(frozen=True)
class EventSource:
    location: str | None
    reference: str | None
    kind: str
    label: str
    start: datetime
    end: datetime | None
    activity: object = None
    price: object = None


class PlanCompiler:
    def __init__(self, registry):
        self.registry = registry
        self.runtime = registry.runtime
        self.evidence = registry.route_evidence
        self.resolved_requests = {}

    def _count(self, name):
        self.runtime.counts[name] = self.runtime.counts.get(name, 0) + 1

    def _preflight(self, state):
        registry = self.registry
        for stage, expected in DECISION_TYPES.items():
            entry = state.stages.get(stage)
            if (entry is None or entry.stage != stage or entry.status != "completed" or entry.version < 1
                    or not isinstance(entry.decision, expected)):
                return [CompileIssue("missing_decision", stage, "Completed typed decision", stage, repairable=False)]
        issue = check_public_request(state, registry)
        if issue:
            return [issue]
        if state.itinerary_binding != decision_binding(state, registry.catalogs):
            return [CompileIssue("stale_itinerary_binding", state.itinerary_binding,
                                 "Itinerary explicitly bound to these exact decisions and snapshot", repairable=False)]
        checks = DecisionChecks(state, registry, check_saved_routes=False)
        for stage in DECISION_TYPES:
            data = jsonable(state.decision(stage))
            issues = schema_issues(stage, data, DECISION_SCHEMAS[stage])
            if not issues:
                _, issues = checks.validate(stage, data)
            if issues:
                return [CompileIssue(i.code, i.details if i.details is not None else i.actual, i.expected, i.stage, i.field,
                                     i.field[1] if i.stage == "itinerary" and len(i.field) > 1
                                     and isinstance(i.field[1], int) else None,
                                     (i.reference_id,) if i.reference_id else (), repairable=i.repairable)
                        for i in issues]
        return []

    def compile(self, state, version):
        self.runtime.check()
        self.runtime.planning_attempt("compiler_attempts")
        result = Compilation(f"plan-v{state.request_version}-{version}-{digest(state)[:16]}", version)
        result.issues = self._preflight(state)
        if result.issues:
            return result
        request = state.request
        zone = ZoneInfo(request.timezone)
        rows = {kind: {item.id: item for item in doc.items} for kind, doc in self.registry.catalogs.items()}
        stay_choice = state.decision("stay")
        stay = rows["stays"][stay_choice.offer_id]
        transport = state.decision("transport")
        activities = state.decision("activities").activities
        decisions = state.decision("itinerary").events
        return_station = rows["transport"][transport.return_id].from_station.id
        sources = []
        last_location = None
        for index, event in enumerate(decisions):
            kind = event.kind
            activity = None
            if kind in {"outbound", "return"}:
                offer = rows["transport"][transport.outbound_id if kind == "outbound" else transport.return_id]
                location = offer.to_station.id if kind == "outbound" else offer.from_station.id
                source = EventSource(location, offer.id, "transport", offer.name or offer.id,
                                     offer.departure_at, offer.arrival_at, price=offer.price)
            else:
                start = event.start_at
                end = self._add(start, timedelta(minutes=event.duration_minutes), zone) if event.duration_minutes else None
                if kind in {"visit", "meal"}:
                    activity = activities[event.activity_index]
                    offer = rows["places" if kind == "visit" else "food"][activity.offer_id]
                    source = EventSource(offer.id, offer.id, kind, offer.name or offer.id, start, end, activity, offer.price)
                elif kind == "transfer":
                    source = EventSource(None, None, kind, "City transfer", start, None)
                elif kind == "buffer":
                    location = return_station if index == len(decisions) - 2 else last_location
                    source = EventSource(location, location, kind, "Departure buffer" if location == return_station
                                         else "Buffer", start, end)
                else:
                    source = EventSource(stay.location_id, stay.id, kind, kind.replace("_", " "), start, end)
            sources.append(source)
            if source.location is not None:
                last_location = source.location

        items = []
        previous_end = None
        result.provenance["stay"] = {"offer_id": stay.id, "location_id": stay.location_id,
                                    "source_url": stay.source.source_url, "price": jsonable(stay.price)}
        result.provenance["decision_versions"] = {name: state.stages[name].version for name in DECISION_TYPES}
        result.provenance["itinerary_binding"] = state.itinerary_binding
        result.provenance["events"] = []
        for index, (event, source) in enumerate(zip(decisions, sources, strict=True)):
            self.runtime.check()
            start, end = source.start, source.end
            reference = source.reference
            extra, route_summary = {}, None
            if event.kind == "transfer":
                origin, destination = sources[index - 1].location, sources[index + 1].location
                route, issue = self._route(event, index, origin, destination)
                if issue:
                    result.issues.append(issue)
                    return result
                reference = route.route_id
                end = max(route.arrival_at, self._add(start, timedelta(
                    microseconds=ceil(Decimal(str(route.duration_seconds)) * 1_000_000)), zone))
                extra = {"origin_id": origin, "destination_id": destination, "mode": event.mode}
                route_summary = self._route_summary(route)
                result.route_ids.append(reference)
                following = sources[index + 1]
                if end.astimezone(timezone.utc) > following.start.astimezone(timezone.utc):
                    result.issues.append(CompileIssue("transfer_overlap", end, f"Arrive by {following.start.isoformat()}",
                                                      field=("events", index), event_index=index,
                                                      affected_ids=(origin, destination, following.reference),
                                                      route=route_summary,
                                                      details=self._transfer_window(sources, index, return_station,
                                                                                    route, end)))
                    return result
            if end is None:
                result.issues.append(CompileIssue("event_duration_required", None, "Select a positive event duration",
                                                  field=("events", index, "duration_minutes"), event_index=index,
                                                  affected_ids=(reference,)))
                return result
            if previous_end and previous_end.astimezone(timezone.utc) > start.astimezone(timezone.utc):
                result.issues.append(CompileIssue("event_overlap", items[-1]["end_at"], f"Finish by {start.isoformat()}",
                                                  field=("events", index - 1), event_index=index - 1,
                                                  affected_ids=(items[-1]["reference_id"], reference)))
                return result
            item = {"id": f"e{index + 1:02d}", "day": (start.astimezone(zone).date() - request.start_date).days + 1,
                    "type": source.kind, "reference_id": reference, "label": source.label,
                    "start_at": start.astimezone(zone).isoformat(), "end_at": end.astimezone(zone).isoformat(), **extra}
            if source.kind in {"transport", "transfer", "visit", "meal"}:
                item["quantity"] = request.adults
            if source.activity:
                if source.activity.booking_id is not None:
                    item["booking_id"] = source.activity.booking_id
                if source.kind == "meal":
                    item["meal_type"] = source.activity.meal_type
            items.append(item)
            previous_end = end
            result.provenance["events"].append({
                "event_id": item["id"], "event_index": index, "reference_id": reference, "location_id": source.location,
                "catalog_price": jsonable(source.price), "route_evidence": route_summary,
                "time_source": "catalog" if source.kind == "transport" else "decision+route" if route_summary else "decision",
            })
            if source.kind in {"transport", "visit", "meal"}:
                catalog = {"transport": "transport", "visit": "places", "meal": "food"}[source.kind]
                result.provenance["events"][-1]["source_url"] = rows[catalog][reference].source.source_url
        result.payload = {"schema_version": request.schema_version, "snapshot_id": request.snapshot_id,
                          "is_template": False, "timezone": request.timezone, "id": result.candidate_id,
                          "scenario_id": request.id, "selected_stay": {"reference_id": stay.id,
                          "rooms": stay_choice.rooms, "nights": request.nights}, "items": items,
                          "total_cost_minor": None, "validation_status": "not_checked", "unresolved_items": []}
        result.plan = parse_plan(result.payload)
        return result

    @staticmethod
    def _add(moment, delta, zone):
        return (moment.astimezone(timezone.utc) + delta).astimezone(zone)

    def _transfer_window(self, sources, index, terminal_id, route, arrival):
        request = self.registry.request
        zone = ZoneInfo(request.timezone)
        previous, transfer, following = sources[index - 1:index + 2]
        successor = sources[index + 2] if index + 2 < len(sources) else None
        minimum_buffer = request.constraints.min_departure_buffer_minutes
        return_cutoff = self._add(sources[-1].start, -timedelta(minutes=minimum_buffer), zone)
        duration = following.end - following.start if following.end else None
        windows, minimum = [], duration.total_seconds() / 60 if duration is not None else None
        if following.activity is not None:
            doc = self.registry.catalogs["places" if following.kind == "visit" else "food"]
            offer = next(item for item in doc.items if item.id == following.reference)
            minimum = offer.recommended_duration_minutes
            hours = DecisionChecks._hours(offer, following.start.astimezone(zone).date())
            windows = [(slot.start_at, slot.end_at) for slot in hours.intervals] if hours else []
        deadline = sources[-1].start if following.kind == "buffer" else return_cutoff
        if successor:
            deadline = min(deadline, successor.start)
        latest = None
        if duration is not None:
            if windows:
                latest_starts = [(start, self._add(min(end, deadline), -duration, zone)) for start, end in windows]
                latest = max((candidate for start, candidate in latest_starts if candidate >= start), default=None)
            else:
                latest = self._add(deadline, -duration, zone)
        earliest = self._add(previous.end, timedelta(seconds=route.duration_seconds), zone)
        deficit = max(0, (earliest - latest).total_seconds()) if latest else None
        return {"transfer_index": index, "origin_id": previous.location, "destination_id": following.location,
                "departure_at": transfer.start, "arrival_at": arrival, "duration_seconds": route.duration_seconds,
                "next_event": {"index": index + 1, "kind": following.kind, "offer_id": following.reference,
                               "start_at": following.start, "end_at": following.end, "minimum_minutes": minimum,
                               "opening_hours": windows},
                "previous_boundary": {"index": index - 1, "kind": previous.kind, "end_at": previous.end},
                "following_boundary": {"index": index + 2, "kind": successor.kind, "start_at": successor.start}
                if successor else None,
                "return_terminal_id": terminal_id, "return_departure": sources[-1].start,
                "required_departure_buffer_minutes": minimum_buffer, "return_buffer_cutoff": return_cutoff,
                "earliest_arrival_at_measured_duration": earliest, "latest_next_start": latest,
                "fixed_window_deficit_seconds": deficit}

    @staticmethod
    def _route_summary(route):
        return {"route_id": route.route_id, "actual_mode": route.actual_mode, "status": route.status,
                "duration_seconds": route.duration_seconds, "duration_minutes": route.duration_minutes,
                "arrival_at": route.arrival_at, "walking_seconds": route.walking_duration_seconds,
                "transfers": route.transfers, "provenance": route.provenance}

    def _route(self, event, index, origin, destination):
        route = None
        path = ("events", index)

        def problem(code, observed, required, details=None):
            return None, CompileIssue(code, observed, required, field=path, event_index=index,
                                      affected_ids=(origin, destination), route=details)

        if origin is None or destination is None:
            return problem("missing_transfer_endpoint", [origin, destination], "Explicit surrounding physical points")
        key = RouteRequest(origin, destination, MODES[event.mode], event.start_at, RouteOptions())
        try:
            if event.route_id:
                route = self.evidence.resolve(event.route_id)
                self._count("compiler_saved_route_reads")
            elif key in self.resolved_requests:
                route = self.evidence.resolve(self.resolved_requests[key])
                self._count("compiler_route_reuses")
            elif self.registry.routing is None:
                return problem("route_service_unavailable", None, "Routing service or explicit applicable route ID")
            else:
                self._count("compiler_route_requests")
                with meter_routing(self.runtime):
                    fetched = self.registry.routing.get_route(key)
                route = self.evidence.resolve(fetched.route_id)
            summary = self._route_summary(route)
            if (route.origin_id, route.destination_id) != (origin, destination):
                return problem("route_endpoints", [route.origin_id, route.destination_id], f"{origin} → {destination}", summary)
            if route.requested_mode != key.mode or route.departure_at != key.departure_at:
                return problem("route_request_mismatch", [route.requested_mode, route.departure_at],
                               f"{key.mode} at {key.departure_at.isoformat()}", summary)
            # Explicit route IDs may carry Valhalla options from their original request.
            # Implicit requests are bound to the exact default options in the current draft.
            if not event.route_id and route.options != key.options:
                return problem("route_options_mismatch", jsonable(route.options), "Exact requested options", summary)
            if (route.status not in {RouteStatus.OK, RouteStatus.WALK_ONLY}
                    or route.arrival_at is None or route.duration_seconds <= 0):
                return problem("unconfirmed_route", str(route.status), "Confirmed route and positive duration", summary)
            if not event.route_id:
                self.resolved_requests[key] = route.route_id
            return route, None
        except RoutingError as exc:
            detail = {"requested_route_id": event.route_id, "http_status": getattr(exc, "http_status", None),
                      "error_code": getattr(exc, "error_code", None), "message": str(exc)}
            return problem(exc.code, str(exc), "Applicable confirmed route", detail)

