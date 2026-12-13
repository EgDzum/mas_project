"""Audit pre-TASK_44 diagnostic archives offline. Never resubmit an archived call."""
from collections import Counter
from copy import deepcopy
import json

from _bootstrap import ROOT
from src.architectures.board_view import board_view, restore_view
from src.architectures.decisions import ArgumentIssue, require_shape
from src.contracts import digest, read_json, strict_json
from src.experiments import load_config
from src.offline import deny_network
from src.planning import INTENT_TOOLS
from src.planning_memory import compact_history, stage_view
from src.profiles_v2 import development_profile
from src.reporting import verified_report, verify_block


def size(data):
    return len(json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8"))


def reproject(data):
    """Same observations, same order. Only measure representation, not a new conversation."""
    if "parents" in data and "stage" in data:
        # A TASK_44 request may already use both shared-field projections.
        data = dict(data)
        for key in ("parents", "offers"):
            shared = data.pop("shared_"+key[:-1]+"_fields", {})
            if shared:
                data[key] = ({k: {**shared, **row} for k, row in data[key].items()} if key == "parents" else
                             [{**shared, **row} for row in data[key]])
        view = stage_view(data)
        for key in ("parents", "offers"):
            shared = view.get("shared_"+key[:-1]+"_fields", {})
            original = data.get(key, {})
            if shared:
                restored = ({k: {**shared, **v} for k, v in view[key].items()} if key == "parents" else
                            [{**shared, **v} for v in view[key]])
                if restored != original:
                    raise ValueError("Lossy stage projection")
        return view
    if "facts" in data and "searches" in data:
        view = deepcopy(data)
        compact_history(view)
        return view
    if "board" in data:
        original = restore_view(data)
        view = board_view(original)
        if restore_view(view) != original:
            raise ValueError("Lossy board projection")
        return view
    if data.get("handoffs"):
        original = dict(data)
        original["board"] = original.pop("handoffs")
        if "handoff_format" in original:
            original["board_format"] = original.pop("handoff_format")
            original = restore_view(original)
        view = board_view(original)
        if restore_view(view) != original:
            raise ValueError("Lossy handoff projection")
        view["handoffs"] = view.pop("board")
        view["handoff_format"] = view.pop("board_format").replace("this board", "these handoffs")
        return view
    return data


def inspect_arguments(events):
    """Diagnose the first unsupported boundary without inferring any corrected action."""
    stats = Counter()
    versions = {"root"}
    own = {}
    for e in events:
        if e["kind"] == "state_published":
            versions.add(e["version"])
        if e["kind"] == "tool_result" and e["name"].startswith("search_"):
            own.setdefault(e["actor"], set()).update(x["id"] for x in e["result"].get("items", ()))
        if e["kind"] != "llm_response":
            continue
        for item in e["raw"]["choices"][0]["message"].get("tool_calls") or ():
            call = item["function"]
            stats["functions"] += 1
            try:
                args = strict_json(call["arguments"])
            except ValueError:
                stats["invalid_json"] += 1
                continue
            if call["name"] == "submit_intent":
                try:
                    require_shape(call["name"], args, INTENT_TOOLS["submit_intent"][1])
                except ArgumentIssue:
                    stats["intent_schema"] += 1
                    continue
                if args["parent"] not in versions:
                    stats["unknown_parent"] += 1
            if call["name"] == "return_proposal" and e["actor"] in ("places", "stay"):
                if set(args["offer_ids"])-own.get(e["actor"], set()):
                    stats["mixed_selection"] += 1
    return dict(stats)


def main():
    deny_network()
    cfgs = {digest(c): c for f in (ROOT/"configs").glob("helsinki.openrouter-*.toml")
            if "gpt54" in f.name or "dsv4" in f.name for c in [load_config(f)]}
    total = 0
    blocks = {}
    for path in sorted((ROOT/"runs/helsinki-openrouter").glob("*/full")):
        name = path.parent.name
        if not ("gpt54" in name or "dsv4" in name):
            continue
        manifest = read_json(path/"manifest.json")
        report = verified_report(path, cfgs[manifest["configuration_hash"]], development_profile())
        total += 1
        print(name, "verified", report["status"], len(report["rows"]))
        if "dsv4" not in name:
            continue
        group = blocks.setdefault((report["scenario_id"], name.rsplit("-", 1)[-1]), {})
        if report["architecture"] in group:
            raise ValueError("Repeated architecture within a diagnostic block")
        group[report["architecture"]] = report
        events = [json.loads(line) for line in (path/"events.jsonl").read_bytes().splitlines()]
        before = after = 0
        for e in events:
            if e["kind"] == "llm_request":
                data = json.loads(e["payload"]["messages"][1]["content"])
                before += size(data)
                after += size(reproject(data))
        print("  user-state bytes", before, after, f"{100*(after/before-1):+.2f}%", inspect_arguments(events))
    if not total:
        raise SystemExit("Local diagnostic archives unavailable")
    for key, group in blocks.items():
        if len(group) < 4:
            print("Incomplete block", key, sorted(group))
        else:
            print("Verified block", key, verify_block(group))
    print("Verified", total)


if __name__ == "__main__":
    main()
