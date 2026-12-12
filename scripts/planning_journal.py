"""Read-only projection of sealed run logs, independent of the planner."""
import argparse
import json
from pathlib import Path

from _bootstrap import ROOT
from src.batch import verify_run
from src.contracts import read_json


def journal(directory):
    if not verify_run(directory):
        raise ValueError("Unsealed run")
    counts = read_json(directory / "result.json")["resources"]
    # An event is evidence of a step, not necessarily a charged operation.
    # In particular, branch_state need not cover every internal candidate.
    yield {"totals": {key: counts.get(key) for key in (
        "llm_attempts", "tool_attempts", "tools", "invalid_tool_attempts", "batch_rejected_calls",
        "page_hits", "questions", "internal_candidates", "schedule_attempts", "compiler_attempts",
        "candidate_checks", "submitted_count", "valhalla_http_attempts")}}
    with (directory / "events.jsonl").open(encoding="utf-8") as stream:
        for line in stream:
            event = json.loads(line)
            if event["kind"] not in {"tool_attempt", "tool_attempt_limit", "tool_rejected", "batch_rejected",
                                     "tool_execution", "tool_result", "state_published", "branch_state",
                                     "schedule", "candidate_review", "pool_validation", "valhalla_http_attempt"}:
                continue
            row = {key: event[key] for key in ("run_id", "seq", "parent_id", "kind", "actor", "name",
                                                "operation", "version", "status", "action") if key in event}
            result = event.get("result")
            if isinstance(result, dict):
                if "items" in result:
                    row["returned"] = len(result["items"])
                if "error" in result:
                    row["error"] = result["error"]
                if event["kind"] == "batch_rejected":
                    row.update(result)
            yield row


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    for record in journal(parser.parse_args().directory):
        print(json.dumps(record))
