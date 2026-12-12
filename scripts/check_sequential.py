"""Sequential engineering control. Only the local Valhalla endpoint receives requests."""
import argparse
import json
from pathlib import Path

from _bootstrap import ROOT
from src.contracts import read_json, write_json
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case, persist_helsinki_run, replay_helsinki_run
from src.llm import ScriptedClient
from src.selection import public_weights
from tests.sequential_control import replies


def main(directory):
    cfg = load_config(ROOT / "configs/helsinki.openrouter-sequential.toml")
    _, request = load_pilot_case(cfg, cfg["scenario"])
    profile = {"weights": public_weights(request, {}), "answers": {}}
    script = replies()
    client = ScriptedClient(script)
    result = persist_helsinki_run(directory, cfg, "workflow", request.id, client, profile)
    write_json(directory / "scripted_inputs.json", client.requests)
    print(result["status"], result["resources"], result["unresolved"])
    def size(value):
        return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())
    print("Scripted request/reply bytes", [(size(r), size(a.output or a.text))
                                           for r, a in zip(client.requests, script)])
    assert result["status"] == "snapshot_feasible" and len(result["snapshot_plans"]) == 1
    replay = replay_helsinki_run(directory, cfg)
    assert replay == read_json(directory / "evaluation.json")
    print("Independent replay equal", replay["snapshot_feasibility"]["passed_count"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    main(parser.parse_args().directory)
