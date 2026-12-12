"""Export an offline engineering witness and byte measurements on both typed contracts."""

import argparse
import json
from pathlib import Path
from unittest.mock import patch

from _bootstrap import ROOT
from src.batch import verify_run
from src.contracts import read_json, write_json
from src.helsinki_runs import persist_helsinki_run, replay_helsinki_run
from src.llm import ScriptedClient
from src.offline import deny_network
from tests.test_task14_joint import JointWorkflowTests, PROFILE, json_bytes


def overview(client, runtime):
    seen = set()
    repeated = 0
    for request in client.requests:
        message = next(message["content"] for message in request["messages"] if message["role"] == "user")
        for field, value in json.loads(message).items():
            if field not in {"request", "decisions", "resolved_facts", "available_points", "evidence", "facts"} or not value:
                continue
            packed = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
            signature = field, packed
            if signature in seen:
                repeated += len(packed.encode())
            seen.add(signature)
    phases = [event["stage"] for event in runtime.events if event["kind"] == "stage"]
    structured = [req for req in client.requests if req["schema"] is not None]
    return {"discovery_calls_including_clarification": len(client.requests) - len(structured),
            "required_structured_submissions": len(structured),
            "context_utf8_bytes": sum(json_bytes(req["messages"]) for req in client.requests),
            "schema_utf8_bytes": sum(json_bytes(req["schema"]) for req in structured),
            "repeated_exact_top_level_fact_bytes": repeated,
            "pre_itinerary_selection_commits": 3 if "joint_submission" not in phases else 0,
            "decision_commit_boundaries": 4 if "joint_submission" not in phases else 1,
            "compiler_route_requests": runtime.counts["compiler_route_requests"],
            "matrix_requests": runtime.counts.get("routing_get_route_matrix_calls", 0),
            "recorded_http_attempts": runtime.counts.get("valhalla_http_attempts", 0)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="New directory for test-only evidence and comparisons")
    args = parser.parse_args()
    deny_network()
    if args.output.exists():
        parser.error("Use a new directory so prior evidence is preserved")
    JointWorkflowTests.setUpClass()
    witness = JointWorkflowTests("test_m_n_full_witness_and_network_free_independent_replay")
    witness.setUp()
    try:
        measurements = {}
        for contract in ("typed_decisions", "joint_decision"):
            result, _, runtime, client = witness.run_case(contract, contract=contract)
            assert result.status == "snapshot_feasible"
            row = overview(client, runtime)
            # The success transcripts contain only the structured decision envelopes here.
            row["structured_answer_utf8_bytes"] = sum(len(reply.text.encode()) for reply in
                                                       witness.scripts(contract=contract)
                                                       if reply.text.startswith("{"))
            _, _, journal, broken = witness.run_case(contract + "-missing", contract=contract,
                                                      omit="2026-12-20T12:20", repair=witness.decisions())
            # The matched fault is a missing last dated route. Measure the first repair only.
            index = len(client.requests)
            row["first_repair_context_utf8_bytes"] = json_bytes(broken.requests[index]["messages"])
            assert any(row["issues"][0]["code"] == "route_not_found" for row in journal.events
                       if row["kind"] == "candidate_compilation" and row["issues"])
            measurements[contract] = row

        def recorded(dataset, manifest, path, **kwargs):
            return witness.open_routing(path)

        with patch("src.helsinki_runs.open_routing", side_effect=recorded):
            result = persist_helsinki_run(args.output / "full", witness.config, "workflow", witness.request.id,
                                          ScriptedClient(witness.scripts()), PROFILE)
        run = args.output / "full"
        assert verify_run(run)
        replay = replay_helsinki_run(run, witness.config, PROFILE)
        assert replay == read_json(run / "evaluation.json")
        assert result["status"] == "snapshot_feasible"
        write_json(args.output / "test_plan.json", result["snapshot_plans"][0])
        write_json(args.output / "comparison.json", {"units": "UTF-8 bytes for scripted transcripts",
                                                     "measurements": measurements, "independent_replay_equal": True})
        print(json.dumps(measurements, indent=2))
    finally:
        witness.doCleanups()


if __name__ == "__main__":
    main()
