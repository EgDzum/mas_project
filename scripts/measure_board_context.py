"""Read the sealed TASK_39 archive locally. No requests and no writes."""
import json
from _bootstrap import ROOT
from src.architectures.board_view import board_view, restore_view
from src.architectures.single_agent_v2 import encode
from src.batch import verify_run
from src.contracts import digest
from src.llm import load_tokenizer, input_reservations


def measure(directory):
    if not verify_run(directory):
        raise ValueError("Missing or modified run")
    events = [json.loads(line) for line in (directory/"events.jsonl").read_bytes().splitlines()]
    enc = load_tokenizer("o200k_base")
    if not enc:
        raise RuntimeError("o200k_base required")
    rows = []
    for i, event in enumerate(events):
        if event["kind"] != "llm_request":
            continue
        wire = event["payload"]
        old = wire["messages"][1]["content"]
        context = json.loads(old)
        new = encode(board_view(context))
        if digest(restore_view(json.loads(new))) != digest(context):
            raise ValueError(f"Lossy projection at {event['seq']}")
        messages = list(wire["messages"])
        messages[1] = dict(messages[1], content=new)
        projected = dict(wire, messages=messages)
        before, after = [input_reservations(p, enc, events=events[:i], verified_cost=True)
                         for p in (wire, projected)]
        if before != (event["estimated_global_input_tokens"], event["monetary_input_tokens"]):
            raise ValueError("Cannot reproduce original reservation")
        rows.append(dict(seq=event["seq"], actor=event["actor"], context_before=len(enc.encode_ordinary(old)),
                         context_after=len(enc.encode_ordinary(new)), estimate_before=before[0], estimate_after=after[0],
                         monetary_before=before[1], monetary_after=after[1]))
    totals = {k: sum(row[k] for row in rows) for k in rows[0] if k not in ("seq", "actor")}
    return dict(requests=rows, totals=totals)


if __name__ == "__main__":
    path = ROOT/"runs/helsinki-openrouter/helsinki_smoke_01-task39-blackboard-gpt54-40k-01/full"
    print(json.dumps(measure(path), indent=2))
