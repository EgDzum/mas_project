"""Preflight by default. Explicit authorization enables probes and a single Fixed Workflow run."""

import argparse
from decimal import Decimal
import importlib.util
import json
import os
from pathlib import Path
import re
from tempfile import TemporaryDirectory
from urllib.request import urlopen

from _bootstrap import ROOT
from src.architectures.decision_checks import DecisionChecks
from src.architectures.decisions import (WorkflowState, DECISION_SCHEMAS, joint_submission_schema,
                                         schema_issues, submission_schema)
from src.batch import verify_run
from src.contracts import digest, jsonable, read_json, write_json
from src.experiments import load_config, validate_pricing, version_hash
from src.helsinki_runs import load_pilot_case, persist_helsinki_run, replay_helsinki_run
from src.llm import APIUnavailable, OpenAIClient, load_tokenizer, validate_strict_schema
from src.routing.client import meter_routing
from src.routing.evidence import open_routing
from src.routing.models import RoutingMode
from src.runtime import Limits, LimitExceeded, Runtime
from src.selection import public_weights
from src.tools import ToolRegistry


CONFIG = ROOT / "configs/helsinki.openrouter.toml"
MODEL = "openai/gpt-4.1"
FULL_RUN_COST_CAP_USD = 0.30
TYPED_REUSE_COST_CAP_USD = 0.19
METADATA_URL = "https://openrouter.ai/api/v1/models/openai/gpt-4.1/endpoints"
REQUIRED_PARAMETERS = {"max_tokens", "temperature", "tools", "tool_choice", "response_format", "structured_outputs"}


def public_endpoint(config, pricing, metadata):
    data = metadata["data"]
    if data["id"] != MODEL:
        raise ValueError("Unexpected public model ID")
    candidates = [row for row in data["endpoints"] if row["tag"] == "openai" and row["status"] == 0]
    endpoint = next((row for row in candidates if REQUIRED_PARAMETERS <= set(row["supported_parameters"])
                     and row.get("supports_tool_choice", {}).get("function") is True), None)
    if endpoint is None:
        raise ValueError("No compatible active OpenAI upstream in public metadata")
    llm = config["llm"]
    if (endpoint["context_length"], endpoint["max_completion_tokens"]) != (
            llm["context_window"], llm["max_completion_tokens"]):
        raise ValueError("Upstream limits changed since the profile was prepared")
    actual_rates = [Decimal(endpoint["pricing"][name]) * 1000000
                    for name in ("prompt", "input_cache_read", "completion")]
    recorded_rates = [Decimal(str(pricing[name]))
                      for name in ("input_per_million", "cached_input_per_million", "output_per_million")]
    if actual_rates != recorded_rates or pricing.get("upstream") != "openai":
        raise ValueError("Upstream pricing differs from the verified profile")
    return endpoint


def open_local(config, dataset, store_path):
    return open_routing(dataset, ROOT / config["graph_manifest"], store_path, access_path=ROOT / config["routing_access"])


def check_profile(config):
    expected = {"architecture": "workflow", "scenario": "helsinki_smoke_01",
                "diagnostic_profile": "public_preferences", "snapshot_feasibility_policy": "helsinki_snapshot_v1",
                "alternative_limit": 1}
    llm = config["llm"]
    contract = config.get("workflow_contract")
    if contract in {"sequential_pool", "sequential_pool_v2"}:
        from src.architectures.sequential_pool import BranchLimits, Recovery, schema, STAGES
        if contract == "sequential_pool_v2":
            Recovery(**config["recovery"])
        expected.update(alternative_limit=10, diagnostic_profile="development_v2", cases="data/helsinki/pool_cases.json")
        for stage in STAGES:
            validate_strict_schema(schema(stage, BranchLimits(**config["branching"]), content=contract == "sequential_pool_v2"))
    if (contract not in {"typed_decisions", "joint_decision", "sequential_temporal", "sequential_pool", "sequential_pool_v2"} or
            any(config.get(k) != v for k, v in expected.items()) or config.get("private_profiles") or
            llm.get("model") != MODEL or llm.get("base_url") != "https://openrouter.ai/api/v1" or
            llm.get("transport") != "chat_completions" or llm.get("provider") != "openrouter" or
            llm.get("api_key_env") != "OPENROUTER_API_KEY" or not llm.get("diagnostic_wire_checks") or
            llm.get("generation") != {"temperature": 0.0} or llm.get("max_attempts") != 1 or
            llm.get("provider_routing") != {"order": ["openai"], "only": ["openai"],
                                           "require_parameters": True, "allow_fallbacks": False}):
        raise ValueError("Unexpected diagnostic workflow, model or routing configuration")
    for key, ceiling in (("limits", FULL_RUN_COST_CAP_USD), ("probe_limits", 0.05)):
        limits = Limits(**config[key])
        if limits.cost_usd is None or limits.cost_usd > ceiling:
            raise ValueError(f"{key} must have a monetary cap of at most ${ceiling:g}")


def preflight(config):
    check_profile(config)
    pricing = validate_pricing(config, read_json(ROOT / config["pricing"]))
    with urlopen(METADATA_URL, timeout=15) as response:
        endpoint = public_endpoint(config, pricing, json.load(response))
    dataset, request = load_pilot_case(config, config["scenario"])
    graph = dataset.manifest["routing"]
    scratch = ROOT / "infrastructure/valhalla/.local"
    with TemporaryDirectory(prefix="task11-", dir=scratch) as directory:
        routing, evidence = open_local(config, dataset, Path(directory) / "routes.sqlite")
        with meter_routing(Runtime("task11-route-check", limits=Limits(valhalla_http_attempts=1))):
            provenance = routing._provenance(RoutingMode.MULTIMODAL)
        evidence.check_provenance(provenance)
        if evidence.store.ids() or not all(day in routing.dataset.imported_service_dates
                                           for day in (request.start_date, request.end_date)):
            raise ValueError("Initial RouteStore or imported service dates differ from the diagnostic contract")
        registry = ToolRegistry(dataset.catalogs, request, Runtime("task11-schema"), routing=routing, route_evidence=evidence)
        for definition in registry.definitions:
            validate_strict_schema(definition["parameters"])
    for stage in DECISION_SCHEMAS:
        validate_strict_schema(submission_schema(stage))
    if config["workflow_contract"] == "joint_decision":
        validate_strict_schema(joint_submission_schema())
    if config["workflow_contract"] == "sequential_temporal":
        from src.architectures.sequential import SCHEMAS
        for schema in SCHEMAS.values():
            validate_strict_schema(schema)
    encoder = load_tokenizer(config["llm"].get("tokenizer"))
    return dataset, request, pricing, {
        "mode": "preflight_no_generation", "code_hash": version_hash(),
        "model": MODEL, "upstream": endpoint["provider_name"], "limits": config["limits"],
        "context_window": endpoint["context_length"], "maximum_output": endpoint["max_completion_tokens"],
        "rates": pricing, "key_present": bool(os.environ.get("OPENROUTER_API_KEY")),
        "sdk_installed": importlib.util.find_spec("openai") is not None, "tokenizer": encoder.name if encoder else "UTF-8 fallback",
        "snapshot_id": request.snapshot_id, "snapshot_hash": digest(dataset.catalogs), "graph": graph,
        "empty_route_store": True,
    }


def parse_probe(reply, stage):
    if any(item.get("type") == "function_call" for item in reply.output):
        raise APIUnavailable("Submission probe unexpectedly returned a tool call")
    raw = json.loads(reply.text)
    if schema_issues(stage, raw, submission_schema(stage)) or raw["status"] != "completed" or raw["decision"] is None:
        raise APIUnavailable(f"{stage} probe did not satisfy its structured schema")
    return raw["decision"]


def run_probes(client, registry):
    runtime, request = registry.runtime, registry.request
    runtime.event("probe", "stage", stage="A_transport_tools")
    tools = [item for item in registry.definitions if item["name"] == "search_transport"]
    messages = [{"role": "system", "content": "Call search_transport twice in this turn, once for outbound and once for return. Use limit 2 and offset 0. Do not select any offers yet."},
                {"role": "user", "content": f"Find offers for {request.origin_city} to {request.destination_city} on {request.start_date} and return on {request.end_date}."}]
    reply = client.generate(messages, tools, runtime, "probe")
    calls = [item for item in reply.output if item.get("type") == "function_call"]
    if len(calls) != 2 or any(item["name"] != "search_transport" for item in calls):
        raise APIUnavailable("Probe A requires two search_transport calls for the two directions")
    directions, evidence_ids = set(), set()
    messages.extend(calls)
    for call in calls:
        args = json.loads(call["arguments"])
        page = registry.execute("search_transport", args, "probe", model_page=True)
        if not page.get("items"):
            raise APIUnavailable("Probe A returned no transport evidence")
        directions.update(item["direction"] for item in page["items"])
        evidence_ids.update(item["id"] for item in page["items"])
        messages.append({"type": "function_call_output", "call_id": call["call_id"],
                         "output": json.dumps(jsonable(registry.search_view(call["name"], page)), ensure_ascii=False)})
    if directions != {"outbound", "return"}:
        raise APIUnavailable("Probe A did not collect both directions")
    runtime.event("probe", "probe_passed", probe="A")
    runtime.event("probe", "stage", stage="B_transport_submission")
    messages.append({"role": "user", "content": "From those results return a completed TransportDecision with a compatible pair."})
    choice = parse_probe(client.generate(messages, [], runtime, "probe", submission_schema("transport")), "transport")
    _, issues = DecisionChecks(WorkflowState(request, 1), registry).validate("transport", choice)
    if issues or not set(choice.values()) <= evidence_ids:
        raise APIUnavailable("Probe B did not produce an applicable pair from the tool results")
    runtime.event("probe", "probe_passed", probe="B", decision=choice)
    runtime.event("probe", "stage", stage="C_itinerary_schema")
    messages = [{"role": "system", "content": "Test the nested ItineraryDecision serialization only. Return a completed envelope with an events array containing an outbound and a return placeholder. Use null for all other event fields. This is a schema probe, not a plan."}]
    draft = parse_probe(client.generate(messages, [], runtime, "probe", submission_schema("itinerary")), "itinerary")
    if [event["kind"] for event in draft["events"]] != ["outbound", "return"]:
        raise APIUnavailable("Probe C did not return the requested nested example")
    runtime.event("probe", "probe_passed", probe="C")


def _check_run_id(run_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        raise ValueError("Run ID must contain only letters, digits, underscores or hyphens")


def _reuse_probes(config, request, readiness, source_id):
    _check_run_id(source_id)
    source = ROOT / config["runs_dir"] / source_id
    log = source / "probes.jsonl"
    if not verify_run(source / "full"):
        raise ValueError("Probe source needs a sealed full run")
    manifest = read_json(source / "full/manifest.json")
    model = manifest["model"]
    if (manifest["mode"] != "real" or manifest["scenario_id"] != request.id
            or manifest["snapshot_hash"] != readiness["snapshot_hash"]
            or any(model.get(key) != config["llm"].get(key)
                   for key in ("model", "upstream_model", "provider", "transport", "provider_routing", "generation"))):
        raise ValueError("Prior probes are incompatible with this scenario or provider")
    rows = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    replies = [row for row in rows if row["kind"] == "llm_response"]
    if ([row["probe"] for row in rows if row["kind"] == "probe_passed"] != ["A", "B", "C"]
            or len(replies) != 3 or any(row["provider_upstream"].casefold() != "openai"
                                       or row["model"] not in {MODEL, model["upstream_model"]} for row in replies)):
        raise ValueError("Prior probes must contain three successful responses from the pinned upstream")
    return {"source_run_id": source_id, "source_probe_log_hash": digest(log.read_bytes().hex()),
            "probes": ["A", "B", "C"], "new_llm_calls": 0, "new_cost_usd": 0}


def _apply_cost_cap(config, run_id, reuse_probes_from, cost_usd):
    followup = config.get("workflow_contract") in {"joint_decision", "sequential_temporal", "sequential_pool", "sequential_pool_v2"}
    cap = FULL_RUN_COST_CAP_USD if followup else TYPED_REUSE_COST_CAP_USD
    if reuse_probes_from is None:
        if followup:
            raise ValueError(f"Follow-up runs need prior probes and an explicit cost cap of at most ${cap:.2f}")
        if cost_usd is not None:
            raise ValueError("The reduced cost cap is available together with --reuse-probes-from")
        return config
    if not run_id or cost_usd is None or not 0 < cost_usd <= cap:
        raise ValueError(f"Reusing probes needs a new run ID and a cost cap of at most ${cap:.2f}")
    _check_run_id(run_id)
    return {**config, "limits": {**config["limits"], "cost_usd": min(cost_usd, config["limits"]["cost_usd"])}}


def authorized_run(config, dataset, request, pricing, readiness, *, run_id=None, reuse_probes_from=None, cost_usd=None):
    if run_id is not None:
        _check_run_id(run_id)
    check_profile(config)
    config = _apply_cost_cap(config, run_id, reuse_probes_from, cost_usd)
    if reuse_probes_from is not None:
        prior = _reuse_probes(config, request, readiness, reuse_probes_from)
        readiness = {**readiness, "limits": config["limits"], "reused_probes": prior}
    else:
        prior = None
    client = OpenAIClient(config["llm"], allow_api=True)
    root = ROOT / config["runs_dir"] / (run_id or request.id)
    root.mkdir(parents=True, exist_ok=False)
    write_json(root / "preflight.json", readiness)
    if prior is not None:
        write_json(root / "reused_probes.json", prior)
    else:
        _run_new_probes(config, client, dataset, request, pricing, root)
    profile = {"weights": public_weights(request, {}), "answers": {}}
    if config["workflow_contract"] in {"sequential_pool", "sequential_pool_v2"}:
        from src.profiles_v2 import development_profile
        profile = development_profile()
    target = root / "full"
    result = persist_helsinki_run(target, config, "workflow", request.id, client, profile, pricing=pricing, run_id=run_id)
    previous = read_json(target / "evaluation.json")
    replay = replay_helsinki_run(target, config, profile) if config["workflow_contract"] in {"sequential_pool", "sequential_pool_v2"} else replay_helsinki_run(target, config)
    if replay != previous:
        raise ValueError("Independent replay differs from saved evaluation")
    write_json(root / "replay_evaluation.json", replay)
    return result


def _run_new_probes(config, client, dataset, request, pricing, root):
    runtime = Runtime("openrouter-probes", root / "probes.jsonl", Limits(**config["probe_limits"]), pricing)
    try:
        _, evidence = open_local(config, dataset, root / "probe_routes.sqlite")
        registry = ToolRegistry(dataset.catalogs, request, runtime, alternative_limit=1, route_evidence=evidence,
                                snapshot_policy=config["snapshot_feasibility_policy"])
        run_probes(client, registry)
    except Exception as exc:
        runtime.event("probe", "probe_stop", reason=type(exc).__name__)
        sdk_error = getattr(getattr(client, "sdk", None), "OpenAIError", ())
        if isinstance(exc, sdk_error):
            raise APIUnavailable(f"OpenRouter probe stopped with {type(exc).__name__}") from None
        raise
    finally:
        write_json(root / "probe_resources.json", runtime.summary())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, default=CONFIG, help="Diagnostic profile")
    parser.add_argument("--allow-api", action="store_true", help="Authorize billed probes and one full run")
    parser.add_argument("--run-id", help="New directory and full-run identifier for an approved separate attempt")
    parser.add_argument("--reuse-probes-from", metavar="RUN_ID", help="Reuse successful probes for the pinned upstream")
    parser.add_argument("--cost-usd", type=float, help="Explicit ceiling for a run reusing probes")
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        if args.allow_api or args.reuse_probes_from is not None or args.cost_usd is not None:
            check_profile(config)
            config = _apply_cost_cap(config, args.run_id, args.reuse_probes_from, args.cost_usd)
        dataset, request, pricing, readiness = preflight(config)
        print(json.dumps(readiness, ensure_ascii=False, indent=2))
        if args.allow_api:
            result = authorized_run(config, dataset, request, pricing, readiness, run_id=args.run_id,
                                    reuse_probes_from=args.reuse_probes_from, cost_usd=args.cost_usd)
            print(json.dumps({"status": result["status"], "snapshot_plans": len(result["snapshot_plans"]),
                              "resources": result["resources"]}, ensure_ascii=False))
            return 0 if result["snapshot_plans"] else 1
        return 0
    except (ValueError, KeyError, OSError, APIUnavailable, LimitExceeded) as exc:
        parser.exit(2, f"OpenRouter diagnostic stopped: {exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())

