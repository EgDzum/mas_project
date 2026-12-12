"""Independently verify and evaluate a sealed Helsinki pilot run offline."""

import argparse
import json
from pathlib import Path

from _bootstrap import ROOT
from src.contracts import read_json
from src.experiments import load_config
from src.helsinki_runs import replay_helsinki_run


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("run", type=Path)
    parser.add_argument("--config", default=ROOT / "configs/helsinki.experiment.toml", type=Path)
    parser.add_argument("--profiles", type=Path, help="Private profile mapping keyed by scenario ID; omit for Ollama diagnostics")
    args = parser.parse_args()
    try:
        case = read_json(args.run / "manifest.json")["scenario_id"]
        value = replay_helsinki_run(args.run, load_config(args.config), read_json(args.profiles)[case] if args.profiles else None)
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(2, f"Replay failed: {exc}\n")
    print(json.dumps(value, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
