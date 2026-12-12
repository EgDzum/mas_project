"""Engineering replay of archived choices only. Never call a model or edit the archive."""
import argparse
import json
from pathlib import Path

from _bootstrap import ROOT
from src.batch import verify_run
from src.contracts import read_json
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case, persist_helsinki_run, replay_helsinki_run
from src.llm import Reply, ScriptedClient
from src.selection import public_weights


def events(directory):
    return [json.loads(line) for line in (directory / "events.jsonl").read_text(encoding="utf-8").splitlines()]


def main(output):
    cfg = load_config(ROOT / "configs/helsinki.openrouter-sequential.toml")
    source = ROOT / cfg["runs_dir"] / "helsinki_smoke_01-task17-sequential-06/full"
    assert verify_run(source)
    assert replay_helsinki_run(source, cfg) == read_json(source / "evaluation.json")
    original = events(source)
    replies = []
    for row in original:
        if row["kind"] == "llm_response":
            items = row["output"]
            replies.append(Reply(output=items, text="".join(i.get("content", "") for i in items)))
    _, request = load_pilot_case(cfg, cfg["scenario"])
    profile = {"weights": public_weights(request, {}), "answers": {}}
    result = persist_helsinki_run(output, cfg, "workflow", request.id, ScriptedClient(replies), profile)
    print(result["status"], result["resources"], result["unresolved"])
    assert result["status"] == "snapshot_feasible"
    assert verify_run(output) and verify_run(source)
    assert replay_helsinki_run(output, cfg) == read_json(output / "evaluation.json")
    def intents(rows):
        return [r["state"]["intent"] for r in rows if r["kind"] == "travel_state"]
    assert len(intents(original)) == 4 and intents(original) == intents(events(output))
    print("All four intents unchanged. Independent evaluation matches.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    main(parser.parse_args().output)
