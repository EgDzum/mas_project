"""Compare handoff sizes for identical authored choices without model calls."""

import json
from types import SimpleNamespace

from _bootstrap import ROOT
from src.architectures.common import PROPOSAL_SCHEMA, _proposal, public_task
from src.architectures.decision_checks import DecisionChecks
from src.architectures.decisions import StageResult, WorkflowState, submission_schema
from src.architectures.typed_workflow import DRAFT_RULES, GOALS, selection_facts
from src.contracts import jsonable
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case
from src.runtime import Runtime
from src.tools import ToolRegistry
from tests.test_workflow_decisions import ACTIVITIES, PAIR, STAY


def size(value):
    return len(json.dumps(jsonable(value), ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def main():
    dataset, request = load_pilot_case(load_config(ROOT / "configs/helsinki.ollama.toml"), "helsinki_smoke_01")
    registry = ToolRegistry(dataset.catalogs, request, Runtime("task9-measure"),
                            route_evidence=SimpleNamespace(locations=dataset.locations),
                            snapshot_policy="helsinki_snapshot_v1", alternative_limit=1)
    state = WorkflowState(request, 1)
    checks = DecisionChecks(state, registry)
    legacy = public_task(registry)
    repeated = 0
    for new_name, old_name, content, identifiers in (
        ("transport", "transport", PAIR, list(PAIR.values())),
        ("stay", "stay", STAY, [STAY["offer_id"]]),
        ("activities", "places", ACTIVITIES, [a["offer_id"] for a in ACTIVITIES["activities"]]),
    ):
        decision, issues = checks.validate(new_name, content)
        assert not issues, issues
        structured = StageResult(new_name, "completed", 1, decision)
        state.stages[new_name] = structured
        # The old structured proposal lacked day, meal type and room choices.
        # Put the same choices in its summary to keep the comparison equivalent.
        wire = {"summary": json.dumps(content, ensure_ascii=False), "object_ids": identifiers,
                "route_ids": [], "plans_json": "[]", "uncertainties": []}
        old = _proposal(wire, registry, [])
        legacy[old_name] = old
        new_wire = {"status": "completed", "decision": content, "unresolved": []}
        repeated += sum(len(row.keys() - {"id"}) for row in old["objects"])
        print(new_name, "wire", size(wire), size(new_wire), "handoff", size(old), size(structured),
              "schema", size(PROPOSAL_SCHEMA), size(submission_schema(new_name)))

    resolved = selection_facts(state, registry, "itinerary")
    updated = {**state.project("itinerary", registry.snapshot_policy), "stage": "itinerary",
               "goal": GOALS["itinerary"], "draft_rules": DRAFT_RULES, "resolved_facts": resolved}
    print("before logistics", size({"stage": "logistics", **legacy}), size(updated),
          "schema", size(PROPOSAL_SCHEMA), size(submission_schema("itinerary")))
    print("catalog field occurrences", repeated,
          len(resolved) - 1 + sum(len(item) - 1 for item in resolved["activities"]))


if __name__ == "__main__":
    main()

