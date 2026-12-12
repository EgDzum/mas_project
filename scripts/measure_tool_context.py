"""Measure TASK_8 on saved tool responses without calling an LLM or Valhalla."""

from copy import deepcopy
import json

from _bootstrap import ROOT
from src.architectures.common import instruction
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case
from src.runtime import Limits, Runtime
from src.tools import ToolRegistry


RUNS = ("workflow-04", "workflow-05", "single-agent-01", "mas-01")
GUIDANCE = "\nUse tools if still needed. If finishing, return one JSON object with this schema: "


def encode(value):
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def size(value):
    return len(encode(value).encode("utf-8"))


def context_reserve(payload):
    history = deepcopy(payload["messages"])
    prompt, schema = history[0]["content"].split(GUIDANCE, 1)
    history[0]["content"] = prompt
    tools = [{"type": "function", **tool["function"], "strict": True} for tool in payload["tools"]]
    return len(json.dumps([history, tools, json.loads(schema)], ensure_ascii=False).encode("utf-8")) // 3 + 256


def measure(run, registry):
    path = ROOT / "runs" / "helsinki-ollama" / run / "events.jsonl"
    events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
    request = next(event for event in reversed(events) if event["kind"] == "llm_request")
    original = deepcopy(request["input"])
    pages = []
    for event in events:
        if event["kind"] != "tool_result" or not event["name"].startswith("search_"):
            continue
        raw = event["result"]
        call = events[event["parent_id"] - 1]
        full = registry.execute(event["name"], call["arguments"])
        assert [row["id"] for row in full["items"]] == [row["id"] for row in raw["items"]]
        pages.append((event, call, registry.search_view(event["name"], full)))

    # Reconstruct the rejected next request when the last response never reached the model.
    patched_before_cutoff = bool(events[-1]["seq"] > request["seq"] and events[-1]["kind"] == "tool_result")
    last_allowed = context_reserve(original)
    if patched_before_cutoff:
        event, call, _ = pages[-1]
        original["messages"].extend([
            {"role": "assistant", "content": None, "tool_calls": [
                {"id": "call_12345678", "type": "function", "function": {
                    "name": call["name"], "arguments": call["arguments"]}}]},
            {"role": "tool", "tool_name": event["name"], "content": encode(event["result"])},
        ])

    updated = deepcopy(original)
    old_prompt = original["messages"][0]["content"]
    updated["messages"][0]["content"] = instruction(request["actor"]) + GUIDANCE + old_prompt.split(GUIDANCE, 1)[1]
    definitions = {d["name"]: d for d in registry.definitions}
    tools = []
    for tool in updated["tools"]:
        name = tool["function"]["name"]
        if name in {"get_reviews", "search_transfers"}:
            continue
        if name in definitions:
            tool["function"] = {k: v for k, v in definitions[name].items() if k not in {"type", "strict"}}
        tools.append(tool)
    updated["tools"] = tools

    used, seen, measurements = set(), set(), []
    for message in updated["messages"]:
        if message["role"] != "tool" or not message.get("tool_name", "").startswith("search_"):
            continue
        previous = json.loads(message["content"])
        for event, call, card in pages:
            if event["seq"] in used or event["name"] != message["tool_name"]:
                continue
            if previous == event["result"] or (previous.get("status") == "page_already_shown"
                                               and previous.get("total") == card["total"]):
                used.add(event["seq"])
                shown = card
                if card["query_id"] in seen:
                    shown = {k: v for k, v in card.items() if k != "items"}
                    shown.update(status="page_already_shown", previous_call_id="local-00-0",
                                 message="Use the earlier page, get_item by ID, or next_offset.")
                seen.add(card["query_id"])
                message["content"] = encode(shown)
                measurements.append((event["seq"], len(card["items"]), size(event["result"]), size(card), size(shown)))
                break
        else:
            raise ValueError(f"Unmatched search response in {run}")

    return {
        "run": run, "seq": request["seq"], "reconstructed_next": patched_before_cutoff,
        "full_search_bytes": sum(p[2] for p in measurements),
        "compact_search_bytes": sum(p[3] for p in measurements),
        "model_search_bytes": sum(p[4] for p in measurements),
        "tools_bytes": [size(original["tools"]), size(updated["tools"])],
        "system_bytes": [len(old_prompt.encode()), len(updated["messages"][0]["content"].encode())],
        "payload_bytes": [size(original), size(updated)],
        "last_logged_reserve": last_allowed,
        "estimated_context_tokens": [context_reserve(original), context_reserve(updated)],
        "pages": measurements,
    }


def main():
    dataset, request = load_pilot_case(load_config(ROOT / "configs/helsinki.ollama.toml"), "helsinki_smoke_01")
    registry = ToolRegistry(dataset.catalogs, request, Runtime("task8-measure", limits=Limits(tools=1000)),
                            snapshot_policy="helsinki_snapshot_v1")
    for run in RUNS:
        print(encode(measure(run, registry)))
    for kind in ("transport", "stays", "places", "food"):
        pages = []
        offset = 0
        while offset is not None:
            page = registry.execute("search_" + kind, {"filters_json": "{}", "offset": offset, "limit": 3})
            view = registry.search_view("search_" + kind, page)
            pages.append(size(view))
            offset = page["next_offset"]
        print(encode({"kind": kind, "pages": len(pages), "median_bytes": sorted(pages)[len(pages)//2],
                      "max_bytes": max(pages), "within_2000": sum(value <= 2000 for value in pages)}))


if __name__ == "__main__":
    main()

