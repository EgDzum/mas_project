"""Re-evaluate sealed GPT-5.4 development runs without modifying the originals."""
import json
from _bootstrap import ROOT
from src.contracts import digest, read_json
from src.experiments import load_config
from src.helsinki_runs import replay_helsinki_run
from src.offline import deny_network
from src.outcome_metrics import PREVIOUS_SCORING, score_outcomes
from src.profiles_v2 import development_profile


def main():
    deny_network()
    results = []
    for path in sorted((ROOT/"configs").glob("helsinki.openrouter-*-gpt54*.toml")):
        cfg = load_config(path)
        for root in sorted((ROOT/cfg["runs_dir"]).glob("*/full")):
            manifest = read_json(root/"manifest.json")
            if manifest.get("configuration_hash") != digest(cfg):
                continue
            report = replay_helsinki_run(root, cfg, development_profile())
            if report != read_json(root/"evaluation.json"):
                raise ValueError(f"Replay mismatch: {root}")
            if report.get("scoring_version") == PREVIOUS_SCORING:
                report["metrics"] = report.pop("legacy_metrics")
                del report["scoring_version"]
            if "scoring_version" not in report:
                report = score_outcomes(report, manifest["limits"])
            results.append({k: report[k] for k in ("run_id", "architecture", "mode", "version", "scenario_id",
                            "status", "scoring_version",
                            "process", "metrics", "legacy_metrics", "resources")} |
                           {"source_seal": digest(read_json(root/"complete.json"))})
    if not results:
        raise SystemExit("No matching sealed Helsinki runs")
    print(json.dumps(results, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
