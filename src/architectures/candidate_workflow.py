"""Persist, independently check and repair a compiled Fixed Workflow candidate."""

from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
import json

from ..checks import validate_trip
from ..checks.snapshot_feasibility import assess_snapshot
from ..contracts import jsonable
from .decision_checks import DecisionChecks
from .decisions import DECISION_SCHEMAS, nullable, object_schema, schema_issues
from .plan_compiler import CompileIssue, PlanCompiler, decision_binding

MAX_REPAIRS = 2
VALIDATION_STAGE = {
    "BUDGET_EXCEEDED": "stay", "SNAPSHOT_BUDGET_EXCEEDED": "stay",
    "UNKNOWN_STAY_PRICE": "stay", "ROOM_CAPACITY": "stay", "STAY_OFFER_SCOPE": "stay",
}


def _validation_issues(compiled, strict, snapshot, state):
    event_indices = {item["id"]: index for index, item in enumerate(compiled.payload["items"])}
    seen = set()
    problems = [*strict["input_errors"], *strict["violations"]]
    if snapshot is None:
        problems.extend(strict["incomplete_data"])
    else:
        problems.extend(snapshot["blockers"])
        problems.extend(snapshot["violations"])
    result = []
    for issue in problems:
        code = issue["code"]
        ref = issue.get("reference_id") or issue.get("object_id")
        key = (code, ref)
        if key in seen:
            continue
        seen.add(key)
        index = event_indices.get(ref)
        stage = VALIDATION_STAGE.get(code, "itinerary")
        field = ("offer_id",) if stage == "stay" else ("events", index) if index is not None else ("events",)
        affected = (ref,) if ref else ()
        route = None
        if code == "SNAPSHOT_QUOTE_MISSING":
            trip = state.decision("transport")
            if ref == state.decision("stay").offer_id:
                stage, field = "stay", ("offer_id",)
            elif ref in (trip.outbound_id, trip.return_id):
                stage = "transport"
                field = ("outbound_id",) if ref == trip.outbound_id else ("return_id",)
            else:
                choice_index = next((i for i, choice in enumerate(state.decision("activities").activities)
                                     if choice.offer_id == ref), None)
                if choice_index is not None:
                    stage, field = "activities", ("activities", choice_index)
        if index is not None:
            event = compiled.payload["items"][index]
            affected = (*affected, event["reference_id"])
            route = compiled.provenance["events"][index]["route_evidence"]
            choice = state.decision("itinerary").events[index]
            if code in {"OUTSIDE_OPENING_HOURS", "UNKNOWN_OPENING_HOURS", "MEAL_TYPE", "UNKNOWN_FULL_PRICE"} and choice.activity_index is not None:
                stage, field = "activities", ("activities", choice.activity_index)
        result.append(CompileIssue(code, {k: v for k, v in issue.items() if k not in {"code", "message"}},
                                   issue.get("message", code), stage, field, index, affected, route))
    return result


def _transfer_dependencies(state, issue, feedback):
    details = issue.details
    if not details or not details["fixed_window_deficit_seconds"]:
        return []
    events = state.decision("itinerary").events
    index = issue.event_index
    previous = events[index - 1]
    departure = events[index].start_at
    def same_day(event):
        return event.start_at is not None and event.start_at.date() == departure.date()

    before_previous = events[index - 2] if index > 1 else None
    earliest_previous = (before_previous.start_at + timedelta(minutes=before_previous.duration_minutes)
                         if before_previous and before_previous.start_at and before_previous.duration_minutes else None)
    latest_previous = details["latest_next_start"] - timedelta(
        seconds=details["duration_seconds"], minutes=previous.duration_minutes or 0)
    movable_previous = (previous.kind in {"check_out", "check_in", "visit", "meal", "rest"} and same_day(previous)
                        and previous.duration_minutes and (earliest_previous is None or earliest_previous <= latest_previous))
    result = []
    if movable_previous:
        result.append(("events", index - 1, "start_at"))
    feedback_fields = [error.get("field") for error in (feedback or {}).get("diagnostics", ())]
    if movable_previous and ["events", index + 2] not in feedback_fields:
        return result
    earliest = details["arrival_at"] + timedelta(minutes=events[index + 1].duration_minutes or 0)
    # Follow the same-day ordered suffix only while its fixed starts still conflict.
    # For unresolved intervening transfers, zero is a lower bound, not a route estimate.
    for offset, event in enumerate(events[index + 2:index + 6], start=index + 2):
        if not same_day(event) or event.start_at >= earliest:
            break
        result.append(("events", offset, "start_at"))
        if event.kind == "buffer" and (event.duration_minutes or 0) > details["required_departure_buffer_minutes"]:
            result.append(("events", offset, "duration_minutes"))
        earliest += timedelta(minutes=event.duration_minutes or 0)
    return result


def _repair_targets(state, issues, patch_targets, feedback=None):
    targets = {}
    itinerary_indices = set()
    pending_activities = []
    for issue in issues:
        if issue.stage == "activities":
            pending_activities.append(issue)
        if issue.event_index is not None:
            itinerary_indices.add(issue.event_index)
    if pending_activities:
        selected = {i.field[1] for i in pending_activities if len(i.field) > 1 and isinstance(i.field[1], int)}
        itinerary_indices.update(i for i, event in enumerate(state.decision("itinerary").events)
                                 if event.activity_index is not None and (not selected or event.activity_index in selected))
    for stage, schema in DECISION_SCHEMAS.items():
        local = [issue for issue in issues if issue.stage == stage]
        dependencies = set()
        # A budget conflict can be addressed at any paid selection stage.
        if any(issue.code in {"BUDGET_EXCEEDED", "SNAPSHOT_BUDGET_EXCEEDED",
                              "quoted_budget_exceeded"} for issue in issues):
            local.append(CompileIssue("budget_selection", None, "Any compatible selection", stage, ()))
        if stage == "itinerary" and pending_activities:
            events = state.decision("itinerary").events
            for index in itinerary_indices:
                local.append(CompileIssue("activity_timing", None, "Keep activity timing applicable", stage, ("events", index)))
                for adjacent in (index - 1, index + 1):
                    if 0 <= adjacent < len(events) and events[adjacent].kind == "transfer":
                        local.append(CompileIssue("dependent_route", None, "Reassess adjacent route", stage, ("events", adjacent)))
        if stage == "itinerary":
            for issue in issues:
                if issue.code == "transfer_overlap":
                    following = issue.event_index + 1
                    local.append(CompileIssue("next_event_timing", None, "Reassess following start time",
                                              stage, ("events", following)))
                    dependencies.update(_transfer_dependencies(state, issue, feedback))
        local.extend(CompileIssue("dependent_event_timing", None, "Reassess the adjacent time boundary", stage, field)
                     for field in sorted(dependencies))
        if local:
            for path, spec in patch_targets(schema, local).values():
                # These existing start times and the selected buffer duration cannot be cleared.
                # The outer repair schema adds null back as the explicit skip operation.
                if path in dependencies:
                    spec = spec["anyOf"][0]
                targets[f"fix_{len(targets)}"] = (stage, path, spec)
    return targets


def _offer_evidence(registry, state, stages):
    evidence = {}
    for stage, kind_names in {"transport": ("search_transport",), "stay": ("search_stays",),
                              "activities": ("search_places", "search_food")}.items():
        if stage not in stages:
            continue
        refs = set(state.stages[stage].tool_refs)
        evidence[stage] = [
            registry.search_view(event["name"], event["result"]) for event in registry.runtime.events
            if event["seq"] in refs and event.get("name") in kind_names and "items" in event["result"]
        ][:6]
    return evidence


def _repair(client, registry, state, issues, compiled, number, feedback=None):
    # Reuse the path-based, schema-checked replacement protocol from initial decisions.
    from .typed_workflow import _patch_targets, _replace_at, _stage_failure, selection_facts

    targets = _repair_targets(state, issues, _patch_targets, feedback)
    schema = object_schema(edits=object_schema(**{key: spec if "anyOf" in spec else nullable(spec)
                                                  for key, (_, _, spec) in targets.items()}),
                           reconfirm_activity_indices={"type": "string", "enum": ["confirmed", "unchanged"]})
    stages = {stage for stage, _, _ in targets.values()}
    decisions = {stage: jsonable(state.decision(stage)) for stage in stages}
    public_request = jsonable(state.request)
    public_request["budget_minor"] = public_request.pop("budget_kopecks")
    task = {"candidate_id": compiled.candidate_id, "repair": number, "request_version": state.request_version,
            "request": public_request, "revealed_preferences": state.revealed_preferences,
            "snapshot_policy": registry.snapshot_policy, "decision_versions": compiled.provenance.get(
                "decision_versions", {name: state.stages[name].version for name in DECISION_SCHEMAS}),
            "decisions": decisions, "diagnostics": issues, "facts": selection_facts(state, registry, "itinerary"),
            "evidence": _offer_evidence(registry, state, stages),
            "repair_fields": {key: [stage, *path] for key, (stage, path, _) in targets.items()}}
    if feedback is not None:
        task["previous_rejection"] = feedback
    if any(issue.code == "transfer_overlap" for issue in issues):
        task["timing_guidance"] = (
            "Use the measured duration and both neighboring time bounds. The measured route ID is tied to its "
            "original endpoints, mode and departure. Clear it for changed requests. Move only the supplied fields "
            "and preserve opening hours, user time requirements, rest and the mandatory return buffer. If these editable "
            "fields cannot resolve the conflict, leave them unchanged; a wider revision would need separate evidence."
        )
        if any(issue.details and issue.details.get("fixed_window_deficit_seconds") for issue in issues):
            task["timing_scope_limit"] = (
                "The measured duration does not fit the two fixed bounds. Only the listed neighboring fields may "
                "change. Any change outside this scope is a wider revision, not an available repair."
            )
    messages = [{"role": "system", "content": (
        "Return the typed replacement fields only. Use null to skip an optional replacement of a required value. "
        "For naturally nullable fields return the previous value if unchanged. "
        "Clear route_id on changed route requests unless you have another applicable saved route. "
        "If activities change, verify the meaning of every activity_index and use confirmed. "
        "When replacing an entire activities array or decision, include all valid activities for the other dates. "
        "Keep unlisted choices intact. Never rewrite a ManualPlan."
    )}, {"role": "user", "content": json.dumps(jsonable(task), ensure_ascii=False)}]
    try:
        reply = client.generate(messages, [], registry.runtime, "workflow", schema)
    except Exception as exc:
        failure = _stage_failure(client, "repair", exc)
        if failure is None:
            raise
        return None, failure.status, {"diagnostics": jsonable(failure.diagnostics), "repair_fields": task["repair_fields"]}
    attempt = {"answer": reply.text, "repair_fields": task["repair_fields"]}

    def reject(diagnostics):
        return None, "invalid_repair", {**attempt, "diagnostics": jsonable(diagnostics)}

    try:
        if any(item.get("type") == "function_call" for item in reply.output):
            raise ValueError("tool call during repair")
        payload = json.loads(reply.text)
    except (ValueError, TypeError, RecursionError):
        return reject([{"code": "invalid_json"}])
    malformed = schema_issues("repair", payload, schema)
    if malformed:
        return reject(malformed)
    amended = deepcopy(decisions)
    for key, (stage, path, spec) in targets.items():
        value = payload["edits"][key]
        if value is not None or "anyOf" in spec:
            amended[stage] = _replace_at(amended[stage], path, value)
    changed = {stage for stage in amended if amended[stage] != decisions[stage]}
    if not changed:
        return reject([{"code": "no_change"}])
    if "activities" in changed and payload["reconfirm_activity_indices"] != "confirmed":
        return reject([{"code": "stale_activity_indices"}])

    updated = deepcopy(state)
    checks = DecisionChecks(updated, registry, check_saved_routes=False)
    for stage in DECISION_SCHEMAS:
        if stage not in changed:
            continue
        decision, errors = checks.validate(stage, amended[stage])
        if errors:
            return reject(errors)
        entry = updated.stages[stage]
        updated.stages[stage] = replace(entry, version=entry.version + 1, decision=decision)
    # Activity-index meaning was explicitly confirmed even when event positions remain unchanged.
    if "activities" in changed and "itinerary" not in changed:
        entry = updated.stages["itinerary"]
        updated.stages["itinerary"] = replace(entry, version=entry.version + 1)
    updated.itinerary_binding = decision_binding(updated, registry.catalogs)
    return updated, "accepted", {**attempt, "diagnostics": []}


def complete_candidate(client, registry, state, *, repair=None, max_repairs=MAX_REPAIRS):
    from .typed_workflow import _stage_failure

    runtime = registry.runtime
    compiler = PlanCompiler(registry)
    state.itinerary_binding = decision_binding(state, registry.catalogs)
    runtime.event("workflow", "candidate_draft", request_version=state.request_version, workflow_state=state)
    compiled, issues, feedback = None, [], None
    version, stop = 1, "repair_limit"
    for attempt in range(max_repairs + 1):
        try:
            if compiled is None:
                runtime.event("workflow", "stage", stage="compile", candidate_version=version)
                compiled = compiler.compile(state, version)
                issues = compiled.issues
                runtime.event("workflow", "candidate_compilation", candidate_id=compiled.candidate_id, candidate_version=version,
                              request_version=state.request_version, issues=issues, route_ids=compiled.route_ids)
                if compiled.plan is not None:
                    # Append to the run journal before calling an independent check.
                    runtime.event("workflow", "candidate_materialized", candidate_id=compiled.candidate_id,
                                  candidate_version=version, request_version=state.request_version,
                                  plan=compiled.payload, provenance=compiled.provenance, route_ids=compiled.route_ids)
                    runtime.check()
                    runtime.event("workflow", "stage", stage="validation", candidate_version=version)
                    runtime.counts["compiler_validation_calls"] = runtime.counts.get("compiler_validation_calls", 0) + 1
                    strict = validate_trip(registry.catalogs, state.request, compiled.plan, context=registry.context,
                                           route_evidence=registry.route_evidence).to_dict()
                    snapshot = (assess_snapshot(registry.catalogs, state.request, compiled.payload, strict, registry.snapshot_policy)
                                if registry.snapshot_policy else None)
                    runtime.event("workflow", "candidate_validation", candidate_id=compiled.candidate_id, strict=strict,
                                  snapshot_feasibility=snapshot)
                    if strict["exit_code"] == 0 or (snapshot and snapshot["status"] == "passed"):
                        runtime.event("workflow", "stage", stage="final", candidate_id=compiled.candidate_id)
                        runtime.event("workflow", "candidate_stop", reason="accepted", candidate_id=compiled.candidate_id)
                        return state, "completed", [compiled.payload], "Independent candidate check passed", []
                    issues = _validation_issues(compiled, strict, snapshot, state)
            if not issues or any(not issue.repairable for issue in issues):
                stop = "unrepairable"
                break
            if attempt == max_repairs:
                break
            runtime.event("workflow", "stage", stage="repair", candidate_version=version)
            repair_candidate = repair or _repair
            updated, status, review = repair_candidate(client, registry, state, issues, compiled, attempt + 1, feedback)
            runtime.event("workflow", "candidate_repair", candidate_id=compiled.candidate_id,
                          repair_attempt=attempt + 1, status=status, original_issues=issues,
                          accepted_state_binding=state.itinerary_binding, **review)
            if status in {"resource_limit", "provider_error", "insufficient_data"}:
                stop = status
                break
            if updated is not None:
                state, compiled, version, feedback = updated, None, version + 1, None
                runtime.event("workflow", "candidate_draft", request_version=state.request_version,
                              candidate_version=version, workflow_state=state)
            else:
                feedback = review
        except Exception as exc:
            failure = _stage_failure(client, "compile", exc)
            if failure is None:
                raise
            stop = failure.status
            break
    runtime.event("workflow", "candidate_stop", reason=stop, candidate_version=version, diagnostics=issues)
    status = {"resource_limit": "budget_exhausted", "provider_error": "error"}.get(stop, "insufficient_data")
    return state, status, [], f"Candidate stopped: {stop}", [f"{i.code}: {i.required}" for i in issues]

