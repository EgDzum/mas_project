"""Bounded, model-authored branches over the existing sequential stages."""
from dataclasses import dataclass, replace
from datetime import time, timedelta
import json

from .decisions import ID, STRING, WorkflowState, array_schema, choices as enum, object_schema, require_shape
from .joint_workflow import Evidence
from .plan_compiler import check_public_request
from .sequential import (CATALOG, DECISIONS, STAGES, InvalidDecision, apply_choice, compact_state,
                         decide, meal_bounds, reserve_issue)
from ..contracts import digest, jsonable, strict_json
from .. import event_contract as flat
from ..checks.snapshot_feasibility import PILOT
from ..planning_memory import fact_table
from ..evaluator_v2 import EvaluatorV2
from ..profiles_v2 import QUESTIONS, Topic, disclose, discrimination
from ..runtime import LimitExceeded
from ..temporal import TemporalScheduler
from ..intent_adapter import bind, content_schema, semantic_hash
from ..transport_coverage import check_return


@dataclass(frozen=True)
class BranchLimits:
    width: int = 6
    proposals: int = 10
    internal_candidates: int = 32
    schedule_attempts: int = 72
    compiler_attempts: int = 24
    extra_rounds: int = 0

    def __post_init__(self):
        if (any(type(x) is not int or x < 1 for k, x in vars(self).items() if k != "extra_rounds")
                or type(self.extra_rounds) is not int or not 0 <= self.extra_rounds <= 3
                or not self.width <= self.proposals <= 20):
            raise ValueError("Invalid branching limits")


@dataclass(frozen=True)
class Recovery:
    minimum: int = 2
    rounds: int = 2
    transport_returns: int = 1
    return_by: str | None = None

    def __post_init__(self):
        for value, low, high in ((self.minimum, 1, 20), (self.rounds, 0, 2), (self.transport_returns, 0, 1)):
            if type(value) is not int or not low <= value <= high:
                raise ValueError("Invalid recovery limits")
        if self.return_by is not None and (type(self.return_by) is not str or
                time.fromisoformat(self.return_by).strftime("%H:%M") != self.return_by):
            raise ValueError("Expected public return deadline HH:MM")


def schema(stage, limits, *, content=False, flat_events=False):
    decision = content_schema(DECISIONS[stage]) if content else DECISIONS[stage]
    if flat_events:
        decision = flat.stage_schema(stage, decision)
    branch = object_schema(id=ID, parent_id=ID, decision=decision, change=STRING, tradeoff=STRING)
    return object_schema(branches=array_schema(branch, limits.proposals), unresolved=array_schema(STRING, 5))


def refinement_schema(parents, maximum=1):
    edit = object_schema(parent_id=enum(*parents), change=STRING, tradeoff=STRING,
                         transport=flat.optional(DECISIONS["transport"]),
                         stay=flat.optional(DECISIONS["accommodation"]),
                         program=flat.optional(flat.PROGRAM))
    return object_schema(revisions=array_schema(edit, maximum))


def revise_intent(prior, proposal, offers, key):
    intent = prior
    for field, stage in (("transport", "transport"), ("stay", "accommodation")):
        if proposal[field]:
            updated = apply_choice(intent, stage, proposal[field], offers[CATALOG[stage]])
            intent = replace(intent, **{field: getattr(updated, field)})
    if proposal["program"]:
        program = flat.decode_stage(proposal["program"], intent.stay)
        for row in program["stops"]:
            if "offer_id" in row and row["offer_id"] not in offers["food" if row["kind"] == "meal" else "places"]:
                raise ValueError("Unseen or wrong event offer")
        intent = apply_choice(intent, "activities", bind(program, key), offers["food"] | offers["places"])
    return intent


def questions(public, request):
    """Fixed development answer grid. No simulator access."""
    days = request.nights+1
    grid = {
        Topic.BREAKFAST: (False, True), Topic.CANCELLATION: (False, True),
        Topic.CUISINE: ("finnish", "italian", "international"), Topic.FORMAT: ("cafe", "restaurant"),
        Topic.THEME: ("museum", "history", "architecture"),
        Topic.MODE: ("pedestrian", "multimodal", "auto"), Topic.TRAIN: ("train", "bus"),
        Topic.PACE: (((0, 90),)*days, ((120, 180),)*days),
        Topic.WALKING: ((30, 60), (45, 90), (60, 120)),
        Topic.EXPENSE: (request.budget_minor//2, request.budget_minor*3//4),
    }
    for topic, answers in grid.items():
        field = QUESTIONS[topic][1]
        if field in public.lodging or getattr(public, field, None) not in ((), None):
            continue
        yield topic, answers


def sensitive_choices(ev, rows, public, asked):
    """Potential discomfort on a measured trip, using only the public answer grid."""
    result = {}
    for topic, answers in questions(public, ev.request):
        if topic in asked or topic not in (Topic.PACE, Topic.WALKING, Topic.EXPENSE):
            continue
        for i, row in enumerate(rows):
            if not row["snapshot"]:
                continue
            facts = row["facts"]
            if topic == Topic.WALKING and facts["walking"] is None:
                continue
            scores = [ev.public_score(facts, row["cost"], disclose(public, topic, a))[1] for a in answers]
            span = max(scores) - min(scores)
            # If even the most permissive grid answer is exceeded, a single
            # saturated score still hides a material constraint on the next edit.
            if topic == Topic.WALKING and facts["walking"] > max(a[1] for a in answers):
                span = max(span, public.weights[5] / sum(public.weights))
            if span > max(1e-9, result.get(topic, (0,))[0]):
                result[topic] = (span, i)
    return result


def contrast(ev, selection, public, asked):
    rows = selection["checks"]
    # One representative per exact signature, including tradeoffs that might
    # become non-dominated after disclosure. Do not truncate at display limit.
    pool = {}
    for i, row in enumerate(rows):
        if row["snapshot"]:
            key = digest(row["signature"])
            if key not in pool or (ev.policy != PILOT and row["cost"] < rows[pool[key]]["cost"]):
                pool[key] = i
    topics = {}
    for topic, answers in questions(public, ev.request):
        if topic in asked:
            continue
        scores = []
        for value in answers:
            p = disclose(public, topic, value)
            scores.append([ev.public_score(rows[i]["facts"], rows[i]["cost"], p)[1] for i in pool.values()])
        topics[topic] = dict(answers=answers, scores=scores, discrimination=discrimination(scores))
    ordered = sorted(topics, key=lambda t: (-topics[t]["discrimination"], t.value))
    best = next((t for t in ordered if topics[t]["discrimination"] > 0), None)
    return best, dict(pool=list(pool.values()), topics=topics, chosen=best)


def summary(selection):
    return {k: selection[k] for k in ("frontier", "selected", "rejected", "public")} | {
        "ranks": [r.get("public_rank") for r in selection["checks"]]}


def revision(topic, answer, selection):
    """Only request more authoring for unmet positive preferences."""
    if answer is None:
        return None
    facts = [row["facts"] for row in selection["checks"] if row["snapshot"]]
    if topic in (Topic.BREAKFAST, Topic.CANCELLATION) and answer:
        key = QUESTIONS[topic][1].replace(" ", "_")
        if not any(f["data"][f["stay"]][key] for f in facts):
            return "accommodation"
    if topic in (Topic.CUISINE, Topic.FORMAT):
        field = "cuisine" if topic == Topic.CUISINE else "food_type"
        if not any(answer in f["data"].get(ref, {}).get(field, ()) for f in facts for _, _, ref in f["meals"]):
            return "food"
    if topic == Topic.MODE and not any(all(x["mode"] == answer for x in f["legs"]) for f in facts):
        return "activities"
    if topic == Topic.TRAIN and not any(all(answer in f["data"][ref]["mode"] for ref in f["trains"])
                                       for f in facts):
        return "transport"
    if topic == Topic.PACE and not any(all(lo <= x <= hi for x, (lo, hi) in zip(f["visit_minutes"], answer))
                                       for f in facts):
        return "activities"
    return None


def run_pool(client, registry):
    rt, req = registry.runtime, registry.request
    limits = rt.branch_limits
    if not limits or registry.public_profile is None:
        raise ValueError("Pool requires branch limits and a v2 profile")
    flow = WorkflowState(req, registry.request_version)
    scheduler = TemporalScheduler(registry, shift_checkout=True)
    evidence = Evidence(registry)
    evaluator = EvaluatorV2(registry.catalogs, req, registry.route_evidence, policy=registry.snapshot_policy)
    bounds = meal_bounds(registry)
    nodes, layers, cache = {"root": None}, {}, {}
    pool, origins, log, questions_log = [], [], [], []
    asked = {event["result"]["topic"] for event in rt.events if event["kind"] == "tool_result"
             and event["name"] == "ask_user" and "topic" in event["result"]}
    history = dict(branches=log, questions=questions_log, origins=origins, stages=[], rounds=0)
    recovery = None
    if registry.workflow_contract == "sequential_pool_v2":
        recovery = getattr(rt, "recovery", Recovery())
        history["repairs"] = []
    repaired = set()
    selection = None

    def finish(status, reason):
        history["stop"] = reason
        history["search_incomplete"] = status != "completed"
        history["shortfall"] = [] if selection and len(selection["selected"]) >= 5 else sorted(
            {row["outcome"] for row in log if row["outcome"] != "accepted"} |
            {row["reason"] for row in (selection["rejected"] if selection else [])} |
            {"limited_generation"} | ({status} if status != "completed" else set()))
        if selection and len(selection["checks"]) == len(pool):
            history["final"] = summary(selection)
            history["display"] = []
            for i in selection["selected"]:
                row = selection["checks"][i]
                sources = {ref: evaluator.index[ref].source.source_url for ref in row["facts"]["cards"]}
                history["display"].append(dict(index=i, lineage=origins[i], cost=row["cost"], sources=sources,
                                               routes=[leg["route_id"] for leg in row["facts"]["legs"]]))
        rt.event("workflow", "pool_stop", status=status, reason=reason, count=len(pool))
        return dict(status=status, plans=pool, explanation=reason, unresolved=[] if pool else [reason],
                    workflow_state=jsonable(history))

    def advance(stage, parents, round_no, feedback=None, occupied=0):
        task = flow.project("clarification", registry.snapshot_policy)
        task.update(public_profile=registry.public_profile, optimistic_meal_reserves_excluding_travel=bounds,
                    parents={k: compact_state(nodes[k], req.timezone) for k in parents},
                    instruction=f"Rank up to {limits.proposals} branches. Retain up to {limits.width}. "
                    "Use parent_id from parents. Favor distinct combinations. Respect dates and budget. "
                    "Compare time in city and ticket price, room terms, walking, themes, pace and food. "
                    "Cafes walk-in, estimated food prices, fixed lodging quotes. Unknown hours stay unknown.",
                    round_number=round_no, disclosed=registry.revealed,
                    previous_stage_choices=[x["proposal"] for x in log if x["stage"] == stage],
                    parent_reasons={x["key"]: x["proposal"]["tradeoff"] for x in log if x["key"] in parents})
        if flat.enabled(rt):
            task["instruction"] += " " + flat.PACE + " " + flat.COMFORT
            if registry.snapshot_policy == PILOT:
                task["instruction"] += " " + flat.SNAPSHOT_GUIDE
            for key, parent in task["parents"].items():
                if parent:
                    parent["comfort"] = flat.comfort_view(nodes[key])
            task["instruction"] += (" Prioritize fit to stated interests and comfortable walking. "
                                    "Keep fewer branches when extras offer no distinct benefit.")
        if flat.flash(rt):
            task["instruction"] += (
                " Explore different real ticket windows and lodging locations across branches. "
                "Cover different visit sets and pace. Preserve room for meals and return. "
                "At food stage aim for 5-10 distinct complete alternatives from different parents, "
                "including meals after checkout on departure day where practical.")
        if recovery:
            task.update(arrive_home_by=recovery.return_by, remaining_slots=(
                limits.proposals if stage == "food" else limits.width-occupied))
            if feedback:
                failed_ids = {row["id"] for row in feedback["rejected"]}
                task["previous_stage_choices"] = [
                    dict(id=row["key"], parent=row["proposal"]["parent_id"], decision=row["proposal"]["decision"])
                    for row in log if row["stage"] == stage and row["key"] in failed_ids]
                if stage == "transport" and feedback["failed_stage"] != stage:
                    task["already_evaluated_pairs"] = [row["proposal"]["decision"] for row in log
                                                       if row["stage"] == stage]
                    task["instruction"] += " Choose new pairs only. Reconsider the affected ticket."
        try:
            contract = schema(stage, limits, content=bool(recovery), flat_events=flat.enabled(rt))
            if recovery:
                contract["properties"]["branches"]["items"]["properties"]["parent_id"] = enum(*parents)
            choices, notes = decide(client, registry, stage, task, evidence, feedback, batch=contract)
        except (InvalidDecision, json.JSONDecodeError) as exc:
            if not recovery:
                raise
            choices, notes = [], [str(exc)]
            rt.event("workflow", "invalid_batch", stage=stage, diagnostic=str(exc))
        kept = []
        record = dict(stage=stage, round=round_no, parents=parents, retained=kept, notes=notes, proposed=len(choices))
        history["stages"].append(record)
        for choice in choices:
            parent = choice["parent_id"]
            key = f"v{flow.request_version}.{round_no}.{stage}.{choice['id']}"
            row = dict(stage=stage, key=key, proposal=choice, outcome="resource_limit")
            log.append(row)
            if parent not in parents or any(old["key"] == key for old in log[:-1]):
                row["outcome"] = "invalid_lineage"
                continue
            if len(kept)+occupied >= limits.width and stage != "food":
                row["outcome"] = "heuristic_width"
                continue
            if (flat.flash(rt) and stage == "food" and len(kept) >= 2 and recovery
                    and rt.counts.get("recovery_rounds", 0) < recovery.rounds
                    and rt.counts.get("internal_candidates", 0) >= limits.internal_candidates - 3):
                row.update(outcome="reserved_for_revision")
                break
            rt.planning_attempt("internal_candidates")
            prior = nodes[parent]
            try:
                value = choice["decision"]
                if recovery:
                    if flat.enabled(rt):
                        value = flat.decode_stage(value, prior.intent.stay if prior else None)
                    value = bind(value, key, prior.intent if prior else None)
                    row["converted"] = value
                intent = apply_choice(prior.intent if prior else None, stage, value,
                                      evidence.offers[CATALOG[stage]])
                if recovery and stage == "transport":
                    check_return(req, evaluator.index[intent.transport.return_id], recovery.return_by)
            except (ValueError, TypeError) as exc:
                row.update(outcome="invalid_choice", diagnostic=str(exc))
                continue
            fingerprint = semantic_hash(stage, intent) if recovery else digest([stage, intent])
            if fingerprint in cache:
                row.update(outcome="identical_intent", reused=cache[fingerprint])
                if recovery and cache[fingerprint] not in nodes:
                    previous = next(x for x in log if x["key"] == cache[fingerprint])
                    row.update(outcome="repeated_rejection", diagnostic=previous.get("diagnostic"))
                rt.counts["state_reuses"] = rt.counts.get("state_reuses", 0)+1
                if not feedback and round_no and cache[fingerprint] in nodes and stage != "food" and cache[fingerprint] not in kept:
                    kept.append(cache[fingerprint])
                continue
            state = scheduler.schedule(intent, complete=stage == "food")
            row.update(version=state.version, state=state)
            rt.event("workflow", "branch_state", key=key, parent=parent, state=state)
            if state.status == "resource_limit":
                raise LimitExceeded(str(state.diagnostic.observed))
            cache[fingerprint] = key
            if state.diagnostic:
                row.update(outcome=state.status, diagnostic=state.diagnostic)
                continue
            if stage == "activities":
                missing = [i for i in state.pending if i.code not in {"daily_meal_missing", "required_meal_missing"}]
                reason = missing or reserve_issue(state, bounds, req.timezone)
                if reason:
                    row.update(outcome="conflict", diagnostic=reason)
                    continue
            nodes[key] = state
            kept.append(key)
            row.update(outcome="accepted")
            if stage == "food":
                plan = state.candidate.payload
                pool.append(plan)
                lineage = []
                ancestor = key
                while ancestor != "root":
                    proposal = next(entry["proposal"] for entry in log if entry["key"] == ancestor)
                    lineage.append(dict(key=ancestor, tradeoff=proposal["tradeoff"], change=proposal["change"]))
                    ancestor = proposal["parent_id"]
                origins.append(lineage[::-1])
                check = evaluator.review(plan, registry.public_profile)
                rt.counts["candidate_checks"] = rt.counts.get("candidate_checks", 0)+1
                rt.event("workflow", "pool_validation", index=len(pool)-1, check=check)
                row["validation"] = check["status"]
                if recovery and not check["snapshot"]:
                    kept.remove(key)
                    del nodes[key]
                    row.update(outcome="validation_failed", diagnostic=dict(code=check["status"],
                               violations=check.get("snapshot_check", {}).get("violations", [])[:3]))
        return kept

    def restore(index, parents, accepted, start_log):
        """Bounded local resubmission, then a targeted re-entry for ticket conflicts."""
        stage = STAGES[index]
        target = min(recovery.minimum, limits.width, registry.alternative_limit)
        rounds = history["repairs"]
        previous_conflicts = []
        while len(accepted) < target and rt.counts.get("recovery_rounds", 0) < recovery.rounds:
            failures = [x for x in log[start_log:] if x["stage"] == stage and x["outcome"] not in
                        {"accepted", "heuristic_width", "identical_intent"}]
            if not failures and accepted and not previous_conflicts:
                break
            diagnostics = []
            inherited = False
            for row in failures:
                issue = jsonable(row.get("diagnostic"))
                if isinstance(issue, dict):
                    if flat.enabled(rt) and row.get("state"):
                        issue = flat.local_conflict(issue, row["state"].intent.stops, req)
                    observed = issue.get("observed")
                    if isinstance(observed, dict) and observed.get("affected_transport_fields"):
                        inherited = True
                        observed = {k: observed[k] for k in ("date", "offer_id", "opening_hours", "minimum_minutes",
                                    "return_cutoff", "transport_decision", "affected_transport_fields")}
                        issue = dict(code=issue["code"], observed=observed)
                    issue = {k: v for k, v in issue.items() if k != "route_ids"}
                diagnostics.append(dict(id=row["key"], parent=row["proposal"]["parent_id"],
                                        outcome=row["outcome"], issue=issue))
            if not diagnostics and previous_conflicts:
                diagnostics, inherited = previous_conflicts, True
            if stage not in repaired:
                first = index
            elif inherited and rt.counts.get("transport_returns", 0) < recovery.transport_returns and index:
                first = 0
                rt.counts["transport_returns"] = rt.counts.get("transport_returns", 0)+1
            else:
                break
            repaired.add(STAGES[first])
            previous_conflicts = diagnostics if inherited else []
            feedback = dict(failed_stage=stage, restart=STAGES[first], rejected=diagnostics,
                            latest_notes=history["stages"][-1]["notes"],
                            preserve=accepted.copy(), action="Propose only new replacements. Keep accepted siblings.")
            rounds.append(feedback)
            rt.event("workflow", "pool_recovery", **feedback)
            rt.counts["recovery_rounds"] = rt.counts.get("recovery_rounds", 0)+1
            start_log = len(log)
            # Only new parents propagate down the repaired path. Old siblings
            # and their TravelStates stay addressable and are never rescheduled.
            active = ["root"] if first < index else parents
            if first == index:
                affected = {x["parent"] for x in diagnostics}
                active = [k for k in parents if k in affected] or parents
            for j in range(first, index+1):
                current = STAGES[j]
                fresh = advance(current, active, f"{history['rounds']}r{len(rounds)}",
                                feedback, len(accepted) if j == index else 0)
                if not fresh:
                    break
                if j == index:
                    accepted.extend(k for k in fresh if k not in accepted)
                else:
                    active = fresh
        return accepted

    def select():
        rt.counts["pool_selections"] = rt.counts.get("pool_selections", 0)+1
        result = evaluator.select(pool, registry.public_profile, registry.alternative_limit)
        rt.event("workflow", "public_front", **summary(result))
        return result

    def refine():
        # A single optional repair of an already checked branch. Never restart
        # the pool or buy an extra recovery round after clarification.
        if (not recovery or not flat.enabled(rt)
                or (registry.snapshot_policy != PILOT and (not registry.revealed
                    or not any(t.get("reply", {}).get("status") == "answered" for t in questions_log)))
                or rt.counts.get("recovery_rounds", 0) >= recovery.rounds
                or any(rt.counts.get(k, 0) >= getattr(limits, k)
                       for k in ("internal_candidates", "schedule_attempts", "compiler_attempts"))):
            return False
        parents = {origins[i][-1]["key"]: i for i in selection["selected"]}
        if not parents:
            return False
        comfort = {k: flat.comfort_view(nodes[k]) for k in parents}
        expand = flat.flash(rt) and len(parents) < min(5, registry.alternative_limit)
        if not expand and not registry.revealed and not any(
                (view["longest_wait_outside_room"] or {}).get("minutes", 0) > 60
                or any(day["consider"] for day in view.get("meals", {}).values())
                for view in comfort.values()):
            return False
        days = [(req.start_date+timedelta(days=i)).isoformat() for i in range(req.nights+1)]
        context = dict(request=flow.project("clarification", registry.snapshot_policy)["request"],
                       profile=registry.public_profile, answers=registry.revealed, days=days,
                       offers=fact_table(evidence.offers, days),
                       parents={k: dict(intent=compact_state(nodes[k], req.timezone),
                                        comfort=comfort[k],
                                        stops=flat.wire(nodes[k].intent.stops),
                                        walking_minutes=selection["checks"][i]["walking"],
                                        visit_minutes=selection["checks"][i]["facts"]["visit_minutes"],
                                        cost_minor=selection["checks"][i]["cost"]) for k, i in parents.items()})
        rt.counts["recovery_rounds"] = rt.counts.get("recovery_rounds", 0)+1
        record = dict(stage="clarification_revision", parents=list(parents), outcome="pending")
        history["refinement"] = record
        history.setdefault("refinements", []).append(record)
        rt.event("workflow", "stage", stage="clarification_revision")
        maximum = min([limits.proposals] + [getattr(limits, k)-rt.counts.get(k, 0)
                      for k in ("internal_candidates", "schedule_attempts", "compiler_attempts")]) if expand else 1
        contract = refinement_schema(list(parents), maximum)
        messages = [dict(role="system", content=(
            (f"Explore up to {maximum} distinct siblings from checked parents. Vary actual ticket windows, "
             "lodging, interests or pace. Keep working parts null. No duplicates. " if expand else
             "Choose one substantive improvement of a listed trip or revisions=[] to keep all. ") +
            "Prioritize fixing a disclosed mismatch in actual walking or daily visit minutes. "
            "Compare disclosed comfort budget, walking, lodging and preferences. Use only shown IDs. "
            "null inherits a whole part. A program replaces all stops including meals. " + flat.GUIDE + " " + flat.COMFORT)),
            dict(role="user", content=json.dumps(jsonable(context), ensure_ascii=False, separators=(",", ":")))]
        try:
            reply = client.generate(messages, [], rt, "workflow", contract)
            answer = strict_json(reply.text)
            require_shape("revision", answer, contract)
            if not answer["revisions"]:
                record.update(outcome="declined")
                return False
            def evaluate_branch(proposal, number, record):
                parent = proposal["parent_id"]
                record.update(proposal=proposal)
                rt.planning_attempt("internal_candidates")
                key = parent + ".revision"
                if flat.flash(rt):
                    key += f"{len(history['refinements'])}-{number}"
                intent = revise_intent(nodes[parent].intent, proposal, evidence.offers, key)
                check_return(req, evaluator.index[intent.transport.return_id], recovery.return_by)
                if semantic_hash("food", intent) in cache:
                    record.update(outcome="identical_intent")
                    return False
                cache[semantic_hash("food", intent)] = key
                state = scheduler.schedule(intent, complete=True)
                rt.event("workflow", "branch_state", key=key, parent=parent, state=state)
                if state.status == "resource_limit":
                    raise LimitExceeded(str(state.diagnostic.observed))
                if not state.candidate:
                    record.update(outcome=state.status, diagnostic=state.diagnostic)
                    return False
                nodes[key] = state
                plan = state.candidate.payload
                check = evaluator.review(plan, registry.public_profile)
                pool.append(plan)
                origins.append([*origins[parents[parent]], dict(key=key, change=proposal["change"],
                                                               tradeoff=proposal["tradeoff"])])
                rt.counts["candidate_checks"] += 1
                rt.event("workflow", "pool_validation", index=len(pool)-1, check=check)
                record.update(outcome=check["status"])
                return True

            previous_size = len(pool)
            outcomes = []
            record["branches"] = outcomes
            for number, proposal in enumerate(answer["revisions"], 1):
                branch = dict(outcome="pending")
                outcomes.append(branch)
                try:
                    evaluate_branch(proposal, number, branch)
                except (ValueError, TypeError, RecursionError) as exc:
                    branch.update(outcome="invalid_revision", diagnostic=str(exc))
            record.update(outcomes[0] if len(outcomes) == 1 else dict(outcome="batch"))
            return len(pool) > previous_size
        except (ValueError, TypeError, RecursionError) as exc:
            record.update(outcome="invalid_revision", diagnostic=str(exc))
            return False
        finally:
            rt.event("workflow", "clarification_revision", **record)

    def clarify(selection, allow_restart):
        restart = None
        while rt.counts["questions"] < rt.limits.questions:
            best, trace = contrast(evaluator, selection, registry.public_profile, asked)
            if flat.flash(rt) and allow_restart and not history.get("refinement"):
                risks = sensitive_choices(evaluator, selection["checks"], registry.public_profile, asked)
                if risks:
                    best = max(risks, key=lambda key: risks[key][0])
                    trace.update(chosen=best, sensitivity=risks)
            trace["before"] = summary(selection)
            questions_log.append(trace)
            rt.event("workflow", "contrast", **trace)
            if best is None:
                break
            asked.add(best)
            rt.attempt_tool()
            reply = registry.execute("ask_user", {"topic": best.value}, actor="workflow")
            selection = select()
            trace.update(reply=reply, after=summary(selection))
            rt.event("workflow", "clarification_effect", **trace)
            rt.check()
            if allow_restart and history["rounds"] < limits.extra_rounds:
                restart = revision(best, reply.get("answer"), selection)
                if restart:
                    break
        return selection, restart

    try:
        issue = check_public_request(flow, registry)
        if issue:
            return finish("insufficient_data", issue.code)
        start = 0
        while True:
            for i in range(start, len(STAGES)):
                parents = layers[STAGES[i-1]] if i else ["root"]
                start_log = len(log)
                accepted = advance(STAGES[i], parents, history["rounds"])
                if recovery:
                    accepted = restore(i, parents, accepted.copy(), start_log)
                layers[STAGES[i]] = accepted
                if not layers[STAGES[i]]:
                    break
            selection = select()
            rt.check()
            if not selection["selected"]:
                return finish("insufficient_data", "No independently confirmed snapshot candidate")
            if (flat.flash(rt) and len(selection["selected"]) < 2
                    and not sensitive_choices(evaluator, selection["checks"], registry.public_profile, asked)
                    and refine()):
                selection = select()
            selection, restart = clarify(selection, allow_restart=True)
            if not restart:
                if (not flat.flash(rt) or "refinement" not in history or registry.revealed) and refine():
                    selection = select()
                return finish("completed", "Observed public frontier among materialized plans")
            history["rounds"] += 1
            start = STAGES.index(restart)
    except LimitExceeded as exc:
        # A local generation quota does not prohibit comparing existing evidence.
        if (flat.flash(rt) and pool and str(exc) in
                {"internal_candidates", "schedule_attempts", "compiler_attempts"}):
            try:
                selection, _ = clarify(select(), allow_restart=False)
            except LimitExceeded as global_stop:
                return finish("resource_limit", str(global_stop))
        return finish("resource_limit", str(exc))
    except (InvalidDecision, json.JSONDecodeError) as exc:
        return finish("invalid_decision", str(exc))
