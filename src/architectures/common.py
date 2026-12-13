"""Shared transport of agent messages; contains no planning strategy."""
from pathlib import Path
import json
import sys

from ..contracts import jsonable, parse_submission, result_schema, strict_json
from ..routing.tools import SCHEMAS as ROUTING_SCHEMAS, compact
from ..schemas import parse_plan
from ..runtime import LimitExceeded
from ..search_cards import price_display

PROMPTS = Path(__file__).resolve().parents[2] / "prompts"
SUMMARY_SCHEMA = {"type": "object", "properties": {"summary": {"type": "string"}},
                  "required": ["summary"], "additionalProperties": False}
PROPOSAL_SCHEMA = {"type": "object", "additionalProperties": False,
                   "properties": {"summary": {"type": "string"}, "plans_json": {"type": "string"},
                                  **{key: {"type": "array", "items": {"type": "string"}}
                                     for key in ("object_ids", "route_ids", "uncertainties")}},
                   "required": ["summary", "object_ids", "route_ids", "plans_json", "uncertainties"]}
DOMAIN_TOOLS = {
    "transport": {"search_transport", "get_item"},
    "stay": {"search_stays", "get_item", "get_reviews"},
    "places": {"search_places", "search_food", "get_item", "get_reviews"},
    "logistics": {*ROUTING_SCHEMAS, "get_item", "calculate_cost", "validate_plan"},
    "verification": {"get_route_details", "calculate_transport_fare", "get_item", "calculate_cost", "validate_plan"},
}


def _proposal(value, registry, reports):
    if not isinstance(value, dict) or set(value) != set(PROPOSAL_SCHEMA["required"]) or not isinstance(value["summary"], str):
        raise ValueError("Invalid structured proposal")
    for key in ("object_ids", "route_ids", "uncertainties"):
        items = value[key]
        if not isinstance(items, list) or not all(isinstance(item, str) and item for item in items):
            raise ValueError(f"Expected a list of strings in {key}")
        if len(items) > (40 if key == "route_ids" else 20) or len(set(items)) != len(items):
            raise ValueError(f"Too many or duplicate entries in {key}")
    plans = json.loads(value["plans_json"])
    if not isinstance(plans, list) or len(plans) > registry.alternative_limit:
        raise ValueError("Invalid proposed plan array")
    route_ids = dict.fromkeys(value["route_ids"])
    for raw in plans:
        for event in parse_plan(raw).items:
            if event.type == "transfer":
                route_ids[event.reference_id] = None
    rows = {item["id"]: item for rows in registry.rows.values() for item in rows}
    return {"summary": value["summary"], "objects": [rows[id] for id in value["object_ids"]],
            "routes": [compact(registry.route_evidence.resolve(id)) for id in route_ids],
            "plans": plans, "uncertainties": value["uncertainties"], "validation": reports}


def instruction(role):
    root = PROMPTS if PROMPTS.exists() else Path(sys.prefix) / "prompts"
    base = (root / "common.txt").read_text(encoding="utf-8")
    return base + "\n" + (root / f"{role}.txt").read_text(encoding="utf-8")


def _call_tool(call, registry, role, names, dispatch, delegated, reply_event, question_answers=None):
    runtime = registry.runtime
    name = call.get("name")
    if name == "ask_user" and registry.public_profile is not None:
        runtime.question_attempt()
    parent = runtime.event(role, "tool_attempt", name=name, call_id=call["call_id"], parent_id=reply_event)
    args = None
    admitted = False
    try:
        runtime.attempt_tool()
        admitted = True
        if name not in names:
            result = {"error": "tool_unavailable", "message": "Tool unavailable in this stage."}
        else:
            try:
                args = strict_json(call.get("arguments"))
            except json.JSONDecodeError as exc:
                result = dict(error="invalid_json", message=exc.msg, position=exc.pos,
                              line=exc.lineno, column=exc.colno, applied=False,
                              retry="Send one smaller JSON object. No quoted subobjects or trailing text.")
            except ValueError as exc:
                result = dict(error="invalid_json", message=str(exc), applied=False)
            except (TypeError, RecursionError):
                result = {"error": "invalid_argument_type", "message": "Tool arguments must encode a JSON object."}
            else:
                if not isinstance(args, dict):
                    result = {"error": "invalid_argument_type", "message": "Tool arguments must be a JSON object."}
                    args = None
                elif dispatch and name in delegated:
                    try:
                        return args, dispatch(name, args, parent_id=parent)
                    except (ValueError, TypeError) as exc:
                        result = {"error": "invalid_arguments", "message": str(exc),
                                  **getattr(exc, "diagnostic", {})}
                else:
                    if name == "ask_user" and question_answers is not None and registry.public_profile is None:
                        topic = args.get("topic")
                        cached = question_answers.get(topic) if isinstance(topic, str) else None
                        if cached is not None:
                            runtime.consume("tools")
                            runtime.event(role, "question_repeat", parent_id=parent, topic=topic)
                            return args, {**cached, "already_answered": True}
                    result = registry.execute(name, args, role, parent_id=parent, model_page=True)
                    if name == "ask_user" and question_answers is not None and result.get("status") in {"answered", "unknown"}:
                        question_answers[args["topic"]] = result
                    if result.get("error") not in {"ValueError", "TypeError", "unsupported_snapshot_filters", "invalid_request"}:
                        return args, result
    except LimitExceeded as exc:
        runtime.event(role, "tool_attempt_limit", parent_id=parent, name=name, reason=str(exc), admitted=admitted)
        raise
    if name == "submit_intent" and result.get("error") == "invalid_json":
        result["retry"] = ('Send one part as an object, the other two as JSON null. '
                           'Use parent "root" for a new trip, scope "none" to save only.')
    runtime.counts["invalid_tool_attempts"] += 1
    runtime.event(role, "tool_rejected", parent_id=parent, name=name, result=result)
    return args, result


def session(client, registry, role, task, *, schema=None, allowed=None, history=None,
            extra_tools=None, dispatch=None, stop_at_question_limit=False,
            discovery_turns=None, discovery_tools=6, question_answers=None):
    final = schema is None and discovery_turns is None
    schema = result_schema(registry.alternative_limit) if final else schema
    reports = []
    messages = history if history is not None else []
    shown_searches = {}
    for message in messages:
        if message.get("type") == "function_call_output":
            page = json.loads(message["output"])
            if "query_id" in page and "items" in page:
                shown_searches[page["query_id"]] = message["call_id"]
    if not messages:
        messages.append({"role": "system", "content": instruction(role)})
    definitions = [d for d in registry.definitions if allowed is None or d["name"] in allowed]
    definitions += extra_tools or []
    names = {d["name"] for d in definitions}
    delegated = {d["name"] for d in extra_tools or ()}
    if "validate_plan" in names:
        task = {**task, "validation_guidance": "Use validate_plan to check any complete candidate."}
    messages.append({"role": "user", "content": json.dumps(jsonable(task), ensure_ascii=False)})
    turns, tool_attempts = 0, 0
    while True:
        before = len(registry.runtime.events)
        current = definitions
        if discovery_turns and registry.workflow_contract == "sequential_pool_v2":
            from ..event_contract import enabled, unread_details
            if enabled(registry.runtime):
                refs = [row["id"] for e in registry.runtime.events if e["kind"] == "tool_result"
                        and e["actor"] == role and e["name"].startswith("search_") and e["name"] in names
                        for row in e["result"].get("items", [])]
                current = unread_details(definitions, refs, registry.read_ids(role))
        reply = client.generate(messages, current, registry.runtime, role, schema)
        turns += 1
        reply_event = next((event["seq"] for event in reversed(registry.runtime.events[before:])
                            if event["kind"] == "llm_response"), None)
        messages.extend(reply.output)
        calls = [o for o in reply.output if o.get("type") == "function_call"]
        if discovery_turns is not None and not calls:
            return {"status": "discovery_finished"}
        if not calls:
            try:
                value = json.loads(reply.text)
                if final:
                    return parse_submission(value, limit=registry.alternative_limit)
                if schema is PROPOSAL_SCHEMA:
                    return _proposal(value, registry, reports)
                if not isinstance(value, dict) or set(value) != {"summary"} or not isinstance(value["summary"], str):
                    raise ValueError("Expected summary object")
                return value
            except (ValueError, TypeError, KeyError) as exc:
                registry.runtime.event(role, "invalid_output", message=str(exc))
                messages.append({"role": "user", "content": "Invalid structured result. Correct the JSON format: " + str(exc)})
                continue
        for call in calls:
            name = call["name"]
            if discovery_turns is not None and tool_attempts >= discovery_tools:
                # The discovery history is local and is discarded after submission.
                registry.runtime.event(role, "discovery_limit", bound="tools", limit=discovery_tools)
                return {"status": "discovery_bounded"}
            if discovery_turns is not None and name == "ask_user" and registry.runtime.counts["questions"] >= registry.runtime.limits.questions:
                return {"status": "question_limit"}
            args, result = _call_tool(call, registry, role, names, dispatch, delegated, reply_event, question_answers)
            tool_attempts += 1
            shown = result
            if name.startswith("search_") and "items" in result:
                page = result["query_id"]
                if page in shown_searches:
                    shown = {key: value for key, value in result.items() if key not in {"items", "index"}}
                    shown.update(status="page_already_shown", previous_call_id=shown_searches[page],
                                 message="Use the earlier page, get_item by ID, or next_offset.")
                else:
                    shown_searches[page] = call["call_id"]
                    shown = registry.search_view(name, result)
            elif name == "get_item" and "price" in result:
                shown = dict(result, price_display=price_display(result["price"], registry.request.adults))
            messages.append({"type": "function_call_output", "call_id": call["call_id"],
                             "output": json.dumps(shown, ensure_ascii=False, separators=(",", ":"))})
            if schema is PROPOSAL_SCHEMA and name in {"validate_plan", "calculate_cost", "calculate_transport_fare"}:
                reports.append({"tool": name, "arguments": args, "result": result})
        if stop_at_question_limit and registry.runtime.counts["questions"] >= registry.runtime.limits.questions:
            return {"summary": "Clarification limit reached; continue with revealed preferences and treat unknown answers as final."}
        if discovery_turns is not None and (turns >= discovery_turns or tool_attempts >= discovery_tools):
            bound = "turns" if turns >= discovery_turns else "tools"
            registry.runtime.event(role, "discovery_limit", bound=bound,
                                   limit=discovery_turns if bound == "turns" else discovery_tools)
            return {"status": "discovery_bounded"}


def public_task(registry):
    task = {"request": jsonable(registry.request), "revealed_preferences": dict(registry.revealed),
            "evaluation_mode": "benchmark_assumptions" if registry.context else "strict",
            "condition_change": getattr(registry, "latest_change", None),
            "environment_notice": "Synthetic assumptions are experimental conditions, not historical evidence." if registry.context else "Real source evidence required.",
            "previous_result": getattr(registry, "previous_result", None), "plan_contract": {
        "schema_version": "0.2.0", "snapshot_id": registry.request.snapshot_id, "is_template": False,
        "timezone": registry.request.timezone, "id": "unique plan id", "scenario_id": registry.request.id,
        "selected_stay": {"reference_id": "catalog stay ID", "rooms": 1, "nights": registry.request.nights},
        "items": [{"id": "unique event id", "day": 1, "type": "transport|transfer|visit|meal|check_in|check_out|rest|buffer|included_breakfast|luggage_drop|luggage_pickup",
                   "reference_id": "catalog ID", "label": "description", "start_at": "ISO8601 with offset", "end_at": "ISO8601 with offset",
                   "booking_id": "optional ONLY for visit/meal; saved catalog confirmation ID, never invent",
                   "quantity": "required ONLY for transport/transfer/visit/meal", "meal_type": "required ONLY for meal"}],
        "total_cost_kopecks": None, "validation_status": "not_checked", "unresolved_items": []}}
    if registry.route_evidence:
        request = task["request"]
        request["budget_minor"] = request.pop("budget_kopecks")
        plan = task["plan_contract"]
        plan["total_cost_minor"] = plan.pop("total_cost_kopecks")
        task.update(alternative_limit=registry.alternative_limit, planning_mode="dynamic_city",
                    city_transfer={"type": "transfer", "reference_id": "saved route_id from get_route or compare_routes",
                                   "origin_id": "physical origin ID", "destination_id": "physical destination ID",
                                   "mode": "requested_mode", "start_at": "exact saved departure_datetime",
                                   "end_at": "at or after saved arrival_datetime", "quantity": registry.request.adults},
                    evidence_rules=["Hotel route endpoints use original_fields.location_id, hotel events use the offer ID.",
                                    "The matrix shortlists candidates only; never use its cells as transfers.",
                                    "Paid values and availability can be unknown. Submit complete candidates with explicit uncertainties; only host validation classifies them.",
                                    "Kauppatori market and ferry approach are distinct. A 442 error requires a different verified itinerary."])
    if registry.snapshot_policy:
        task["snapshot_feasibility"] = {
            "policy": registry.snapshot_policy,
            "instruction": "Read snapshot_feasibility separately from the strict exit_code. "
                           "Schedules, capacities, budget and route continuity apply. Use fixed hotel quotes, including Genius prices. Cafes are walk-in. "
                           "Use the saved estimate for food. Prefer walking. Leave total_cost_minor null and use an empty unresolved_items array for standard modelling assumptions. "
                           "Give each event a distinct short id such as e1, e2. Copy the exact catalog ID or saved route ID into reference_id; never invent a reference ID. "
                           "For city transfer mode copy requested_mode (walk, public_transport or car). Report genuine omissions via diagnostics; the host computes both reports."
        }
    if registry.public_profile is not None:
        task["public_profile"] = jsonable(registry.public_profile)
    return task
