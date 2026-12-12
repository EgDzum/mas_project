"""Run one explicitly local Helsinki diagnostic using Ollama and Valhalla."""

import argparse
import json
from pathlib import Path

from _bootstrap import ROOT
from src.experiments import load_config
from src.helsinki_runs import local_helsinki_run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--architecture", choices=["workflow", "single_agent", "mas"], required=True)
    parser.add_argument("--scenario", default="helsinki_smoke_01")
    parser.add_argument("--run-id", required=True)
    parser.add_argument("--config", default=ROOT / "configs/helsinki.ollama.toml", type=Path)
    parser.add_argument("--num-ctx", type=int, help="Override the local context size for a diagnostic run")
    args = parser.parse_args()
    try:
        cfg = load_config(args.config)
        if cfg.get("run_kind") != "helsinki_pilot" or cfg["llm"].get("provider") != "ollama":
            raise ValueError("Only the Ollama Helsinki diagnostic can be started by this command")
        if args.num_ctx is not None:
            cfg["llm"]["num_ctx"] = args.num_ctx
        saved = local_helsinki_run(cfg, args.architecture, args.scenario, "dev", args.run_id)
    except (ValueError, KeyError, OSError, RuntimeError) as exc:
        parser.exit(2, f"Local diagnostic failed: {exc}\n")
    print(json.dumps({"status": saved["status"], "strict_plans": len(saved["plans"]),
                      "snapshot_plans": len(saved["snapshot_plans"]), "resources": saved["resources"]}, ensure_ascii=False))
    return 0 if saved["snapshot_plans"] or saved["plans"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
