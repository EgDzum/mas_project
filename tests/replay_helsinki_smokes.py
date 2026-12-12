"""Save all nine engineering replay runs and independently check each result."""

import argparse
import json
from pathlib import Path

from src.contracts import read_json, write_json
from src.experiments import load_config
from src.helsinki_runs import persist_helsinki_run, replay_helsinki_run
from tests.helsinki_smoke import CONFIG, PROFILE, RecordedClient, controls
from tests.test_helsinki_architectures import ARCHITECTURES, CASES, conversation


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    config = load_config(CONFIG)
    plans = controls(config, RecordedClient(), args.output / "control")
    write_json(args.output / "scripted-profiles.json", {case: PROFILE for case in CASES})
    summaries = []
    for case in CASES:
        for architecture in ARCHITECTURES:
            target = args.output / f"{case}-{architecture}"
            result = persist_helsinki_run(target, config, architecture, case, conversation(architecture, case, plans[case]),
                                          PROFILE, valhalla_client=RecordedClient())
            replay = replay_helsinki_run(target, config, PROFILE)
            if replay != read_json(target / "evaluation.json") or result["status"] != "insufficient_data":
                raise ValueError(f"Unexpected engineering result for {target.name}")
            summaries.append({"case": case, "architecture": architecture, "status": result["status"],
                              "strict": len(result["plans"]), "conditional": len(result["conditional_plans"]),
                              **{k: result["resources"][k] for k in ("llm_calls", "tools", "valhalla_http_attempts", "route_cache_hits")}})
    write_json(args.output / "replay-summary.json", summaries)
    print(json.dumps(summaries, indent=2))


if __name__ == "__main__":
    main()
