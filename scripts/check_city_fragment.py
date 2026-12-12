"""Replay a saved city fragment or full plan without Valhalla or LLM calls."""

import argparse
import json
from pathlib import Path

from _bootstrap import ROOT
from src.catalog import DataLoadError, load_configured_dataset, load_scenario
from src.checks import validate_trip
from src.checks.dynamic_routes import validate_city_fragment
from src.routing.evidence import RouteEvidence
from src.routing.locations import LocationCatalog
from src.routing.store import RouteStore
from src.schemas import parse_scenario


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=ROOT / "configs/helsinki.toml")
    parser.add_argument("--access", type=Path, default=ROOT / "data/helsinki/routing_access.json")
    input_group = parser.add_mutually_exclusive_group(required=True)
    input_group.add_argument("--fragment", type=Path)
    input_group.add_argument("--plan", type=Path, help="Run the full trip validator with a saved scenario")
    parser.add_argument("--scenario", type=Path, help="Scenario JSON for --plan")
    parser.add_argument("--store", type=Path, required=True)
    args = parser.parse_args()
    if bool(args.plan) != bool(args.scenario):
        parser.error("--plan and --scenario must be given together")
    try:
        data = load_configured_dataset(args.config)
        if data.manifest is None or data.locations is None:
            raise ValueError("The selected dataset does not have routing evidence")
        locations = data.locations.with_additional(LocationCatalog.load(args.access))
        evidence = RouteEvidence(RouteStore(args.store, read_only=True), locations, data.manifest, data.fares)
        if args.plan:
            plan = json.loads(args.plan.read_text(encoding="utf-8"))
            report = validate_trip(data.catalogs, load_scenario(args.scenario), plan, route_evidence=evidence).to_dict()
            exit_code = report["exit_code"]
        else:
            fragment = json.loads(args.fragment.read_text(encoding="utf-8"))
            request = parse_scenario(fragment["scenario"])
            report = validate_city_fragment(data.catalogs, request, evidence, fragment["start_location_id"], fragment["items"])
            exit_code = 0 if report["status"] == "passed" else 1
    except (ValueError, KeyError, TypeError, OSError, DataLoadError) as exc:
        parser.exit(2, f"Cannot validate fragment: {exc}\n")
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return exit_code


if __name__ == "__main__":
    raise SystemExit(main())
