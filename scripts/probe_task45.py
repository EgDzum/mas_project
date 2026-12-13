"""Isolated DS wire diagnostic. Offline by default. Never calls a planner or submits a trip."""
import argparse
from copy import deepcopy
import json
import time

from _bootstrap import ROOT
from run_openrouter_helsinki import check_profile, preflight, _check_run_id
from src.architectures.decisions import require_shape
from src.contracts import digest, strict_json, write_json
from src.event_contract import GUIDE, decode
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case
from src.llm import APIUnavailable, OpenAIClient, validate_strict_schema
from src.planning import FLAT_TOOLS
from src.runtime import Limits, LimitExceeded, Runtime

PROFILE = ROOT / "configs/helsinki.openrouter-single-v4-dsv4-40k.toml"
CASES = [(effort, channel) for effort in ("low", "high") for channel in ("tool", "response_format")]
DESCRIPTION, SCHEMA = FLAT_TOOLS["submit_intent"]
TOOL = dict(type="function", name="submit_intent", description=DESCRIPTION, parameters=SCHEMA, strict=True)


def task(dataset, request):
    """Use a catalog fragment only. No trip, routes, prices, private profile or witness."""
    day = request.start_date
    result = []
    for kind, catalog in (("visit", "places"), ("meal", "food")):
        item = next(x for x in dataset.catalogs[catalog].items
                    if any(h.date == day and h.status == "open" for h in x.opening_hours)
                    and (kind == "visit" or x.meal_types))
        result.append(dict(kind=kind, offer_id=item.id, day=day.isoformat(),
                           minutes=item.recommended_duration_minutes,
                           meal_type=item.meal_types[0] if kind == "meal" else None))
    result.extend(dict(kind=k, offer_id=None, day=d.isoformat(), minutes=m, meal_type=None)
                  for k, d, m in (("check_in", day, 15), ("rest", day, 480), ("check_out", request.end_date, 15)))
    return result


def prompt(rows, channel):
    operation = "Call submit_intent once." if channel == "tool" else "Return one JSON object matching the schema."
    lines = ["Wire test only. " + operation, GUIDE,
             "parent root, scope none, transport and stay null. program.return_mode walk. "
             "Use walk and booking_id null for each stop. Exactly these stops in order:"]
    for row in rows:
        lines.append(" ".join(str(row[k]) for k in ("day", "kind", "minutes", "offer_id", "meal_type")
                              if row[k] is not None))
    return [dict(role="user", content="\n".join(lines))]


def check(reply, channel, rows):
    calls = [x for x in reply.output if x.get("type") == "function_call"]
    if channel == "tool":
        if len(calls) != 1 or calls[0]["name"] != TOOL["name"]:
            raise ValueError("unexpected_call")
        obj = strict_json(calls[0]["arguments"])
    else:
        if calls:
            raise ValueError("unexpected_tool")
        obj = strict_json(reply.text)
    require_shape("probe", obj, SCHEMA)
    if (obj["parent"] != "root" or obj["scope"] != "none" or obj["transport"] is not None
            or obj["stay"] is not None or not obj["program"] or obj["program"]["return_mode"] != "walk"):
        raise ValueError("wrong_envelope")
    stops = obj["program"]["stops"]
    if len(stops) != len(rows):
        raise ValueError("wrong_length")
    for pos, (stop, target) in enumerate(zip(stops, rows, strict=True)):
        decode(stop, ["program", "stops", pos])
        if stop != dict(target, mode="walk", booking_id=None):
            raise ValueError(f"wrong_stop_{pos+1}")


def run(config, rows, rt, client_factory):
    results = []
    for effort, channel in CASES:
        settings = deepcopy(config["llm"])
        settings["generation"]["reasoning"]["effort"] = effort
        client = client_factory(settings)
        rt.event("probe", "stage", stage=f"{channel}_{effort}")
        start = time.monotonic()
        reply = client.generate(prompt(rows, channel), [TOOL] if channel == "tool" else [], rt,
                                "probe", SCHEMA if channel == "response_format" else None)
        response = next(e for e in reversed(rt.events) if e["kind"] == "llm_response")
        if (response.get("provider_upstream") != "Baidu" or
                response.get("model") not in {settings["model"], settings["upstream_model"]} or
                not rt.counts["usage_complete"] or not rt.counts["token_usage_complete"]):
            raise APIUnavailable("Unconfirmed upstream or usage")
        result = dict(requested_effort=effort, channel=channel, seconds=time.monotonic()-start,
                      usage=response["usage"], finish=response.get("finish_reason"))
        try:
            check(reply, channel, rows)
            result["outcome"] = "exact"
        except (ValueError, TypeError, RecursionError) as exc:
            result.update(outcome="mismatch", diagnostic=str(exc)[:240])
        results.append(result)
        rt.event("probe", "mixed_result", **result)
        rt.check()
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--allow-api", action="store_true")
    parser.add_argument("--run-id")
    args = parser.parse_args()
    cfg = load_config(PROFILE)
    check_profile(cfg)
    validate_strict_schema(SCHEMA)
    ds, req = load_pilot_case(cfg, cfg["scenario"])
    rows = task(ds, req)
    plan = dict(cases=CASES, limits=cfg["probe_limits"], schema_hash=digest(SCHEMA),
                fragment_hash=digest(rows))
    if not args.allow_api:
        print(json.dumps(dict(plan, mode="offline", requests_sent=0), indent=2))
        return 0
    if not args.run_id:
        parser.error("--run-id required with --allow-api")
    _check_run_id(args.run_id)
    root = ROOT/cfg["runs_dir"]/("mixed-"+args.run_id)
    if root.exists():
        parser.error("Probe directory already exists")
    ds, req, price, ready = preflight(cfg)
    if task(ds, req) != rows or not ready["key_present"]:
        parser.error("Check input snapshot and credentials")
    root.mkdir(exist_ok=False, parents=True)
    write_json(root/"preflight.json", dict(ready, diagnostic=plan))
    rt = Runtime(root.name, root/"events.jsonl", Limits(**cfg["probe_limits"]), price)
    try:
        results = run(cfg, rows, rt, lambda settings: OpenAIClient(settings, allow_api=True))
    finally:
        write_json(root/"resources.json", rt.summary())
    write_json(root/"comparison.json", results)
    print(json.dumps(results, indent=2))
    return int(any(x["outcome"] != "exact" for x in results))


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (APIUnavailable, LimitExceeded, OSError, ValueError) as exc:
        raise SystemExit(f"Mixed probe stopped ({type(exc).__name__}). Check local events and preflight.") from None
