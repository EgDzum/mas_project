"""Bounded discovery and structured submission for the Fixed Workflow diagnostic."""

from copy import deepcopy
from dataclasses import replace
import json

from .common import DOMAIN_TOOLS, session
from .decision_checks import DecisionChecks
from .decisions import (DECISION_SCHEMAS, DecisionIssue, StageResult, WorkflowState, array_schema,
                        object_schema, schema_issues, submission_schema)
from ..contracts import jsonable
from ..llm import APIUnavailable
from ..runtime import LimitExceeded


GOALS = {
    "clarification": "Ask only if a missing preference would change a decision. A text response ends questioning.",
    "transport": "Find an outbound and return pair that leaves time in the city for required events on each date.",
    "stay": "Find one applicable stay offer for the group and trip dates. Consider the time needed to reach it.",
    "activities": "Find visits and meals on required local dates. Check windows and meal types. Use a saved booking ID if required.",
    "itinerary": "Gather route evidence as needed, then schedule the chosen activities, stay and transport.",
}

DISCOVERY = {
    "clarification": {"ask_user"},
    "transport": DOMAIN_TOOLS["transport"],
    "stay": DOMAIN_TOOLS["stay"],
    "activities": DOMAIN_TOOLS["places"],
    "itinerary": set(),
}

DRAFT_RULES = (
    "Events are chronological. Outbound and return use the selected transport. "
    "Set their start_at and duration_minutes to null; do not copy ticket times into those fields. "
    "For other events select a start with an offset. "
    "For visit and meal use the zero-based activity_index from ActivitiesDecision. Set it to null otherwise. "
    "Insert an explicit transfer between different physical locations. Each transfer chooses a mode and start, "
    "and leaves duration_minutes null. Budget enough time before the next event using the observed route "
    "duration; do not assume a five-minute walk without evidence. Use route_id only when its endpoints, "
    "mode and exact departure match this event, otherwise leave it null for the compiler. "
    "Only transfers use mode and route_id. Buffer stays at the current point, or at the return terminal "
    "when directly before return. Include positive visit, meal, rest and buffer durations. "
    "Select positive durations for check-in, checkout and luggage actions. "
    "Preserve opening windows, minimum rest and the required departure buffer. The compiler checks exact routes and cost."
)

ROUTE_DISCOVERY = {"get_route_matrix", "get_route"}
ROUTE_GUIDANCE = (
    "An undated walk matrix is a preliminary estimate only and does not save route IDs. Prefer a small matrix "
    "with relevant physical location IDs. For public transport request a dated route at the intended departure. "
    "Car represents driving, not taxi evidence. Missing cells and failed or unavailable results mean unknown "
    "accessibility, not zero duration. Only an applicable exact route can prove an itinerary leg."
)
STAY_RULES = (
    "The budget is an upper bound, not a goal to minimize spending. Compare room price, location, travel time, "
    "walking preference, pace and remaining budget. If useful, compare shortlisted location_ids to arrival or "
    "return terminals with routing tools. Use offer_id only for the lodging quote. Without route evidence, "
    "describe accessibility as unknown; a neighborhood label does not prove access to the city center."
)
MAX_SUBMISSIONS = 3
COVERAGE_ISSUES = {"required_visit_missing", "daily_visit_missing", "daily_meal_missing", "required_meal_missing"}
TRANSPORT_RULES = (
    "Use direction, dates, times, group cost and terminals, and account for all public requirements. "
    "If required events fall on the return date, compare the time available before departure and the required buffer. "
    "If the first page shows only early returns that may truncate that day, use search_transport with departure_time_from "
    "to examine a later window before ending Discovery. If outbound arrivals leave too little time on the first day, "
    "check an earlier arrival window using departure_time_to and compare arrival_at. Choose the bounds from "
    "the request and evidence. A ticket's date and time alone do not confirm opening hours, activity compatibility "
    "or a feasible plan. If no pair is supported for the public requirements, report insufficient_data in Submission."
)


def _patch_targets(schema, issues):
    paths = sorted({issue.field for issue in issues}, key=lambda path: (len(path), repr(path)))
    # An item-level repair comes before whole-array changes such as missing coverage.
    paths = [path for path in paths if not any(len(other) > len(path) and other[:len(path)] == path
                                               for other in paths)]
    targets = {}
    for path in paths:
        fragment = schema
        for part in path:
            fragment = fragment["items"] if isinstance(part, int) else fragment["properties"][part]
        targets[f"fix_{len(targets)}"] = (path, fragment)
    return targets


def _replace_at(data, path, value):
    if not path:
        return value
    parent = data
    for part in path[:-1]:
        parent = parent[part]
    parent[path[-1]] = value
    return data


def _submit(client, registry, stage, task, checks, *, previous=None, transport_conflicts=()):
    runtime = registry.runtime
    contract = DECISION_SCHEMAS[stage]
    raw, issues, unresolved = ((previous.partial, list(previous.diagnostics), previous.unresolved)
                               if previous else (None, [], ()))
    schema = submission_schema(stage)
    for version in range(1, MAX_SUBMISSIONS + 1):
        targets = _patch_targets(contract, issues) if isinstance(raw, dict) and issues else {}
        append_fields = set()
        if stage == "activities":
            for key, (path, spec) in targets.items():
                if path == ("activities",) and all(issue.code in COVERAGE_ISSUES for issue in issues):
                    remaining = spec["maxItems"] - len(raw["activities"])
                    if remaining > 0:
                        targets[key] = (path, array_schema(spec["items"], remaining))
                        append_fields.add(key)
        requested_schema = object_schema(**{key: spec for key, (_, spec) in targets.items()}) if targets else schema
        prompt = {**task, "diagnostics": issues}
        if targets:
            prompt["repair_fields"] = {key: path for key, (path, _) in targets.items()}
            prompt["previous_decision"] = raw
            prompt["repair_operations"] = {key: "append" if key in append_fields else "replace" for key in targets}
        messages = [{"role": "system", "content": (
            "Submit only JSON matching the provided schema. Use known IDs and make the requested choices. "
            "Do not repeat catalogue facts or build a ManualPlan. For repair, return only the requested fields. "
            "For append, return only new activities. For a replacement of the activities array, return the complete "
            "resulting array, including valid activities on the other dates."
        )}, {"role": "user", "content": json.dumps(jsonable(prompt), ensure_ascii=False)}]
        try:
            reply = client.generate(messages, [], runtime, "workflow", requested_schema)
        except Exception as exc:
            failure = _stage_failure(client, stage, exc)
            if failure is None:
                raise
            return replace(failure, version=version - 1, partial=raw, unresolved=unresolved,
                           diagnostics=(*issues, *failure.diagnostics))
        try:
            if any(item.get("type") == "function_call" for item in reply.output):
                raise ValueError("tool call during submission")
            value = json.loads(reply.text)
        except (ValueError, TypeError, RecursionError):
            failure = [DecisionIssue("invalid_json", stage, (), None, "A complete JSON response matching the schema")]
        else:
            failure = schema_issues(stage, value, requested_schema)
            if targets:
                if not failure:
                    amended = deepcopy(raw)
                    for key, (path, _) in targets.items():
                        replacement = [*amended["activities"], *value[key]] if key in append_fields else value[key]
                        amended = _replace_at(amended, path, replacement)
                    raw = amended
            elif not failure:
                raw = value["decision"]
                unresolved = tuple(value["unresolved"])
                if value["status"] == "insufficient_data":
                    if unresolved and raw is None:
                        return StageResult(stage, "insufficient_data", version, unresolved=unresolved)
                    failure = [DecisionIssue("invalid_status_payload", stage, (), value["status"],
                                             "Null decision and a reason for insufficient data")]
                    raw = None
                elif raw is None:
                    failure = [DecisionIssue("empty_decision", stage, (), None, "Nonempty completed decision")]
            elif isinstance(value, dict) and value.get("status") == "completed" and isinstance(value.get("decision"), dict):
                # Preserve valid siblings of malformed fields inside a decision.
                decision_failures = [replace(item, field=item.field[1:]) for item in failure
                                     if item.field[:1] == ("decision",)]
                if len(decision_failures) == len(failure):
                    raw, issues = value["decision"], decision_failures
                    unresolved = tuple(value["unresolved"])
                    runtime.event("workflow", "stage_decision_attempt", stage=stage, version=version, diagnostics=issues)
                    continue
        if not failure:
            issues = schema_issues(stage, raw, contract)
            if not issues:
                decision, issues = checks.validate(stage, raw)
                if stage == "transport" and decision is not None and transport_conflicts:
                    issues = _unchanged_transport(checks, decision, transport_conflicts)
                    if issues:
                        decision = None
                if decision is not None:
                    return StageResult(stage, "completed", version, decision, unresolved=unresolved)
                if stage == "activities":
                    issues = checks.classify_activity_windows(raw, issues, task.get("evidence", ()))
        elif not targets:
            issues = failure
            raw = None
        else:
            # Keep the original patch targets after a malformed patch.
            issues = [*issues, DecisionIssue("invalid_repair", stage, (), None, "Return the requested replacement fields")]
        runtime.event("workflow", "stage_decision_attempt", stage=stage, version=version, diagnostics=issues)
        if _transport_conflicts(issues):
            break
    return StageResult(stage, "invalid_decision", version, diagnostics=tuple(issues),
                       unresolved=unresolved, partial=raw)


def _transport_conflicts(issues):
    return tuple(issue for issue in issues if issue.details
                 and issue.details.get("classification") == "transport_conflict_for_observed_offers")


def _unchanged_transport(checks, decision, conflicts):
    previous = checks.state.decision("transport")
    fields = {field for issue in conflicts for field in issue.details["blocked_transport_fields"]}
    transport = checks.catalogs["transport"]
    issues = []
    for field in sorted(fields):
        candidate, old = (transport[getattr(pair, field)] for pair in (decision, previous))
        improved = (candidate.arrival_at < old.arrival_at if field == "outbound_id"
                    else candidate.departure_at > old.departure_at)
        if not improved:
            issues.append(DecisionIssue("transport_conflict_unchanged", "transport", (field,), candidate.id,
                                        "Choose an earlier arrival or later return for the affected leg",
                                        candidate.id))
    return issues


def _stage_failure(client, stage, exc):
    if isinstance(exc, LimitExceeded):
        return StageResult(stage, "resource_limit", diagnostics=(
            DecisionIssue("resource_limit", stage, (), str(exc), "Available run resources", repairable=False),))
    sdk_error = getattr(getattr(client, "sdk", None), "OpenAIError", ())
    if isinstance(exc, (APIUnavailable, OSError)) or isinstance(exc, sdk_error):
        return StageResult(stage, "provider_error", diagnostics=(
            DecisionIssue("provider_error", stage, (), type(exc).__name__, "Complete provider response", repairable=False),))
    return None


def selection_facts(state, registry, stage):
    transport = state.decision("transport")
    rows = {row["id"]: row for row in registry.rows["transport"]}
    outbound, returning = rows[transport.outbound_id], rows[transport.return_id]
    facts = {
        "outbound_arrival": outbound["arrival_at"],
        "arrival_location_id": outbound["to_station"]["id"],
        "return_departure": returning["departure_at"],
        "return_location_id": returning["from_station"]["id"],
    }
    if stage == "stay":
        return facts
    stay = state.decision("stay")
    lodging = next(row for row in registry.rows["stays"] if row["id"] == stay.offer_id)
    facts.update({
        "stay_location_id": lodging["original_fields"]["location_id"],
        "check_in_from": lodging["check_in_from"], "check_out_until": lodging["check_out_until"],
    })
    if stage == "itinerary":
        activity_rows = {row["id"]: row for kind in ("places", "food") for row in registry.rows[kind]}
        facts["activities"] = []
        for i, choice in enumerate(state.decision("activities").activities):
            row = activity_rows[choice.offer_id]
            facts["activities"].append({"index": i, "location_id": row["id"], "name": row["name"],
                                       "recommended_minutes": row["recommended_duration_minutes"],
                                       "windows": next(entry["intervals"] for entry in row["opening_hours"]
                                                       if entry["date"] == choice.date)})
            if choice.booking_id:
                booking = next(b for b in row["booking_confirmations"] if b["id"] == choice.booking_id)
                facts["activities"][-1]["booking_window"] = [booking["start_at"], booking["end_at"]]
    return facts


def _run_stage(client, registry, state, checks, stage, *, conflicts=(), previous=None, evidence=()):
    runtime = registry.runtime
    runtime.event("workflow", "stage", stage=stage)
    before = len(runtime.events)
    task = {**state.project(stage, registry.snapshot_policy), "stage": stage, "goal": GOALS[stage]}
    if stage in {"stay", "activities", "itinerary"}:
        task["resolved_facts"] = selection_facts(state, registry, stage)
    if stage == "transport":
        task["transport_rules"] = TRANSPORT_RULES
    available = DISCOVERY[stage]
    if stage in {"stay", "itinerary"}:
        task["routing_guidance"] = ROUTE_GUIDANCE
        if registry.routing is not None:
            available = available | ROUTE_DISCOVERY
        else:
            task["routing_availability"] = "Live routing is unavailable in this run."
    if stage == "stay":
        task["stay_rules"] = STAY_RULES
    if stage == "itinerary":
        task["draft_rules"] = DRAFT_RULES
    if conflicts:
        task["transport_revision"] = {"previous_decision": state.decision("transport"), "conflicts": conflicts,
                                      "instruction": "Improve the affected bounds. Retain the compatible leg when possible."}
    if registry.snapshot_policy:
        task["policy_rules"] = "Fixed lodging quotes, including Genius. Cafes are walk-in. Unknown hours and routes remain unknown."
    try:
        history = [{"role": "system", "content": (
            "Discover relevant evidence using the available tools. Keep the public hard constraints. "
            "When enough evidence is available, or no useful lookup remains, finish with a short text response. "
            "Submission is a separate step. A text response during discovery makes no decision."
        )}]
        if available and previous is None:
            discovery = session(client, registry, "workflow", task, history=history, allowed=available,
                                discovery_turns=3, discovery_tools=6, question_answers=state.answers)
            runtime.event("workflow", "stage_discovery", stage=stage, status=discovery["status"])
        state.revealed_preferences = dict(registry.revealed)
        if stage == "clarification":
            result = StageResult(stage, "completed", 1)
        else:
            evidence = [*evidence, *(json.loads(message["output"]) for message in history
                                     if message.get("type") == "function_call_output")]
            if stage != "itinerary" or evidence:
                task["evidence"] = evidence
            if stage in {"stay", "itinerary"} and not any(
                    result.get("route_id") and result.get("status") in {"ok", "walk_only"}
                    or any(cell["duration_seconds"] is not None for row in result.get("cells", ()) for cell in row)
                    for result in evidence):
                task["routing_evidence_status"] = "Travel time remains unknown; this stage has no usable routing evidence."
            result = _submit(client, registry, stage, task, checks, previous=previous, transport_conflicts=conflicts)
    except Exception as exc:
        result = _stage_failure(client, stage, exc)
        if result is None:
            raise
    refs = tuple(event["seq"] for event in runtime.events[before:] if event["kind"] == "tool_result")
    prior = state.stages.get(stage)
    if prior:
        result = replace(result, version=prior.version + result.version, tool_refs=(*prior.tool_refs, *refs))
    else:
        result = replace(result, tool_refs=refs)
    runtime.event("workflow", "stage_result", result=result)
    return result, evidence


def _recover_transport(client, registry, state, checks, activities, evidence):
    runtime = registry.runtime
    conflicts = _transport_conflicts(activities.diagnostics)
    if not conflicts:
        return activities
    if any(event["kind"] == "transport_backtrack" for event in runtime.events):
        return _backtrack_limit(runtime, activities)
    runtime.event("workflow", "transport_backtrack", from_stage="activities", to_stage="transport",
                  state=state, diagnostics=conflicts)
    revised, _ = _run_stage(client, registry, state, checks, "transport", conflicts=conflicts,
                            evidence=evidence["transport"])
    if revised.status != "completed":
        return replace(revised, diagnostics=(*revised.diagnostics, *conflicts))
    state.stages["transport"] = revised
    for stage in ("stay", "activities"):
        previous = state.stages[stage]
        raw = previous.partial if stage == "activities" else jsonable(previous.decision)
        decision, issues = checks.validate(stage, raw)
        if stage == "activities":
            issues = checks.classify_activity_windows(raw, issues, evidence[stage])
        runtime.event("workflow", "dependency_recheck", stage=stage, transport_version=revised.version,
                      preserved=decision is not None, diagnostics=issues)
        if decision is not None:
            entry = replace(previous, status="completed", decision=decision, partial=None, diagnostics=())
        else:
            entry = replace(previous, status="invalid_decision", decision=None, partial=raw, diagnostics=tuple(issues))
            if not _transport_conflicts(issues):
                entry, _ = _run_stage(client, registry, state, checks, stage, previous=entry, evidence=evidence[stage])
        if _transport_conflicts(entry.diagnostics):
            entry = _backtrack_limit(runtime, entry)
        state.stages[stage] = entry
        if entry.status != "completed":
            return entry
    return state.stages["activities"]


def _backtrack_limit(runtime, entry):
    runtime.event("workflow", "transport_backtrack_limit", diagnostics=entry.diagnostics)
    limit = DecisionIssue("transport_backtrack_limit", "activities", (), 1,
                          "The single transport reconsideration has been used", repairable=False)
    return replace(entry, diagnostics=(*entry.diagnostics, limit))


def run_typed_workflow(client, registry):
    from .plan_compiler import check_public_request

    runtime = registry.runtime
    state = WorkflowState(registry.request, registry.request_version)
    request_issue = check_public_request(state, registry)
    if request_issue:
        runtime.event("workflow", "request_rejected", issue=request_issue)
        return {"status": "insufficient_data", "plans": [], "workflow_state": jsonable(state),
                "explanation": request_issue.required, "unresolved": [request_issue.code]}
    checks = DecisionChecks(state, registry)
    evidence = {}
    for stage in GOALS:
        result, evidence[stage] = _run_stage(client, registry, state, checks, stage)
        state.stages[stage] = result
        if stage == "activities" and result.status == "invalid_decision":
            result = _recover_transport(client, registry, state, checks, result, evidence)
        if result.status != "completed":
            break
    last = result
    if last.stage == "itinerary" and last.status == "completed":
        from .candidate_workflow import complete_candidate
        state, status, plans, explanation, issues = complete_candidate(client, registry, state)
        return {"status": status, "plans": plans, "workflow_state": jsonable(state), "explanation": explanation,
                "unresolved": list(dict.fromkeys([*(note for stage in state.stages.values() for note in stage.unresolved), *issues]))}
    status = {"resource_limit": "budget_exhausted",
              "provider_error": "error"}.get(last.status, last.status)
    return {"status": status, "plans": [], "workflow_state": jsonable(state),
            "explanation": f"Stage {last.stage}: {last.status}",
            "unresolved": list(dict.fromkeys([*(note for stage in state.stages.values() for note in stage.unresolved),
                                             *(f"{issue.code}: {issue.expected}" for issue in last.diagnostics)]))}

