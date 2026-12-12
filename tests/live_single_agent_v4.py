"""Opt-in TASK_31 controls. Scripted decisions, local Valhalla, no LLM network calls."""
import json
from copy import deepcopy
from pathlib import Path
from uuid import uuid4

from src.batch import verify_run
from src.contracts import read_json
from src.experiments import load_config
from src.helsinki_runs import persist_helsinki_run, replay_helsinki_run
from src.intent_adapter import project
from src.llm import OpenAIClient, Reply, ScriptedClient, input_reservations, load_tokenizer
from src.profiles_v2 import development_profile
from tests.test_planning_contract import decisions, page
from tests.test_single_agent_v2 import FINISH, trace, turns
from tests.test_single_agent_v4 import granularity, submit


def events(path, kind):
    records = (json.loads(line) for line in (path/"events.jsonl").read_text(encoding="utf-8").splitlines())
    return [row for row in records if row["kind"] == kind]


def measure(client, answers, config):
    # Only use the request serializer. No provider session or credentials.
    serializer = object.__new__(OpenAIClient)
    serializer.config = config["llm"]
    serializer.transport = "chat_completions"
    enc = load_tokenizer("o200k_base")

    def size(value):
        return len(enc.encode_ordinary(json.dumps(value, ensure_ascii=False, separators=(",", ":"))))

    incoming = outgoing = peak = reserve = money = 0
    for request, answer in zip(client.requests, answers, strict=True):
        payload = serializer.payload(request["messages"], request["tools"], None, 9000)
        payload.update(payload.pop("extra_body"))
        estimate, billed = input_reservations(payload, enc)
        reserve = max(reserve, incoming + estimate)
        money = max(money, 2*(incoming+billed) + 8*(outgoing+9000))
        length = size(payload)
        peak = max(peak, length)
        incoming += length
        outgoing += len(enc.encode(json.dumps(answer.output)))
    return dict(schema=size(payload["tools"]), input=incoming, output=outgoing, peak=peak,
                reserve=reserve, usd=money/1e6)


def main():
    home = Path("infrastructure/valhalla/.local")/("task31-"+uuid4().hex)
    print(home, flush=True)
    profile = development_profile()

    def run(label, answers, expected=1, version=4):
        config = load_config(f"configs/helsinki.openrouter-single-v{version}.toml")
        client = ScriptedClient(answers)
        path = home/label
        result = persist_helsinki_run(path, config, "single_agent", config["scenario"], client, profile)
        assert verify_run(path)
        assert replay_helsinki_run(path, config, profile) == read_json(path/"evaluation.json")
        stats = result["resources"]
        print(label, result["status"], measure(client, answers, config),
              {k: stats.get(k, 0) for k in ("llm_calls", "tool_attempts", "internal_candidates",
                                           "state_publications", "valhalla_http_attempts", "submitted_count")},
              flush=True)
        assert stats["submitted_count"] == expected
        if expected:
            assert stats["submitted_snapshot_valid_fraction"] == 1
            return result["snapshot_plans"][0]["items"]

    reference = run("v3", granularity("A"), version=3)
    for label in "ABC":
        plan = run(label, granularity(label))
        assert plan == reference
        run("task27"+label, trace(label), expected=1 if label == "C" else 2)

    archive = Path("runs/helsinki-openrouter/helsinki_smoke_01-task29-single-01/full")
    assert verify_run(archive)
    ops = [row["arguments"] for row in events(archive, "tool_call")]
    first = [Reply(output=row["output"]) for row in events(archive, "llm_response")[:2]]
    tickets, stay, program = ops[10]["transport"], ops[11]["stay"], ops[30]["program"]
    revised = deepcopy(program)
    stops = revised["stops"]
    revised["stops"] = stops[:4]+[stops[6], stops[5], stops[4]]
    steps = [submit(tickets, stay, program), page("transport", 75),
             submit(dict(tickets, return_id="hel_transport_076"), program=revised, parent="v1.3"),
             page("stays"), submit(stay=decisions()[1], parent="v1.5")]
    run("repair", first+turns(steps, [1]*len(steps))+[FINISH])
    original = events(archive, "state_published")[-1]["content"]
    assert project(events(home/"repair", "state_published")[0]["content"]) == project(original)
    results = [r["result"] for r in events(home/"repair", "tool_result") if r["name"] == "submit_intent"]
    assert results[0]["diagnostic"]["code"] == "activity_window_too_short"
    assert results[1]["diagnostic"]["observed"]["observed"] == "unscheduled_ferry"
    assert results[2]["review"]["snapshot"]
    for view in ("auto", "full"):
        reads = [("get_item", dict(args, view=view)) for args in ops[14:30]]
        run(view, turns(reads, [1]*4+[3, 3]+[1]*6)+[FINISH], expected=0)
        assert sum(not row["new_facts"] for row in events(home/view, "detail_read")) == 7


if __name__ == "__main__":
    main()
