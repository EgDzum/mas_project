"""Two independent OpenRouter interface checks. No full planner invocation."""
import argparse
import json
import re
from time import monotonic
from urllib.request import urlopen
from uuid import uuid4

from _bootstrap import ROOT
from probe_task45 import PROFILE, TOOL, SCHEMA, task, prompt, check
from src.contracts import write_json
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case
from src.llm import OpenAIClient, Reply, validate_strict_schema
from src.runtime import Limits, Runtime

MODEL = "google/gemini-2.5-flash-lite"
TAG = "google-ai-studio"
PRICE = dict(input_per_million=.10, cached_input_per_million=.01, output_per_million=.40)


VERTEX = "google/gemini-3.1-flash-lite"
FLASH = "deepseek/deepseek-v4.1-flash-1017"
PROFILES = {
    FLASH: ("relace/prime", "Relace", dict(input_per_million=.02,
             cached_input_per_million=.015, output_per_million=.50)),
    MODEL: (TAG, "Google AI Studio", PRICE),
    VERTEX: ("google-vertex/global", "Google", dict(input_per_million=.25,
             cached_input_per_million=.025, output_per_million=1.50)),
}


class GeminiProbe(OpenAIClient):
    def payload(self, messages, tools, schema, maximum):
        body = super().payload(messages, tools, schema, maximum)
        # Router expects a slug, response reports the display name.
        tag, _, price = PROFILES[self.config["model"]]
        body["extra_body"]["provider"] = dict(only=[tag], order=[tag], allow_fallbacks=False,
            require_parameters=True, max_price=dict(prompt=price["input_per_million"], completion=price["output_per_million"], request=0))
        return body


def endpoint(data, model=MODEL):
    tag, provider, price = PROFILES[model]
    for row in data["endpoints"]:
        rates = row["pricing"]
        if (data["id"] == model and row["tag"] == tag and row["status"] == 0
                and row["provider_name"] == provider and row.get("service_tier") == ("priority" if model == FLASH else None)
                and {"tools", "response_format", "structured_outputs"} <= set(row["supported_parameters"])
                and float(rates["prompt"]) == price["input_per_million"]/1e6 and float(rates["completion"]) == price["output_per_million"]/1e6
                and float(rates.get("request", 0)) == 0 and not rates.get("overrides")
                and float(rates.get("internal_reasoning", 0)) <= price["output_per_million"]/1e6
                and float(rates.get("input_cache_read", 0)) <= price["cached_input_per_million"]/1e6):
            return row
    raise ValueError("No matching endpoint or pricing changed")


def restore(root, rows, rt):
    events = [json.loads(line) for line in (root/"events.jsonl").read_bytes().splitlines()]
    if [e["kind"] for e in events] != ["llm_request", "llm_response", "llm_usage_accounted",
                                       "llm_error", "llm_http_outcome"]:
        raise ValueError("Expected one accounted Flash response")
    req, resp = events[:2]
    raw = resp["raw"]
    route = req["payload"]["provider"]
    if (req["model"] != FLASH or req["input"] != prompt(rows, "tool") or req["tools"] != [TOOL]
            or route["only"] != [PROFILES[FLASH][0]] or route["allow_fallbacks"]
            or raw["provider"].casefold() != "relace" or raw["model"] not in (FLASH, FLASH.replace("1017", "20261017"))
            or not raw.get("id") or resp["parent_id"] != req["seq"] or resp["finish_reason"] != "tool_calls"):
        raise ValueError("Incompatible Flash response")
    calls = raw["choices"][0]["message"]["tool_calls"]
    check(Reply(output=[dict(type="function_call", **c["function"]) for c in calls]), "tool", rows)
    usage = resp["usage"]
    if (usage["provider_cost_usd"] != raw["usage"]["cost"] or usage["input_tokens"] != raw["usage"]["prompt_tokens"]
            or usage["output_tokens"] != raw["usage"]["completion_tokens"]):
        raise ValueError("Usage mismatch")
    rt.counts.update(llm_calls=1, llm_attempts=1, errors=1)
    rt.started -= json.loads((root/"resources.json").read_bytes())["seconds"]
    rt.record_usage(usage)
    rt.event("probe", "restored_tool", source=root.name, response_id=raw["id"], usage=usage)
    return dict(channel="tool", seconds=round(resp["duration"], 3), outcome="exact", source=root.name)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-api", action="store_true")
    parser.add_argument("--resume")
    choice = parser.add_mutually_exclusive_group()
    choice.add_argument("--flash", action="store_true", help=FLASH)
    choice.add_argument("--vertex", action="store_true", help="Gemini 3.1 Flash Lite via Google Vertex")
    args = parser.parse_args()
    model = FLASH if args.flash else VERTEX if args.vertex else MODEL
    _, provider, price = PROFILES[model]
    cfg = load_config(PROFILE)
    rows = task(*load_pilot_case(cfg, cfg["scenario"]))
    validate_strict_schema(SCHEMA)
    settings = dict(cfg["llm"], model=model, upstream_model=model, generation={},
                    max_completion_tokens=65535, timeout_seconds=40,
                    provider_routing=dict(order=[provider.casefold()], only=[provider.casefold()],
                                          allow_fallbacks=False, require_parameters=True))
    if args.flash:
        settings.update(upstream_model="deepseek/deepseek-v4.1-flash-20261017",
                        generation={"reasoning": {"effort": "low"}})
    limits = Limits(llm_attempts=2, input_tokens=12000, output_tokens=2800, max_output_tokens=1400,
                    cost_usd=.01, seconds=100, tools=0, questions=0, valhalla_http_attempts=0)
    results = []
    if args.resume:
        if not args.flash or not re.fullmatch(r"flash-probe-[0-9a-f]{12}", args.resume):
            parser.error("Use --flash --resume flash-probe-<id>")
        source = ROOT/cfg["runs_dir"]/args.resume
        results.append(restore(source, rows, Runtime("offline", limits=limits, pricing=price)))
        print(results[0])
    if not args.allow_api:
        print(model, "offline, requests=0", limits)
        return
    with urlopen("https://openrouter.ai/api/v1/models/"+model+"/endpoints", timeout=12) as res:
        match = endpoint(json.load(res)["data"], model)
    client = GeminiProbe(settings, allow_api=True)
    root = ROOT/cfg["runs_dir"]/(("flash-probe-" if args.flash else "gemini-probe-")+uuid4().hex[:12])
    if args.resume:
        root = source/"resume-json"
    root.mkdir(exist_ok=False, parents=True)
    print(root, flush=True)
    write_json(root/"endpoint.json", match)
    rt = Runtime(root.name, root/"events.jsonl", limits, price)
    if args.resume:
        restore(source, rows, rt)
    try:
        for channel in ("tool", "response_format")[len(results):]:
            print("Checking", channel, flush=True)
            start = monotonic()
            reply = client.generate(prompt(rows, channel), [TOOL] if channel == "tool" else [],
                                    rt, "probe", SCHEMA if channel == "response_format" else None)
            row = dict(channel=channel, seconds=round(monotonic()-start, 3), outcome="exact")
            try:
                check(reply, channel, rows)
            except (ValueError, TypeError, RecursionError) as exc:
                row.update(outcome="mismatch", diagnostic=str(exc)[:200])
            print(row, flush=True)
            results.append(row)
    finally:
        write_json(root/"comparison.json", results)
        write_json(root/"resources.json", rt.summary())
        print("USD", rt.summary()["cost_usd"])
    return int(any(r["outcome"] != "exact" for r in results))


if __name__ == "__main__":
    raise SystemExit(main())
