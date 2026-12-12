"""Measure TASK_10 using the local engineering control and its saved routes."""

from dataclasses import replace
import json

from _bootstrap import ROOT
from src.architectures.candidate_workflow import _repair, _validation_issues
from src.architectures.plan_compiler import PlanCompiler, decision_binding
from src.checks import validate_trip
from src.checks.snapshot_feasibility import assess_snapshot
from src.contracts import jsonable, read_json
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case
from src.llm import Reply, ScriptedClient
from src.routing.evidence import RouteEvidence
from src.routing.locations import LocationCatalog
from src.routing.store import RouteStore
from src.runtime import Runtime
from src.tools import ToolRegistry
from tests.test_plan_compiler import state_from_control


def size(value):
    return len(json.dumps(jsonable(value), ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def main():
    config = load_config(ROOT / "configs/helsinki.ollama.toml")
    dataset, request = load_pilot_case(config, "helsinki_smoke_01")
    witness = read_json(ROOT / "runs/helsinki-ollama/control.json")
    original_plan = witness["plan"]
    locations = dataset.locations.with_additional(LocationCatalog.load(ROOT / config["routing_access"]))
    store = RouteStore(ROOT / "runs/helsinki-task5-evidence/control/helsinki_a.sqlite", read_only=True)
    evidence = RouteEvidence(store, locations, dataset.manifest, dataset.fares)
    registry = ToolRegistry(dataset.catalogs, request, Runtime("task10-measure"), route_evidence=evidence,
                            snapshot_policy="helsinki_snapshot_v1")
    state = state_from_control(request, original_plan)
    state.itinerary_binding = decision_binding(state, dataset.catalogs)
    compiled = PlanCompiler(registry).compile(state, 1)
    assert not compiled.issues
    strict = validate_trip(dataset.catalogs, request, compiled.plan, route_evidence=evidence).to_dict()
    snapshot = assess_snapshot(dataset.catalogs, request, compiled.plan, strict)
    assert len(compiled.route_ids) == 6 and strict["exit_code"] == 3 and snapshot["status"] == "passed"
    assert snapshot["experimental_total_minor"] == 39360

    legacy_logistics = {"summary": "Engineering comparison", "object_ids": [], "route_ids": compiled.route_ids,
                        "plans_json": json.dumps([original_plan], ensure_ascii=False), "uncertainties": []}
    legacy_generation = {"status": "completed", "plans_json": legacy_logistics["plans_json"],
                         "explanation": "", "unresolved": []}
    typed = [{"status": "completed", "decision": entry.decision, "unresolved": []}
             for entry in state.stages.values()]
    # Same plan, with a lowered budget to compare repair messages for one conflict.
    cheaper = replace(request, budget_kopecks=39359)
    report = validate_trip(dataset.catalogs, cheaper, compiled.plan, route_evidence=evidence).to_dict()
    rejected = assess_snapshot(dataset.catalogs, cheaper, compiled.plan, report)
    issues = _validation_issues(compiled, report, rejected, state)
    client = ScriptedClient([Reply(text="{}")])
    _repair(client, registry, replace(state, request=cheaper), issues, compiled, 1)
    repair = json.loads(client.requests[0]["messages"][1]["content"])
    known_fact_fields = sum(2 if e["type"] in {"transport", "transfer"} else 0 for e in original_plan["items"])
    explicit_transfer_departures = sum(e["type"] == "transfer" for e in original_plan["items"])
    print(json.dumps({
        "legacy_full_plan_outputs_bytes": [size(legacy_logistics), size(legacy_generation)],
        "typed_four_decisions_bytes": [size(item) for item in typed],
        "manual_plan_bytes": [size(original_plan), size(compiled.payload)],
        "llm_validation_context_bytes": [size({"type": "function_call", "name": "validate_plan",
                                              "arguments": json.dumps({"plan_json": json.dumps(original_plan)})}), 0],
        "budget_diagnostic_bytes": [size(report), size(issues)],
        "typed_repair_user_message_bytes": size(repair),
        "transport_and_transfer_timestamp_fields_copied_when_saved_routes_are_supplied":
            [known_fact_fields, explicit_transfer_departures],
        "strict": strict["overall_status"], "snapshot": snapshot["status"],
        "quoted_minor": snapshot["experimental_total_minor"], "saved_route_ids": compiled.route_ids,
    }, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()

