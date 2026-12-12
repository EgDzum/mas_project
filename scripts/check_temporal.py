"""Local Valhalla only. Sealed, non-agent engineering control for TASK_16."""
import argparse
from pathlib import Path

from _bootstrap import ROOT
from src.batch import seal_run
from src.checks import validate_trip
from src.checks.snapshot_feasibility import assess_snapshot
from src.contracts import RunResult, digest, read_json, write_json
from src.experiments import load_config, version_hash
from src.helsinki_runs import _evaluate, load_pilot_case, replay_helsinki_run
from src.routing.evidence import open_routing
from src.runtime import Limits, Runtime
from src.selection import public_weights
from src.temporal import TemporalScheduler, preserves_intent
from src.tools import ToolRegistry
from tests.temporal_control import remote, stages
from tests.test_task14_joint import PROFILE


def main(root):
    cfg = load_config(ROOT / "configs/helsinki.openrouter-joint.toml")
    old = ROOT / "infrastructure/valhalla/.local/task14-witness/verified/full"
    if old.exists():
        original = replay_helsinki_run(old, cfg, PROFILE)
        assert original == read_json(old / "evaluation.json")
        assert len(read_json(old / "route_index.json")["final_route_ids"]) == 6
        print("Original TASK_14 replay equal")
    else:
        import unittest
        from tests.test_task14_joint import JointWorkflowTests
        test = JointWorkflowTests("test_m_n_full_witness_and_network_free_independent_replay")
        if not unittest.TextTestRunner().run(unittest.TestSuite([test])).wasSuccessful():
            raise SystemExit("Original witness failed")
    root.mkdir(parents=True, exist_ok=False)
    ds, req = load_pilot_case(cfg, "helsinki_smoke_01")
    access = ROOT / cfg["routing_access"]
    policy = cfg["snapshot_feasibility_policy"]
    profile = {"weights": public_weights(req, {}), "answers": {}}
    runtime = Runtime(root.name, root / "events.jsonl", Limits(**cfg["limits"]))
    service, evidence = open_routing(ds, ROOT / cfg["graph_manifest"], root / "routes.sqlite", access_path=access)
    reg = ToolRegistry(ds.catalogs, req, runtime, routing=service, route_evidence=evidence, snapshot_policy=policy)
    scheduler = TemporalScheduler(reg)
    history = []
    for i, intent in enumerate(stages(), 1):
        state = scheduler.schedule(intent, complete=i == 4)
        print(i, state.status, state.remaining_minor, state.diagnostic)
        history.append(state)
        write_json(root / "states.json", history)
        assert state.status == ("scheduled" if i == 4 else "partial_scheduled")
    candidate = state.candidate
    assert preserves_intent(intent, candidate.payload)
    strict = validate_trip(ds.catalogs, req, candidate.plan, route_evidence=evidence).to_dict()
    snapshot = assess_snapshot(ds.catalogs, req, candidate.plan, strict, policy)
    write_json(root / "validation.json", {"strict": strict, "snapshot": snapshot})
    print("Strict", strict["exit_code"], "snapshot", snapshot["status"], snapshot["experimental_total_minor"])
    assert snapshot["status"] == "passed" and not strict["violations"]
    assert state.remaining_minor == req.budget_minor - snapshot["experimental_total_minor"]
    result = RunResult(root.name, "temporal_control", req.id, digest(ds.catalogs), resources=runtime.summary(),
                       plans=[candidate.payload] if strict["exit_code"] == 0 else [], snapshot_plans=[candidate.payload],
                       conditional_plans=[{"plan": candidate.payload}] if strict["exit_code"] == 3 else []).to_dict()
    manifest = dict(run_kind="helsinki_pilot", run_id=root.name, scenario_id=req.id, model={"provider": "none"},
                    snapshot_id=req.snapshot_id, snapshot_hash=digest(ds.catalogs), snapshot_manifest_hash=digest(ds.manifest),
                    graph=ds.manifest["routing"], request_hash=digest(req), profile_hash=digest(profile),
                    diagnostic_profile="public_preferences", snapshot_feasibility_policy=policy,
                    routing_access_hash=digest(read_json(access)), alternative_limit=1, code_hash=version_hash(),
                    cache_policy="cold_per_run", architecture="temporal_control", mode="test")
    evaluation = _evaluate(ds, req, result, profile, evidence, 1, policy)
    for name, value in {"request": req, "manifest": manifest, "result": result, "evaluation": evaluation,
                        "summary": result["resources"], "candidates": {"states": history, "strict": strict},
                        "route_index": {"route_ids": evidence.store.ids(), "final_route_ids": sorted(state.route_ids)}}.items():
        write_json(root / (name + ".json"), value)
    seal_run(root)
    assert replay_helsinki_run(root, cfg) == evaluation
    print("Independent replay equal", result["resources"])

    # Separate database and resource accounting for negative controls and public transport.
    controls = root / "controls"
    meter = Runtime("controls", controls / "events.jsonl", Limits(**cfg["limits"]))
    service, proof = open_routing(ds, ROOT / cfg["graph_manifest"], controls / "routes.sqlite", access_path=access)
    registry = ToolRegistry(ds.catalogs, req, meter, routing=service, route_evidence=proof, snapshot_policy=policy)
    calc = TemporalScheduler(registry)
    cases = [calc.schedule(remote(fixed), complete=True) for fixed in (True, False)]
    for case in cases:
        print("B", case.status, case.diagnostic)
    write_json(controls / "remote.json", cases)
    assert cases[0].status == "conflict" and cases[0].diagnostic.code == "arrival_window"
    for origin, target, when, status in (
        ("hsl_kauppatori_ferry_approach", "hel_place_018", "12:45", "ok"),
        ("station_helsinki_central", "hel_stay_loc_003", "09:39", "walk_only"),
        ("hel_place_032", "hel_place_018", "12:45", "route_not_found"),
    ):
        answer = registry.execute("get_route", {"origin_id": origin, "destination_id": target,
            "departure_datetime": f"2026-12-19T{when}:00+02:00", "mode": "public_transport", "options": None})
        print(origin, answer.get("status"), answer.get("error_code"), answer.get("duration_seconds"))
        write_json(controls / (status + ".json"), answer)
        if status == "route_not_found":
            assert answer["error_code"] == 442
        else:
            assert answer["status"] == status
            assert bool(proof.resolve(answer["route_id"]).transit_segments) == (status == "ok")
    write_json(controls / "resources.json", meter.summary())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    main(parser.parse_args().directory)
