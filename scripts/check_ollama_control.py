"""Independently check the deterministic TASK_5 itinerary on the new development case."""

import argparse
import json
from pathlib import Path

from _bootstrap import ROOT
from src.checks import validate_trip
from src.checks.snapshot_feasibility import assess_snapshot
from src.contracts import read_json, write_json
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case
from src.routing.evidence import RouteEvidence
from src.routing.locations import LocationCatalog
from src.routing.store import RouteStore


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--control", type=Path, default=ROOT / "runs/helsinki-task5-evidence/control")
    args = parser.parse_args()
    config = load_config(ROOT / "configs/helsinki.ollama.toml")
    dataset, request = load_pilot_case(config, "helsinki_smoke_01")
    previous = read_json(args.control / "helsinki_a.json")
    plan = previous["plan"]
    plan.update(id="helsinki-smoke-01-control", scenario_id=request.id)
    for event in plan["items"]:
        # Use the known price basis rather than treating a snack or breakfast quote as lunch.
        if event["type"] == "meal":
            event["meal_type"] = {"hel_food_003": "snack", "hel_food_004": "breakfast"}[event["reference_id"]]
    locations = dataset.locations.with_additional(LocationCatalog.load(ROOT / config["routing_access"]))
    evidence = RouteEvidence(RouteStore(args.control / "helsinki_a.sqlite", read_only=True), locations, dataset.manifest, dataset.fares)
    strict = validate_trip(dataset.catalogs, request, plan, route_evidence=evidence).to_dict()
    experimental = assess_snapshot(dataset.catalogs, request, plan, strict, config["snapshot_feasibility_policy"])
    if args.output.exists():
        parser.error("control output must be new")
    write_json(args.output, {"request": request, "plan": plan, "strict": strict, "snapshot_feasibility": experimental,
                            "routes_db": str((args.control / "helsinki_a.sqlite").resolve()), "original_strict": previous["report"]})
    print(json.dumps({"strict_exit_code": strict["exit_code"], "snapshot": experimental["status"],
                       "experimental_total_minor": experimental["experimental_total_minor"],
                       "blockers": experimental["blockers"], "violations": experimental["violations"]}, ensure_ascii=False))
    return 0 if experimental["status"] == "passed" else 1


if __name__ == "__main__":
    raise SystemExit(main())
