"""Verify the frozen profiles and independently evaluate their local reference runs."""
import json
from datetime import datetime

from _bootstrap import ROOT
from src.offline import deny_network
from src.contracts import digest, read_json
from src.experiment_contract import settings
from src.experiments import load_config
from src.helsinki_runs import replay_helsinki_run
from src.profiles_v2 import development_profile
from src.routing.store import RouteStore


def check_workflow(root, plans):
    selection = read_json(root/"candidates.json")["selection_v2"]
    rows = selection["checks"]
    # This reference has six distinct signatures and point-valued objectives.
    points = [tuple(bounds[0] for bounds in row["objectives"].values()) for row in rows]
    if (len({digest(row["signature"]) for row in rows}) != 6
            or any(not r["snapshot"] or any(a != b for a, b in r["objectives"].values()) for r in rows)):
        raise ValueError("Unexpected candidate set")
    front = [i for i, point in enumerate(points)
             if not any(other != point and all(a >= b for a, b in zip(other, point, strict=True))
                        for other in points)]
    if front != selection["frontier"] or [selection["pool"][i] for i in front] != plans:
        raise ValueError("Different public Pareto selection")
    events = [json.loads(line) for line in (root/"events.jsonl").read_bytes().splitlines()]
    intents = [e["state"]["intent"] for e in events if e["kind"] == "branch_state" and ".food." in e["key"]]
    for intent, plan in zip(intents, selection["pool"], strict=True):
        tickets = [item["reference_id"] for item in plan["items"] if item["type"] == "transport"]
        stops = [(item["type"], item["reference_id"], item["start_at"][:10],
                  (datetime.fromisoformat(item["end_at"]) - datetime.fromisoformat(item["start_at"])).total_seconds())
                 for item in plan["items"] if item["type"] in ("meal", "visit")]
        expected = [(s["kind"], s["offer_id"], s["day"], 60*s["minutes"])
                    for s in intent["stops"] if s["kind"] in ("meal", "visit")]
        if (stops != expected or plan["selected_stay"]["reference_id"] != intent["stay"]["offer_id"]
                or tickets != [intent["transport"][k] for k in ("outbound_id", "return_id")]):
            raise ValueError("Plan differs from branch intent")


def main():
    deny_network()
    lock = read_json(ROOT/"docs/baselines_gpt54_27k.json")
    for name, fingerprint in lock["implementation_files"].items():
        if digest((ROOT/name).read_text(encoding="utf-8")) != fingerprint:
            raise ValueError(f"Baseline source changed: {name}")
    for architecture, entry in lock["profiles"].items():
        cfg = load_config(ROOT/entry["config"])
        settings(cfg, architecture)
        if (digest(cfg) != entry["configuration_hash"] or cfg["limits"] != lock["limits"]
                or cfg["implementation_version"] != entry["implementation"]
                or cfg["scenario"] != lock["scenario"] or cfg["llm"]["model"] != lock["model"]
                or cfg["llm"]["generation"] != lock["generation"]):
            raise ValueError(f"{architecture}: baseline profile changed")
        root = ROOT/cfg["runs_dir"]/entry["reference_run"]/"full"
        manifest = read_json(root/"manifest.json")
        if (digest(read_json(root/"complete.json")) != entry["reference_seal"]
                or manifest["code_hash"] != entry["reference_code_hash"]
                or manifest["architecture"] != architecture or manifest["run_id"] != entry["reference_run"]):
            raise ValueError(f"{architecture}: different archived reference")
        # Replay the historical ceiling, never relabel a 20k observation as 27k.
        cfg["limits"]["output_tokens"] = entry["reference_output_tokens"]
        replay = replay_helsinki_run(root, cfg, development_profile())
        if replay != read_json(root/"evaluation.json"):
            raise ValueError(f"{architecture}: evaluation mismatch")
        routes = RouteStore(root/"routes.sqlite", read_only=True)
        index = read_json(root/"route_index.json")
        ids = set(routes.ids())
        if set(index["route_ids"]) != ids or any(routes.get(key) is None for key in ids):
            raise ValueError(f"{architecture}: route index mismatch")
        plans = read_json(root/"result.json")["snapshot_plans"]
        if architecture == "workflow":
            check_workflow(root, plans)
        final = {e["reference_id"] for plan in plans for e in plan["items"] if e["type"] == "transfer"}
        if final != set(index["final_route_ids"]) or not final <= ids:
            raise ValueError(f"{architecture}: final route mismatch")
        print(architecture, "OK", "baseline", lock["limits"]["output_tokens"],
              "replayed", entry["reference_output_tokens"], "plans", len(plans),
              "routes", len(ids), "final", len(final))


if __name__ == "__main__":
    main()
