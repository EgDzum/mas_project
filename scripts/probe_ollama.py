"""Run small, real local Ollama capability checks before itinerary planning."""

import argparse
import json
from pathlib import Path

from _bootstrap import ROOT
from src.contracts import write_json
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case
from src.ollama import LOCAL_PRICING, OllamaClient
from src.routing.evidence import open_routing
from src.runtime import Limits, Runtime
from src.schemas import parse_event
from src.tools import ToolRegistry


def shape(fields):
    return {"type": "object", "properties": fields, "required": list(fields), "additionalProperties": False}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--model-config", default=ROOT / "configs/llm.ollama.toml", type=Path)
    args = parser.parse_args()
    import tomllib

    client = OllamaClient(tomllib.loads(args.model_config.read_text(encoding="utf8")))
    args.output.mkdir(parents=True, exist_ok=False)
    cfg = load_config(ROOT / "configs/helsinki.experiment.toml")
    dataset, request = load_pilot_case(cfg, "helsinki_a")
    service, evidence = open_routing(dataset, ROOT / cfg["graph_manifest"], args.output / "routes.sqlite")
    runtime = Runtime("ollama-probes", args.output / "events.jsonl", Limits(llm_attempts=14, seconds=1000,
                        max_output_tokens=720), LOCAL_PRICING)
    registry = ToolRegistry(dataset.catalogs, request, runtime, routing=service, route_evidence=evidence)
    tools = {item["name"]: item for item in registry.definitions}
    results = {}

    def generate(label, history, offered=(), schema=None):
        try:
            reply = client.generate(history, [tools[k] for k in offered], runtime, label, schema)
        except (ValueError, RuntimeError) as exc:
            results[label] = {"pass": False, "error": str(exc)}
            return None
        results[label] = {"pass": False, "text": reply.text, "calls": reply.output, "usage": reply.usage}
        return reply

    def ask(label, text, schema=None):
        return generate(label, [{"role": "user", "content": text}], schema=schema)

    response = ask("text", "One word only: what is the capital of Finland?")
    results["text"]["pass"] = bool(response and response.text.strip().rstrip(".") == "Helsinki")
    string, integer = {"type": "string"}, {"type": "integer"}
    response = ask("json", "Return destination Helsinki and number of adults 2 as JSON.",
                   shape({"destination": string, "adults": integer}))
    try:
        results["json"]["pass"] = bool(response and json.loads(response.text) == {"destination": "Helsinki", "adults": 2})
    except ValueError:
        pass

    history = [{"role": "user", "content": "Call get_item for hotel offer hel_stay_003. In your final response give its name."}]
    reply = generate("one_tool", history, ["get_item"])
    if reply and len(reply.output) == 1 and reply.output[0].get("name") == "get_item":
        call = reply.output[0]
        try:
            arguments = json.loads(call["arguments"])
            value = registry.execute("get_item", arguments, "probe")
            results["one_tool"]["pass"] = arguments == {"id": "hel_stay_003"} and "name" in value
            if results["one_tool"]["pass"]:
                history.extend([call, {"type": "function_call_output", "call_id": call["call_id"], "output": json.dumps(value)}])
                follow = generate("tool_result", history)
                results["tool_result"]["pass"] = bool(follow and value["name"] in follow.text)
        except ValueError:
            pass

    history = [{"role": "system", "content": "Call exactly one tool per turn. First get_route. After its result call get_route_details with the returned ID. Do not invent IDs."},
               {"role": "user", "content": "Walk from station_helsinki_central to hel_place_001 at 2026-12-19T10:50+02:00, options null. Save the route and get its details."}]
    route = None
    for label, tool in (("route_call", "get_route"), ("details_call", "get_route_details")):
        reply = generate(label, history, [tool])
        if not reply or len(reply.output) != 1 or reply.output[0].get("name") != tool:
            break
        call = reply.output[0]
        try:
            value = registry.execute(tool, json.loads(call["arguments"]), "probe")
        except ValueError:
            break
        results[label]["result"] = value
        if "error" in value:
            break
        results[label]["pass"] = value.get("status") == "ok" and (route is None or value["route_id"] == route["route_id"])
        route = value
        history.extend([call, {"type": "function_call_output", "call_id": call["call_id"], "output": json.dumps(value)}])

    if route and results.get("details_call", {}).get("pass"):
        keys = ("id", "type", "reference_id", "label", "start_at", "end_at", "origin_id", "destination_id", "mode")
        event_schema = shape({**{k: string for k in keys}, "day": integer, "quantity": integer})
        reference = "Create one PlanEvent transfer for day 1 and quantity 2 with this actual route: " + json.dumps({
            k: route[k] for k in ("route_id", "origin_id", "destination_id", "requested_mode", "departure_datetime", "arrival_datetime")})
        for label in ("plan_event", "validation_repair"):
            if label == "validation_repair":
                try:
                    draft = json.loads(results["plan_event"]["text"]) | {"mode": "pedestrian"}
                except (ValueError, KeyError, TypeError):
                    break
                try:
                    parse_event(draft, "$probe")
                except ValueError as exc:
                    reference += f"\nCorrect this deliberately malformed test draft {json.dumps(draft)}. Validator: {exc}"
            response = ask(label, reference, event_schema)
            try:
                item = parse_event(json.loads(response.text), "$probe") if response else None
                results[label]["pass"] = bool(item and item.reference_id == route["route_id"] and item.quantity == 2 and
                    item.start_at.isoformat() == route["departure_datetime"] and item.end_at.isoformat() == route["arrival_datetime"] and
                    (item.origin_id, item.destination_id, item.mode) == (route["origin_id"], route["destination_id"], "walk"))
            except (ValueError, TypeError, AttributeError):
                pass
        from src.checks.dynamic_routes import validate_city_fragment
        visit_schema = shape({**{k: string for k in ("id", "type", "reference_id", "label", "start_at", "end_at")},
                              "day": integer, "quantity": integer})
        # A paid visit with unknown ticket-fee provenance may be incomplete but must have no hard violations.
        if results.get("validation_repair", {}).get("pass"):
            saved_transfer = json.loads(results["validation_repair"]["text"])
            reply = ask("small_plan", "Return a JSON object with a visit at Ateneum hel_place_001 on day 1 for two adults, "
                        "19 December 2026 from 11:00 to 12:30 local +02:00, after this transfer: " + json.dumps(saved_transfer),
                        shape({"visit": visit_schema}))
            try:
                items = [saved_transfer, json.loads(reply.text)["visit"]]
                check = validate_city_fragment(dataset.catalogs, request, evidence, route["origin_id"], items)
                results["small_plan"].update(result=check, **{"pass": not check["violations"]})
            except (ValueError, AttributeError, KeyError) as exc:
                results["small_plan"]["error"] = str(exc)
    write_json(args.output / "summary.json", {"model": client.model, "digest": client.model_digest,
               "checks": results, "resources": runtime.summary()})
    print(json.dumps({name: row["pass"] for name, row in results.items()}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
