"""Measure only the change in exchange representation on archived requests."""
import json
from _bootstrap import ROOT
from src.event_contract import observations
from src.llm import OpenAIClient, load_tokenizer
from src.offline import deny_network


def measure(path, encoder):
    def size(payload):
        text = json.dumps(payload, ensure_ascii=False, separators=(",", ":"))
        return len(encoder.encode_ordinary(text)) if encoder else len(text.encode("utf-8"))

    count = before = after = turns = 0
    for line in path.read_bytes().splitlines():
        e = json.loads(line)
        if e["kind"] != "llm_request":
            continue
        wire = e["payload"]
        old = e["input"]
        assert OpenAIClient._chat_messages(old) == wire["messages"]
        new = [*old[:2], *observations(old[2:])]
        if old != new:
            turns += 1
            rows = json.loads(new[2]["content"])["last_observations"]
            assert [r["result"] for r in rows] == [json.loads(o["output"]) for o in old[2:]
                                                    if o.get("type") == "function_call_output"]
        count += 1
        before += size(wire)
        after += size(dict(wire, messages=OpenAIClient._chat_messages(new)))
    return dict(calls=count, repacked=turns, before=before, after=after,
                reduction_percent=round(100*(before-after)/before, 2))


def main():
    deny_network()
    encoder = load_tokenizer("o200k_base")
    print("Counterfactual only. Unit:", encoder.name if encoder else "UTF-8 bytes")
    for role in ("single_agent", "mas", "blackboard"):
        run = ROOT/"runs/helsinki-openrouter"/f"helsinki_smoke_01-dsv4-{role}-02"
        print(role, measure(run/"full/events.jsonl", encoder))


if __name__ == "__main__":
    main()
