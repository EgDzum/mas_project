"""Program-owned stages. The model chooses offers and order, never route times."""
from dataclasses import replace
from datetime import date, datetime, time, timedelta, timezone
import json
from zoneinfo import ZoneInfo

from .common import session
from .decisions import (DECISION_SCHEMAS, ID, INTEGER, MEALS, MODES, STRING, StayDecision,
                        TransportDecision, WorkflowState, array_schema, choices, nullable,
                        object_schema, schema_issues)
from .joint_workflow import Evidence
from .plan_compiler import check_public_request
from .typed_workflow import STAY_RULES, TRANSPORT_RULES
from ..checks import validate_trip
from ..checks.snapshot_feasibility import assess_snapshot
from ..contracts import jsonable, strict_json
from ..runtime import LimitExceeded
from ..planning_memory import stage_view
from .. import event_contract as flat
from ..temporal import HOTEL, PlanningIntent, Stop, TemporalScheduler

STAGES = ("transport", "accommodation", "activities", "food")
MODE = choices(*MODES)
DAY = {**STRING, "description": "Local YYYY-MM-DD"}
FIELDS = dict(key=ID, day=DAY, minutes=INTEGER, mode=MODE)
STOP = {"anyOf": [
    object_schema(kind=choices("visit"), **FIELDS, offer_id=ID, booking_id=nullable(ID)),
    object_schema(kind=choices(*HOTEL), **FIELDS),
]}
MEAL = object_schema(**FIELDS, offer_id=ID, meal_type=choices(*MEALS), booking_id=nullable(ID),
                     before_key=ID, onward_mode=MODE)
DECISIONS = {
    "transport": DECISION_SCHEMAS["transport"],
    "accommodation": DECISION_SCHEMAS["stay"],
    "activities": object_schema(stops=array_schema(STOP, 20), return_mode=MODE),
    "food": object_schema(meals=array_schema(MEAL, 20)),
}
SCHEMAS = {stage: object_schema(status=choices("completed", "insufficient_data"),
                                decision=nullable(shape), unresolved=array_schema(STRING, 5))
           for stage, shape in DECISIONS.items()}
CATALOG = dict(zip(STAGES, ("transport", "stays", "places", "food"), strict=True))
GOALS = {
    "transport": TRANSPORT_RULES,
    "accommodation": STAY_RULES,
    "activities": (
        "Order visits, check_in, overnight rest, check_out and required baggage operations. "
        "Use each hotel anchor once. Rest in the occupied room must reach midnight. "
        "Cover required dates and places. Leave time and money for meals on required dates. "
        "Choose distinct meaningful keys other than 'return'. Catalog minutes are suggestions. mode is incoming, "
        "return_mode is the last leg to the departure terminal. Do not include meals yet."
    ),
    "food": (
        "Check hotel_breakfast before adding a paid breakfast. An outside breakfast is allowed. "
        "Inclusion alone does not schedule a meal or confirm hours. Inspect price_basis and service_notes. "
        "A coffee and pastry estimate cannot confirm the cost of a full meal. "
        "Insert meals by naming the existing stop immediately AFTER each meal in before_key "
        "or 'return' for the trip home. Use distinct new keys. For each insertion specify "
        "incoming mode and onward_mode to the anchor. For multiple meals at one anchor list "
        "in order and match the connecting modes. Respect confirmed hours, meal_types, "
        "dates, potential gaps and budget. Gaps do not include new travel. "
        "Use key names different from existing keys and 'return'. Times will be recomputed."
    ),
}


def apply_choice(intent, stage, value, offers):
    def shown(ref, booking=None):
        if ref not in offers:
            raise ValueError(f"Unseen {stage} ID: {ref}")
        if booking and not any(b["id"] == booking for b in offers[ref].get("booking_confirmations", ())):
            raise ValueError(f"Unseen confirmation for {ref}")

    if stage == "transport":
        for ref in value.values():
            shown(ref)
        return PlanningIntent(TransportDecision(**value))
    if stage == "accommodation":
        shown(value["offer_id"])
        return replace(intent, stay=StayDecision(**value))

    def stop(row):
        if "offer_id" in row:
            shown(row["offer_id"], row.get("booking_id"))
        day = date.fromisoformat(row["day"])
        if day.isoformat() != row["day"]:
            raise ValueError("Expected YYYY-MM-DD")
        return Stop(**{**row, "day": day})

    if stage == "activities":
        stops = tuple(stop(row) for row in value["stops"])
        if not stops or any(x.key == "return" for x in stops):
            raise ValueError("Provide stops with unique keys other than return")
        return replace(intent, stops=stops, return_mode=value["return_mode"])

    anchors = {x.key: [] for x in intent.stops}
    anchors["return"] = []
    for row in value["meals"]:
        meal = dict(row)
        key, onward = meal.pop("before_key"), meal.pop("onward_mode")
        if meal["key"] == "return":
            raise ValueError("Reserved meal key: return")
        if key not in anchors:
            raise ValueError(f"Unknown insertion key: {key}")
        group = anchors[key]
        if group and group[-1][1] != meal["mode"]:
            raise ValueError("Inconsistent connecting modes before " + key)
        group.append((stop(dict(meal, kind="meal")), onward))
    stops = []
    last = intent.return_mode
    for anchor in (*intent.stops, None):
        group = anchors[anchor.key if anchor else "return"]
        stops.extend(meal for meal, _ in group)
        if anchor:
            stops.append(replace(anchor, mode=group[-1][1]) if group else anchor)
        elif group:
            last = group[-1][1]
    return replace(intent, stops=tuple(stops), return_mode=last)


def compact_state(state, zone):
    if state is None:
        return None
    local = ZoneInfo(zone)
    result = {key: getattr(state, key) for key in (
        "version", "arrival", "departure", "terminal_in", "terminal_out", "cutoff", "buffer_minutes",
        "stay_location", "check_in_from", "check_out_until", "rest_minutes_per_night", "hotel_breakfast",
        "quality_notes",
        "remaining_minor", "currency", "walking_minutes")}
    result.update(transport=state.intent.transport, stay=state.intent.stay, return_mode=state.intent.return_mode,
                  obligations=[(i.code, i.expected, i.field) for i in state.pending],
                  potential_gaps=[(ref, lo.astimezone(local), hi.astimezone(local))
                                  for ref, lo, hi in state.potential_gaps])
    if state.waits:
        result["gap_details"] = [
            {k: row[k] for k in ("kind", "access", "before_key", "reserve_seconds")}
            for row in state.waits]
    visits = [e for e in state.events if e.kind not in ("outbound", "transfer", "return", "buffer")]
    result["ordered_stops"] = [
        dict(key=x.key, kind=x.kind, location_id=x.offer_id or state.stay_location, day=x.day,
             minutes=x.minutes, provisional_start=e.start_at, incoming=x.mode)
        for x, e in zip(state.intent.stops, visits, strict=True)]
    return jsonable(result)


def meal_bounds(registry):
    """Optimistic independent minima. No particular offer or position selected."""
    r = registry.request
    result = {}
    for offset in range(r.nights + 1):
        day = r.start_date + timedelta(days=offset)
        if not (r.constraints.meals_on_both_dates or r.constraints.required_meals):
            continue
        rows = [item for item in registry.catalogs["food"].items
                if any(h.date == day and h.status == "open" for h in item.opening_hours)]
        for kind in r.constraints.required_meals or ("any",):
            items = [item for item in rows if kind == "any" or kind in (item.meal_types or ())]
            prices = [item.price.amount_minor for item in items if item.price.currency == r.currency
                      and item.price.amount_minor is not None]
            result[f"{day}/{kind}"] = {
                "minutes": 1,
                "group_minor": min(prices)*r.adults if items and len(prices) == len(items) else None}
    return result


def reserve_issue(state, bounds, zone):
    # Optimistic bound: ignore flexible hotel operations and unconfirmed transfer times.
    cost = sum(row["group_minor"] or 0 for row in bounds.values())
    available = state.remaining_minor + state.costs_minor.get("city", 0)
    if available < cost:
        return {"code": "meal_reserve", "remaining_minor_before_city": available, "quoted_minimum_minor": cost}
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


class InvalidDecision(ValueError):
    """Malformed model response, distinct from a runtime or provider failure."""


def decide(client, registry, stage, context, evidence, feedback, *, batch=None):
    runtime = registry.runtime
    kind = CATALOG[stage]
    allowed = {"search_" + kind, "get_item"}
    if stage != "transport":
        allowed.add("get_route_matrix")
    task = dict(context, stage=stage, goal=GOALS[stage], revision=feedback)
    content = registry.workflow_contract == "sequential_pool_v2"
    if content:
        if stage == "activities":
            task["goal"] = GOALS[stage].replace("Choose distinct meaningful keys other than 'return'. ",
                "Only attractions now. Leave meals for Food. Event keys are assigned later. ")
        if stage == "food":
            task["goal"] = GOALS[stage].replace("Use distinct new keys. ", "").replace(
                "Use key names different from existing keys and 'return'. ",
                "Copy before_key exactly from this parent's ordered_stops or use 'return'. List meals in insertion order. ")
    if feedback:
        task["already_seen"] = list(evidence.offers[kind]) if content else list(evidence.offers[kind].values())
    if not content or not feedback or stage == "transport" or not evidence.offers[kind]:
        runtime.event("workflow", "stage", stage=stage + "_search")
        before = len(runtime.events)
        turns = 1 if content and (stage != "transport" or feedback) else 2
        prompt = ("Search this stage only. Use total and next_offset or change optional filters for diverse "
                  "results. For places prefer tag to exact category. Matrices use physical IDs and are estimates. "
                  "Two turns, up to six calls total. Skip repeated searches. Finish without a recap.")
        if content:
            prompt = (f"Use up to six tool calls in {turns} search turn(s). Request diverse pages. No summary. "
                      "Activities searches attractions only. Cafes belong to Food. A missing exact tag is inconclusive. "
                      "Use physical points and route estimates for geography, never an exact city center tag.")
        if content and turns == 1 and not evidence.offers[kind]:
            # At entry there is no eligible offer to inspect. A location ID
            # from an earlier stage is not a catalog offer.
            allowed.discard("get_item")
            prompt += f" No {kind} offers yet. Search this catalog. Use {{}} if filters are uncertain."
        session(client, registry, "workflow", stage_view(task) if content else task,
                allowed=allowed, discovery_turns=turns, discovery_tools=6,
                history=[{"role": "system", "content": prompt}])
        evidence.collect(runtime.events[before:])
    if content and stage == "transport":
        from ..transport_coverage import cover
        task["coverage"] = cover(registry, evidence, context["optimistic_meal_reserves_excluding_travel"],
                                 task["arrive_home_by"], revisit=bool(feedback))
    task.pop("already_seen", None)
    task.update(offers=list(evidence.offers[kind].values()), searches=evidence.lookups,
                estimates=[{k: v for k, v in row.items() if k != "provenance"} for row in evidence.routes.values()])
    if content:
        task["searches"] = [s for s in evidence.lookups if s["tool"] == "search_"+kind]
        if not task["offers"]:
            code = ("not_searched" if not task["searches"] else "search_rejected" if all(
                "error" in search for search in task["searches"]) else "no_matches")
            runtime.event("workflow", "no_stage_evidence", stage=stage, code=code)
            return [], [f"{code}: no {kind} IDs for submission. Search again using supported filters."]
        if stage == "transport":
            from ..checks.snapshot_feasibility import PILOT
            if registry.snapshot_policy == PILOT:
                from ..transport_coverage import arrival_gaps
                task["arrival_gaps"] = arrival_gaps(registry, task["offers"])
            task["offers"] = [{k: v for k, v in card.items() if v is not None} for card in task["offers"]]
            task["coverage"].pop("searches")
            task["coverage"].pop("observed_departures")
    if content:
        task = stage_view(task)
    runtime.event("workflow", "stage", stage=stage)
    messages = [{"role": "system", "content": (
        "Choose only the current stage from shown offers. Never generate transfers, exact times or route IDs. "
        "Respect previous choices and pending obligations. Use confirmed hours and quoted group costs. "
        "Unknowns remain uncertain. If impossible, return insufficient_data with null decision and a reason."
    )}, {"role": "user", "content": json.dumps(jsonable(task), separators=(",", ":"), ensure_ascii=False)}]
    schema = batch or SCHEMAS[stage]
    if batch:
        messages[0]["content"] = (
            "Choose ranked diverse branches for this stage only, using only shown offers and parent IDs. "
            "One parent may have several children. Preserve meaningful tradeoffs and vary content. "
            "No route IDs or exact computed times. Respect pending obligations and unknowns. "
            "Apply shared_parent_fields and shared_offer_fields to each row. "
            "Use short unique child IDs. Explain changes briefly. If impossible set branches=[] and explain in unresolved.")
        if flat.enabled(runtime) and stage in ("activities", "food"):
            messages[0]["content"] += " " + flat.GUIDE
        if content and stage == "activities":
            messages[0]["content"] += (" Include visits. One check_in, rest during stay and one check_out. "
                                       "Pending meals belong to Food, never add or reject for them here.")
    reply = client.generate(messages, [], runtime, "workflow", schema)
    if any(item.get("type") == "function_call" for item in reply.output):
        raise InvalidDecision("Unexpected tool call in decision")
    try:
        answer = strict_json(reply.text)
    except (ValueError, RecursionError, TypeError) as exc:
        raise InvalidDecision(f"Invalid decision JSON: {exc}") from exc
    issues = schema_issues(stage, answer, schema)
    if issues:
        raise InvalidDecision(f"{issues[0].field}: {issues[0].expected}")
    if batch:
        return answer["branches"], answer["unresolved"]
    if answer["status"] == "insufficient_data":
        return None, answer["unresolved"]
    if answer["decision"] is None:
        raise InvalidDecision("Missing decision")
    return answer["decision"], answer["unresolved"]


def revision_target(stage, state):
    problem = state.diagnostic
    code = problem.code
    if code.startswith("transport_") or code in {"return_deadline", "incompatible_transport_times"}:
        return "transport"
    if code.startswith("stay_") and code != "stay_order":
        return "accommodation"
    if code == "activity_window_too_short":
        fields = problem.observed.get("affected_transport_fields", ())
        if fields:
            return "transport"
    if code == "time_lower_bound" and any(
            stop.key == problem.keys[0] and stop.day == state.departure.date() for stop in state.intent.stops):
        return "transport"
    if stage == "food" and (code.startswith(("insufficient_rest", "daily_visit", "required_visit"))
                            or code in {"rest_outside_stay", "missing_check_in", "missing_check_out"}):
        return "activities"
    return stage


def validate(registry, state):
    candidate = state.candidate
    runtime = registry.runtime
    runtime.event("workflow", "stage", stage="validation")
    strict = validate_trip(registry.catalogs, registry.request, candidate.plan,
                           context=registry.context, route_evidence=registry.route_evidence).to_dict()
    snapshot = (assess_snapshot(registry.catalogs, registry.request, candidate.payload, strict, registry.snapshot_policy)
                if registry.snapshot_policy else None)
    runtime.event("workflow", "candidate_validation", candidate_id=candidate.candidate_id,
                  strict=strict, snapshot_feasibility=snapshot)
    if strict["exit_code"] == 0 or (snapshot and snapshot["status"] == "passed"):
        return None
    return {"violations": strict["violations"], "blockers": snapshot["blockers"] if snapshot else strict["incomplete_data"]}


def run_sequential(client, registry):
    runtime, request = registry.runtime, registry.request
    public = WorkflowState(request, registry.request_version)
    evidence = {stage: Evidence(registry) for stage in STAGES}
    accepted, states, notes = {}, {}, {}
    revisions = 0

    def finish(status, reason, plans=()):
        runtime.event("workflow", "sequential_stop", status=status, reason=reason, revisions=revisions)
        return {"status": status, "plans": list(plans), "explanation": reason,
                "unresolved": [note for stage in STAGES for note in notes.get(stage, ())] +
                              ([] if plans else [reason]),
                "workflow_state": jsonable({"decisions": {k: accepted[k] for k in states}, "states": states, "revisions": revisions})}

    runtime.event("workflow", "stage", stage="admission")
    issue = check_public_request(public, registry)
    if issue:
        return finish("insufficient_data", issue.code)
    if not (request.preferences.pace and request.preferences.interests and request.budget_minor is not None):
        session(client, registry, "workflow", public.project("clarification", registry.snapshot_policy),
                allowed={"ask_user"}, discovery_turns=3, discovery_tools=3, question_answers=public.answers,
                history=[{"role": "system", "content": "Ask only useful missing preferences, then finish."}],
                stop_at_question_limit=True)
    public.revealed_preferences = dict(registry.revealed)
    base = public.project("clarification", registry.snapshot_policy)
    if registry.public_profile is not None:
        base["public_profile"] = jsonable(registry.public_profile)
    if registry.snapshot_policy:
        base["policy"] = "Frozen lodging quotes including Genius. Cafes walk-in, estimated prices. Unknown hours remain unknown."
    scheduler = TemporalScheduler(registry, shift_checkout=True)
    bounds = meal_bounds(registry)
    index, feedback = 0, None
    while index < len(STAGES):
        stage = STAGES[index]
        prior = states[STAGES[index-1]] if index else None
        context = dict(base, state=compact_state(prior, request.timezone))
        if stage != "food":
            context["optimistic_meal_reserves_excluding_travel"] = bounds
        target = stage
        choice = accepted.get(stage)
        reason = None
        try:
            if choice is None or feedback:
                choice = None
                choice, notes[stage] = decide(client, registry, stage, context, evidence[stage], feedback)
                if choice is None:
                    return finish("insufficient_data", f"{stage}: insufficient evidence")
                if feedback and choice == feedback.get("previous"):
                    return finish("invalid_decision", f"{stage}: unchanged rejected choice")
            else:
                runtime.event("workflow", "recheck_dependency", stage=stage)
            try:
                intent = apply_choice(prior.intent if prior else None, stage, choice,
                                      evidence[stage].offers[CATALOG[stage]])
            except ValueError as exc:
                raise InvalidDecision(str(exc)) from exc
        except LimitExceeded as exc:
            return finish("budget_exhausted", str(exc))
        except (InvalidDecision, json.JSONDecodeError) as exc:
            reason = {"code": "invalid_decision", "detail": str(exc)}
        else:
            runtime.event("workflow", "stage", stage="schedule_" + stage)
            state = scheduler.schedule(intent, complete=stage == "food")
            runtime.event("workflow", "travel_state", stage=stage, state=state)
            if state.events and state.status in {"scheduled", "partial_scheduled"}:
                waits = sorted(({"location_id": ref, "start": lo, "end": hi,
                                 "seconds": (hi.astimezone(timezone.utc)-lo.astimezone(timezone.utc)).total_seconds()}
                                for ref, lo, hi in state.potential_gaps if ref != state.stay_location),
                               key=lambda row: -row["seconds"])
                if waits:
                    runtime.event("workflow", "waiting_review", stage=stage, longest_outside_stay=waits[0],
                                  warning="Waiting at a location does not establish indoor access or comfort.")
            if state.status == "resource_limit":
                return finish("budget_exhausted", state.diagnostic.code + " " + str(state.diagnostic.observed))
            if state.diagnostic:
                target = revision_target(stage, state)
                reason = dict(status=state.status, **jsonable(state.diagnostic))
                reason.pop("route_ids", None)
                if state.diagnostic.code in {"server_unavailable", "dataset_mismatch", "route_service_unavailable"}:
                    return finish("insufficient_data", state.diagnostic.code)
            elif stage == "activities":
                missing = [i for i in state.pending if i.code not in {"daily_meal_missing", "required_meal_missing"}]
                if missing:
                    reason = {"code": "missing_program", "obligations": [i.expected for i in missing]}
                else:
                    reason = reserve_issue(state, bounds, request.timezone)
                    if reason and reason["code"] == "meal_time_reserve":
                        target = "transport"
            elif stage == "food":
                reason = validate(registry, state)
        if reason is None:
            accepted[stage], states[stage] = choice, state
            runtime.event("workflow", "stage_accepted", stage=stage, choice=choice, version=state.version)
            index += 1
            feedback = None
            continue

        runtime.event("workflow", "decision_conflict", stage=stage, target=target, choice=choice, diagnostic=reason)
        if revisions >= 2:
            return finish("insufficient_data" if reason.get("status") == "unknown" else "invalid_decision",
                          f"{stage}: {reason.get('code', 'validation')} (revision limit)")
        revisions += 1
        # Retain downstream proposals only for deterministic rechecking against the replacement.
        if target != stage:
            accepted[stage] = choice
        feedback = {"previous": accepted.get(target) if target != stage else choice,
                    "failed_stage": stage, "diagnostic": reason, "revision": revisions}
        if target != stage:
            feedback["dependent_stops_to_recheck"] = [
                {"key": x.key, "day": x.day, "offer_id": x.offer_id, "minutes": x.minutes}
                for x in intent.stops]
        index = STAGES.index(target)
        for affected in STAGES[index:]:
            states.pop(affected, None)
        runtime.event("workflow", "revision", stage=target, feedback=feedback)
    runtime.event("workflow", "stage", stage="final")
    return finish("completed", "Materialized and independently checked", [states["food"].candidate.payload])
