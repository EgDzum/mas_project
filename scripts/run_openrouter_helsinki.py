"""Free preflight by default. GPT-5.4 and DeepSeek probes and planning require separate invocations."""

import argparse
from hashlib import sha256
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
from src.experiment_contract import FLASH, DSV4, GPT54, BASELINE_OUTPUT_TOKENS, COMMON_LIMITS, FLASH_LIMITS, expected_profile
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
PROBE_LOW = "helsinki_smoke_01-dsv4-low-probes-01"
PROBE_DS = "helsinki_smoke_01-dsv4-probes-04"
PROBE54 = "helsinki_smoke_01-task32-gpt54-probes-01"
RUN54 = "helsinki_smoke_01-task32-gpt54-01"
POOL54 = "helsinki_smoke_01-task33-pool-gpt54-01"
RUN54_27K = "helsinki_smoke_01-task34-single-gpt54-01"
MAS54 = "helsinki_smoke_01-task36-mas-gpt54-01"
BOARD54 = "helsinki_smoke_01-task38-blackboard-gpt54-01"
BOARD40_RETRY = "helsinki_smoke_01-task40-blackboard-gpt54-40k-02"
BOARD41_RETRY = "helsinki_smoke_01-task41-blackboard-gpt54-40k-03"
BOARD42_RETRY = "helsinki_smoke_01-task42-blackboard-gpt54-40k-04"
RUNS_40K = {role: f"helsinki_smoke_01-task39-{label}-gpt54-40k-01"
            for role, label in (("workflow", "pool"), ("single_agent", "single"),
                                ("mas", "mas"), ("blackboard", "blackboard"))}
MAS54_V2 = "helsinki_smoke_01-task37-mas-gpt54-02"
POOL54_OUTPUT_DIAGNOSTIC = "helsinki_smoke_01-task33-pool-gpt54-02"


def public_endpoint(config, pricing, metadata):
    data = metadata["data"]
    model = config["llm"]["model"]
    if data["id"] != model:
        raise ValueError("Unexpected public model ID")
    required = REQUIRED_PARAMETERS
    if model == GPT54:
        required = (required - {"temperature"}) | {"reasoning"}
    deepseek = model in {DSV4, FLASH}
    tag = "relace/prime" if model == FLASH else "baidu/fp8" if deepseek else "openai"
    # Chat payload omits tool_choice, so the actual contract uses auto.
    if deepseek:
        required = (required - {"temperature"}) | {"reasoning"}
    candidates = [row for row in data["endpoints"] if row["tag"] == tag and row["status"] == 0]
    endpoint = next((row for row in candidates if required <= set(row["supported_parameters"])
                     and row.get("supports_tool_choice", {}).get("auto" if deepseek else "function") is True), None)
    if endpoint is None:
        raise ValueError(f"No compatible active {tag} upstream in public metadata")
    if deepseek:
        rates = endpoint["pricing"]
        provider, tier, precision = ("Relace", "priority", "fp4") if model == FLASH else ("Baidu", None, "fp8")
        if (endpoint["provider_name"] != provider or endpoint["name"] != provider+" | "+config["llm"]["upstream_model"]
                or endpoint.get("service_tier") != tier or endpoint["quantization"] != precision
                or (endpoint.get("max_prompt_tokens") or endpoint["context_length"]) < config["limits"]["input_tokens"]
                or rates.get("overrides") or any(Decimal(str(v)) for k, v in rates.items()
                    if k not in {"prompt", "completion", "input_cache_read", "discount"})):
            raise ValueError("Changed DeepSeek endpoint or fees")
    llm = config["llm"]
    if model == GPT54:
        rates = endpoint["pricing"]
        if (endpoint["provider_name"] != "OpenAI" or endpoint["name"] != "OpenAI | openai/gpt-5.4-20260305"
                or endpoint.get("service_tier") or endpoint["max_prompt_tokens"] < config["limits"]["input_tokens"]
                or any(Decimal(str(rates.get(k, 0))) for k in ("request", "internal_reasoning", "reasoning"))
                or any(t["min_prompt_tokens"] <= config["limits"]["input_tokens"] for t in rates.get("overrides", []))):
            raise ValueError("Changed OpenAI endpoint, tier or additional fees")
    if (endpoint["context_length"], endpoint["max_completion_tokens"]) != (
            llm["context_window"], llm["max_completion_tokens"]):
        raise ValueError("Upstream limits changed since the profile was prepared")
    actual_rates = [Decimal(endpoint["pricing"][name]) * 1000000
                    for name in ("prompt", "input_cache_read", "completion")]
    recorded_rates = [Decimal(str(pricing[name]))
                      for name in ("input_per_million", "cached_input_per_million", "output_per_million")]
    if actual_rates != recorded_rates or pricing.get("upstream") != tag:
        raise ValueError("Upstream pricing differs from the verified profile")
    return endpoint


def open_local(config, dataset, store_path):
    return open_routing(dataset, ROOT / config["graph_manifest"], store_path, access_path=ROOT / config["routing_access"])


def check_profile(config):
    expected = {"architecture": "workflow", "scenario": "helsinki_smoke_01",
                "diagnostic_profile": "public_preferences", "snapshot_feasibility_policy": (
                    "helsinki_snapshot_v2" if config.get("execution") == "flash_common_v2" else "helsinki_snapshot_v1"),
                "alternative_limit": 1}
    llm = config["llm"]
    contract = config.get("workflow_contract")
    modern = llm["model"] in {GPT54, DSV4, FLASH}
    tag = "relace/prime" if llm["model"] == FLASH else "baidu/fp8" if llm["model"] == DSV4 else "openai"
    if modern and contract != "planning_v1":
        from src.experiment_contract import settings
        settings(config, "workflow")
    if contract == "planning_v1":
        from src.experiment_contract import settings
        architecture = "mas" if config.get("implementation_version") in {"simple_mas_v1", "simple_mas_v2"} else "single_agent"
        if config.get("implementation_version") == "blackboard_v1":
            architecture = "blackboard"
        settings(config, architecture)
        expected.update(architecture=architecture, alternative_limit=10, diagnostic_profile="development_v2")
    if contract in {"sequential_pool", "sequential_pool_v2"}:
        from src.architectures.sequential_pool import BranchLimits, Recovery, schema, STAGES
        if contract == "sequential_pool_v2":
            Recovery(**config["recovery"])
        expected.update(alternative_limit=10, diagnostic_profile="development_v2", cases="data/helsinki/pool_cases.json")
        for stage in STAGES:
            validate_strict_schema(schema(stage, BranchLimits(**config["branching"]), content=contract == "sequential_pool_v2"))
    if (contract not in {"typed_decisions", "joint_decision", "sequential_temporal", "sequential_pool", "sequential_pool_v2", "planning_v1"} or
            any(config.get(k) != v for k, v in expected.items()) or config.get("private_profiles") or
            llm.get("model") not in {MODEL, GPT54, DSV4, FLASH} or llm.get("base_url") != "https://openrouter.ai/api/v1" or
            llm.get("transport") != "chat_completions" or llm.get("provider") != "openrouter" or
            llm.get("api_key_env") != "OPENROUTER_API_KEY" or not llm.get("diagnostic_wire_checks") or
            (not modern and llm.get("generation") != {"temperature": 0.0}) or llm.get("max_attempts") != 1 or
            llm.get("provider_routing") != {"order": [tag], "only": [tag],
                                           "require_parameters": True, "allow_fallbacks": False}):
        raise ValueError("Unexpected diagnostic workflow, model or routing configuration")
    full_cap = .60 if modern else FULL_RUN_COST_CAP_USD
    if modern and config["limits"] in (COMMON_LIMITS, FLASH_LIMITS):
        full_cap = COMMON_LIMITS["cost_usd"]
    for key, ceiling in (("limits", full_cap), ("probe_limits", .10 if modern else .05)):
        limits = Limits(**config[key])
        if limits.cost_usd is None or limits.cost_usd > ceiling:
            raise ValueError(f"{key} must have a monetary cap of at most ${ceiling:g}")


def deepseek_interface(config, tools):
    from src.event_contract import GUIDE, SINGLE
    implementation = config["implementation_version"]
    interface = dict(tools_hash=digest(tools))
    if config["architecture"] == "workflow":
        from src.architectures.sequential import GOALS
        from src.architectures.sequential_pool import BranchLimits, STAGES, schema, refinement_schema
        limits = BranchLimits(**config["branching"])
        schemas = {stage: schema(stage, limits, content=True, flat_events=True) for stage in STAGES}
        schemas["revision"] = refinement_schema(["parent"])
        for value in schemas.values():
            validate_strict_schema(value)
        interface.update(goals_hash=digest([GOALS, GUIDE]), stage_schemas_hash=digest(schemas))
    elif config["architecture"] == "single_agent":
        from src.architectures.single_agent_v4 import Progress
        interface["prompt_hash"] = digest((ROOT / "prompts" / Progress.prompt).read_text(encoding="utf-8")+SINGLE)
    else:
        if config["architecture"] == "blackboard":
            from src.architectures.blackboard import prompt
        else:
            from src.architectures.simple_mas import prompt
        from src.architectures.simple_mas import specialized
        interface["prompt_hash"] = digest({role: specialized(role, prompt(role, implementation)) for role in tools})
    return interface


def check_deepseek_control(config, dataset, request, profile, tools):
    """Keep the original study inputs while pinning each TASK_45 interface separately."""
    baseline = read_json(ROOT / "configs/control.openrouter-dsv4-task45.json")
    implementation = config["implementation_version"]
    inputs = dict(request_hash=digest(request), profile_hash=digest(profile),
                  snapshot_hash=digest(dataset.catalogs), snapshot_manifest_hash=digest(dataset.manifest),
                  graph_hash=digest(dataset.manifest["routing"]),
                  routing_access_hash=digest(read_json(ROOT / config["routing_access"])))
    interface = deepseek_interface(config, tools)
    if config.get("execution") == "flash_common_v2" and config["architecture"] in {"mas", "blackboard"}:
        baseline["interfaces"][implementation]["tools_hash"] = read_json(
            ROOT / "configs/control.flash-v2.json")[implementation]
    for expected, actual in ((baseline["inputs"], inputs), (baseline["interfaces"][implementation], interface)):
        changed = sorted(k for k in expected.keys() | actual.keys() if expected.get(k) != actual.get(k))
        if changed:
            raise ValueError(f"DeepSeek TASK_45 {implementation} control mismatch: {', '.join(changed)}")


def preflight(config):
    check_profile(config)
    pricing = validate_pricing(config, read_json(ROOT / config["pricing"]))
    model = config["llm"]["model"]
    with urlopen(METADATA_URL.replace(MODEL, model), timeout=15) as response:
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
        if config["workflow_contract"] == "planning_v1":
            if config["implementation_version"] in {"single_agent_v4", "simple_mas_v1", "simple_mas_v2", "blackboard_v1"}:
                from src.architectures.single_agent_v4 import definitions
            elif config["implementation_version"] == "single_agent_v3":
                from src.architectures.single_agent_v3 import definitions
            else:
                from src.architectures.single_agent_v2 import definitions
            from src.experiment_contract import PlanningLimits
            from src.profiles_v2 import AtomicSimulator, development_profile
            from src.temporal import ScheduleQuality
            profile = development_profile()
            runtime = Runtime("single-schema", limits=Limits(**config["limits"]), pricing=pricing)
            runtime.intent_submission = config["implementation_version"] in {"single_agent_v4", "simple_mas_v1", "simple_mas_v2", "blackboard_v1"}
            runtime.branch_limits = PlanningLimits(**config["branching"])
            runtime.schedule_quality = ScheduleQuality(**config["schedule_quality"])
            registry = ToolRegistry(dataset.catalogs, request, runtime, AtomicSimulator(profile),
                                    routing=routing, route_evidence=evidence, workflow_contract="planning_v1",
                                    snapshot_policy=config["snapshot_feasibility_policy"])
            schemas = definitions(registry)
            if model == GPT54:
                baseline = read_json(ROOT / "docs/baseline_single_agent_v4_gpt41.json")
                if (digest(schemas) != baseline["tools_hash"] or digest(graph) != baseline["graph_hash"]
                        or digest(profile) != baseline["control"]["profile_hash"]
                        or digest(request) != baseline["control"]["request_hash"]
                        or digest(dataset.catalogs) != baseline["control"]["snapshot_hash"]
                        or digest((ROOT/"prompts/single_agent_v4.txt").read_text(encoding="utf-8")) != baseline["prompt_hash"]):
                    raise ValueError("GPT-4.1 control inputs changed")
            if config["architecture"] in {"mas", "blackboard"}:
                if config["architecture"] == "blackboard":
                    from src.architectures.blackboard import role_tools, prompt
                else:
                    from src.architectures.simple_mas import role_tools, prompt
                if model not in {DSV4, FLASH}:
                    baseline = read_json(ROOT/"docs/baselines_gpt54_27k.json")
                    reference = read_json(ROOT/"docs/baseline_single_agent_v4.json")["reference_manifest"]
                    if (config["limits"] not in (baseline["limits"], COMMON_LIMITS) or digest(profile) != reference["profile_hash"]
                            or digest(read_json(ROOT/config["routing_access"])) != reference["routing_access_hash"]):
                        raise ValueError("Different MAS experimental inputs")
                roles = role_tools(registry)
                for role in roles:
                    if not prompt(role, config["implementation_version"]).strip():
                        raise ValueError("Missing role instructions")
                schemas = [tool for group in roles.values() for tool in group]
        else:
            if model in {GPT54, DSV4, FLASH}:
                from src.profiles_v2 import AtomicSimulator, development_profile
                from src.architectures.sequential_pool import BranchLimits, Recovery
                from src.temporal import ScheduleQuality
                profile = development_profile()
                if model == GPT54:
                    reference = read_json(ROOT/"docs/baseline_single_agent_v4.json")["reference_manifest"]
                    expected_limits = dict(reference["limits"])
                    if config["limits"] == COMMON_LIMITS:
                        expected_limits = COMMON_LIMITS
                    elif config["limits"]["output_tokens"] == BASELINE_OUTPUT_TOKENS:
                        expected_limits["output_tokens"] = BASELINE_OUTPUT_TOKENS
                    if (expected_limits != config["limits"] or reference["graph"] != graph
                            or reference["profile_hash"] != digest(profile) or reference["request_hash"] != digest(request)
                            or reference["snapshot_hash"] != digest(dataset.catalogs)
                            or reference["routing_access_hash"] != digest(read_json(ROOT/config["routing_access"]))):
                        raise ValueError("Different experimental inputs")
                runtime = Runtime("pool-schema", limits=Limits(**config["limits"]), pricing=pricing)
                runtime.branch_limits = BranchLimits(**config["branching"])
                runtime.recovery = Recovery(**config["recovery"])
                runtime.schedule_quality = ScheduleQuality(**config["schedule_quality"])
                registry = ToolRegistry(dataset.catalogs, request, runtime, AtomicSimulator(profile),
                                        routing=routing, route_evidence=evidence, workflow_contract="sequential_pool_v2",
                                        snapshot_policy=config["snapshot_feasibility_policy"])
            else:
                registry = ToolRegistry(dataset.catalogs, request, Runtime("task11-schema"), routing=routing, route_evidence=evidence)
            schemas = registry.definitions
        if model in {DSV4, FLASH}:
            check_deepseek_control(config, dataset, request, profile,
                                   roles if config["architecture"] in {"mas", "blackboard"} else schemas)
        for definition in schemas:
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
        "model": model, "upstream": endpoint["provider_name"], "limits": config["limits"],
        "generation": config["llm"]["generation"], "probe_limits": config["probe_limits"],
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


# Pin the one unsealed checkpoint audited in TASK_32.1. Never resume a
# timeout, an edited journal or a request whose provider outcome is uncertain.
CHECKPOINT = {
    "preflight.json": "56391e020b052810014bcdc8e8475c5d1081aed2821c7b232e315ee45b3951ec",
    "probes.jsonl": "451e15be502d497d1282b144732bbbdb0e713c537cdf5056852890378a4eb6e4",
    "probe_resources.json": "f2baa9dfdb5c4d6ac368a7b5ba4fbb64d5eeeeaa36486e54eb8918b7e15f717d",
}


def checkpoint(source, readiness):
    files = {name: (source/name).read_bytes() for name in CHECKPOINT}
    if any(sha256(data).hexdigest() != CHECKPOINT[name] for name, data in files.items()):
        raise ValueError("Unrecognized GPT-5.4 checkpoint")
    previous = json.loads(files["preflight.json"])
    for key in ("model", "upstream", "generation", "probe_limits", "limits", "rates", "snapshot_hash", "graph"):
        if previous[key] != readiness[key]:
            raise ValueError(f"Probe preflight mismatch: {key}")
    return files


def restore_probe(registry, files):
    """Rebuild only local tool state. No model calls, no duplicate charges."""
    events = [json.loads(line) for line in files["probes.jsonl"].splitlines()]
    saved = json.loads(files["probe_resources.json"])
    rt = registry.runtime
    rt.started -= saved.pop("seconds")
    if (saved.pop("limits") != rt.summary()["limits"] or events[-2]["kind"] != "llm_reservation_rejected"
            or events[-2]["reason"] != "token_reservation" or events[-1]["kind"] != "probe_stop"
            or [e["seq"] for e in events if e["kind"] == "llm_request"] != [1, 10]):
        raise ValueError("Expected unsent third probe")
    for event in events:
        if event["kind"] == "llm_response":
            rt.consume("llm_attempts")
            rt.counts["llm_calls"] += 1
            rt.record_usage(event["usage"])
        if event["kind"] == "tool_call":
            rt.events[:] = events[:event["seq"]-1]
            result = registry.execute(event["name"], event["arguments"], "probe")
            if result != events[len(rt.events)-1]["result"]:
                raise ValueError("Probe tool evidence changed")
    if rt.counts != saved or saved["llm_calls"] != 2 or saved["tool_attempts"] != 3:
        raise ValueError("Inconsistent probe accounting")
    rt.events[:] = events
    rt.check()
    return [*events[9]["input"], *events[10]["output"],
            dict(type="function_call_output", call_id=events[10]["output"][0]["call_id"],
                 output=json.dumps(events[15]["result"]))]


def run_planning_probes(client, registry, *, restored=None):
    """Three tool turns and a separate schema check for DeepSeek. Only public, minimal facts leave this session."""
    runtime = registry.runtime
    definitions = {t["name"]: t for t in registry.definitions}
    messages = [{"role": "user", "content":
                 "Protocol test. In one turn call read_state with version missing and independently "
                 "search_stays with filters_json '{}', offset 0, limit 1. No prose."}]
    if runtime.pricing.get("model") == DSV4:
        messages[0]["content"] = (
            'Protocol test. Emit exactly two independent tool calls in this turn. '
            'Use these exact JSON arguments including every field. No prose.\n'
            'read_state {"version":"missing"}\n'
            'search_stays {"filters_json":"{}","offset":0,"limit":1}')

    def turn(names):
        reply = client.generate(messages, [definitions[n] for n in names], runtime, "probe")
        calls = reply.output
        if (any(c.get("type") != "function_call" for c in calls)
                or sorted(c["name"] for c in calls) != sorted(names)
                or len({c["call_id"] for c in calls}) != len(names)):
            raise APIUnavailable("Unexpected probe calls")
        messages.extend(calls)
        results = {}
        validated = []
        for call in calls:
            name, args = call["name"], json.loads(call["arguments"])
            issues = schema_issues(name, args, definitions[name]["parameters"])
            if issues:
                paths = [list(issue.field) for issue in issues]
                runtime.event("probe", "probe_invalid_arguments", name=name, paths=paths)
                raise APIUnavailable(f"Invalid probe arguments for {name}: {paths}")
            validated.append((call, name, args))
        for call, name, args in validated:
            result = registry.execute(name, args, "probe")
            if name == "search_stays":
                if len(result.get("items", [])) != 1:
                    raise APIUnavailable("Expected one public offer")
                result = {"offer_id": result["items"][0]["id"]}
            results[name] = result
            messages.append(dict(type="function_call_output", call_id=call["call_id"], output=json.dumps(result)))
        return results

    if restored is not None:
        messages = restored
    else:
        results = turn(["read_state", "search_stays"])
        if results["read_state"].get("message") != "unknown_version":
            raise APIUnavailable("Expected unknown_version diagnostic")
        messages.append({"role": "user", "content":
                         "Use the diagnostic to avoid the missing version. Call submit_intent from root, "
                         "only the returned stay offer for one room, transport and program null, scope none."})
        published = turn(["submit_intent"])["submit_intent"]
        if (published.get("status") != "published" or published.get("parent") != "root"
                or registry.planning.history[-1]["change"] != dict(parent="root", scope="none", program=None,
                    transport=None, stay=dict(rooms=1, **results["search_stays"]))):
            raise APIUnavailable("Expected precise stay-only submission")
    messages.append({"role": "user", "content": "End this protocol test with finish_search."})
    if not turn(["finish_search"])["finish_search"].get("finished"):
        raise APIUnavailable("Missing probe termination")
    runtime.check()
    if registry.runtime.pricing.get("model") == DSV4:
        schema = {"type": "object", "properties": {"status": {"type": "string", "enum": ["ready"]}},
                  "required": ["status"], "additionalProperties": False}
        reply = client.generate([dict(role="user", content='Return JSON with status "ready".')],
                                [], runtime, "probe", schema=schema)
        if json.loads(reply.text) != {"status": "ready"}:
            raise APIUnavailable("Invalid structured response")
        runtime.check()
    runtime.event("probe", "probe_passed", probe="ABCDEFG")


def probe_proof(config, readiness, log):
    events = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines()]
    replies = [e for e in events if e["kind"] == "llm_response"]
    requests = [e["payload"] for e in events if e["kind"] == "llm_request"]
    model = config["llm"]["model"]
    count = 4 if model == DSV4 else 3
    if model == DSV4:
        if (not requests or requests[-1].get("response_format", {}).get("type") != "json_schema"
                or not replies or json.loads(replies[-1]["raw"]["choices"][0]["message"]["content"]) != {"status": "ready"}):
            raise ValueError("Missing DeepSeek structured probe")
    if (not events or events[-1].get("probe") != "ABCDEFG" or events[-1]["kind"] != "probe_passed"
            or len(requests) != count or len(replies) != count or any(r["model"] not in (model, config["llm"]["upstream_model"])
                                       or r["provider_upstream"].lower() != ("baidu" if model == DSV4 else "openai") for r in replies)):
        raise ValueError("Incomplete model probes")
    preserved = 0
    for reply, following in zip(replies[:2], requests[1:3], strict=True):
        message = reply["raw"]["choices"][0]["message"]
        sent = [m for m in following["messages"] if m["role"] == "assistant"][-1]
        for key in ("reasoning_details", "reasoning"):
            if message.get(key) is not None:
                if message[key] != sent.get(key):
                    raise ValueError("Missing or modified reasoning context")
                preserved += 1
    return dict(model=model, config_hash=digest(config), code_hash=readiness["code_hash"],
                preserved_fields=preserved, reasoning_breakdown=all(r["usage"]["reasoning_tokens"] is not None for r in replies),
                snapshot_hash=readiness["snapshot_hash"], source_probe_log_hash=digest(log.read_bytes().hex()))


def probes_only(config, dataset, request, pricing, readiness, *, resume=False):
    from src.experiment_contract import PlanningLimits
    from src.profiles_v2 import AtomicSimulator, development_profile
    from src.temporal import ScheduleQuality
    check_profile(config)
    deepseek = config["llm"]["model"] == DSV4
    if deepseek and resume:
        raise ValueError("No sealed DeepSeek checkpoint")
    if config["llm"]["model"] not in {GPT54, DSV4} or config["architecture"] != "single_agent":
        raise ValueError("Expected single-agent model probe profile")
    probe_id = PROBE_LOW if config.get("execution") else PROBE_DS if deepseek else PROBE54
    root = ROOT/config["runs_dir"]/probe_id
    files = None
    if resume:
        if (root/"passed.json").exists():
            raise ValueError("Probes already completed")
        files = checkpoint(root, readiness)
        root = root/"resume-03"
    client = OpenAIClient(config["llm"], allow_api=True)
    root.mkdir(parents=True, exist_ok=False)
    write_json(root/"preflight.json", readiness)
    log = root/"probes.jsonl"
    runtime = Runtime(probe_id, None if resume else log, Limits(**config["probe_limits"]), pricing)
    runtime.intent_submission = True
    runtime.branch_limits = PlanningLimits(**config["branching"])
    runtime.schedule_quality = ScheduleQuality(**config["schedule_quality"])
    routing, evidence = open_local(config, dataset, root/"routes.sqlite")
    registry = ToolRegistry(dataset.catalogs, request, runtime, AtomicSimulator(development_profile()),
                            routing=routing, route_evidence=evidence, workflow_contract="planning_v1",
                            snapshot_policy=config["snapshot_feasibility_policy"])
    restored = None
    if resume:
        restored = restore_probe(registry, files)
        log.write_bytes(files["probes.jsonl"])
        runtime.path = log
        runtime.event("probe", "resumed", checkpoint=CHECKPOINT, next_call=3)
    try:
        run_planning_probes(client, registry, restored=restored)
    except Exception as exc:
        runtime.event("probe", "probe_stop", reason=type(exc).__name__)
        raise APIUnavailable(f"{config['llm']['model']} probe failed ({type(exc).__name__}). Check probes.jsonl") from None
    finally:
        write_json(root/"probe_resources.json", runtime.summary())
    write_json(root/"passed.json", probe_proof(config, readiness, log))
    return runtime.summary()


def _check_run_id(run_id):
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        raise ValueError("Run ID must contain only letters, digits, underscores or hyphens")


def _reuse_probes(config, request, readiness, source_id):
    _check_run_id(source_id)
    source = ROOT / config["runs_dir"] / source_id
    if config["llm"]["model"] == FLASH:
        from hashlib import sha256
        from src.llm import Reply
        from probe_task45 import task, prompt, check, TOOL, SCHEMA
        ds, req = load_pilot_case(config, request.id)
        rows = task(ds, req)
        hashes = []
        for channel, folder in (("tool", source), ("response_format", source/"resume-json")):
            data = (folder/"events.jsonl").read_bytes()
            hashes.append(sha256(data).hexdigest())
            events = [json.loads(line) for line in data.splitlines()]
            sent, = [e for e in events if e["kind"] == "llm_request"]
            response, = [e for e in events if e["kind"] == "llm_response"]
            raw = response["raw"]
            if (sent["input"] != prompt(rows, channel) or raw["provider"] != "Relace"
                    or raw["model"] not in (FLASH, config["llm"]["upstream_model"])
                    or sent["payload"]["provider"]["only"] != ["relace/prime"]
                    or sent["payload"]["reasoning"] != {"effort": "low"}
                    or (sent["tools"] != [TOOL] if channel == "tool" else sent["schema"] != SCHEMA)):
                raise ValueError("Incompatible Flash interface probe")
            check(Reply(output=response["output"], text=raw["choices"][0]["message"].get("content")), channel, rows)
        if hashes != ["2f8deea7580a4ab2db5c3fe10a5ad3dc5ae905a93ba5238e8b604f0e3598efcb",
                      "82eb37b6740be3cc9b5f991d91cf2ff30e51360897c75719141dfecfe43a9fcf"]:
            raise ValueError("Changed Flash probe journals")
        off = (source.parent/"flash-no-thinking-01"/"events.jsonl").read_bytes()
        sent, response, accounted = [json.loads(line) for line in off.splitlines()]
        if (sent["payload"]["reasoning"] != config["llm"]["generation"]["reasoning"]
                or sent["payload"]["provider"]["only"] != ["relace/prime"]
                or response["model"] != FLASH or response["provider_upstream"] != "Relace"
                or response["usage"]["reasoning_tokens"] != 0 or response["finish_reason"] != "stop"
                or accounted["kind"] != "llm_usage_accounted"):
            raise ValueError("Missing disabled reasoning confirmation")
        return dict(source_run_id=source_id, low_interface_probes=hashes, disabled_probe=sha256(off).hexdigest(),
                    new_llm_calls=0, new_cost_usd=0)
    log = source / "probes.jsonl"
    if config["llm"]["model"] == DSV4:
        if source_id != (PROBE_LOW if config.get("execution") else PROBE_DS):
            raise ValueError("Dedicated DeepSeek probes required")
        control = expected_profile("single_agent", "single_agent_v4", DSV4, output_tokens=40000)
        if config.get("execution"):
            from src.experiment_contract import low_profile
            low_profile(control)
        proof = probe_proof(control, readiness, log)
        previous = read_json(source/"preflight.json")
        if (proof != read_json(source/"passed.json") or any(previous[k] != readiness[k] for k in
                ("model", "upstream", "generation", "rates", "graph", "probe_limits", "limits"))):
            raise ValueError("Incompatible DeepSeek probes")
        return dict(proof, source_run_id=source_id, new_llm_calls=0, new_cost_usd=0)
    if config["llm"]["model"] == GPT54:
        if source_id != PROBE54:
            raise ValueError("Fresh GPT-5.4 probes required")
        if (source/"resume-03").exists():
            # The sealed probe used the original full-run ceiling. Probe limits
            # and all other checkpoint fields must still match exactly.
            historical = readiness
            if config["limits"] == COMMON_LIMITS:
                check_profile(config)
                historical = dict(readiness, limits=expected_profile("single_agent", "single_agent_v4", GPT54)["limits"])
            elif config["limits"]["output_tokens"] == BASELINE_OUTPUT_TOKENS:
                check_profile(config)
                historical = dict(readiness, limits=dict(readiness["limits"], output_tokens=20000))
            files = checkpoint(source, historical)
            source = source/"resume-03"
            log = source/"probes.jsonl"
            if not log.read_bytes().startswith(files["probes.jsonl"]):
                raise ValueError("Probe prefix differs from checkpoint")
        proof = read_json(source / "passed.json")
        if (config["architecture"] == "workflow" or config["limits"] == COMMON_LIMITS
                or config["limits"]["output_tokens"] == BASELINE_OUTPUT_TOKENS):
            # The sealed v4 control used this exact transport and probe journal.
            # Its configuration and code hashes belong to the historical run.
            baseline = read_json(ROOT/"docs/baseline_single_agent_v4.json")
            control = expected_profile("single_agent", "single_agent_v4", GPT54)
            if (config["llm"] != control["llm"] or config["probe_limits"] != control["probe_limits"]
                    or dict(proof, source_run_id=source_id, new_llm_calls=0, new_cost_usd=0) != baseline["probe_proof"]):
                raise ValueError("GPT-5.4 probe evidence differs from baseline")
            config = control
            readiness = dict(readiness, code_hash=baseline["reference_manifest"]["code_hash"])
        if proof != probe_proof(config, readiness, log):
            raise ValueError("Incompatible GPT-5.4 probe record")
        return dict(proof, source_run_id=source_id, new_llm_calls=0, new_cost_usd=0)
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
    if config["llm"]["model"] == FLASH:
        check_profile(config)
        targets = ({f"helsinki_smoke_01-flash-{config['architecture']}-{n:02}" for n in range(9, 100)}
                   if config["execution"] == "flash_common_v2" else {"helsinki_smoke_01-flash-single-04"})
        smaller = (config["execution"] == "flash_common_v2" and config["architecture"] == "blackboard"
                   and type(cost_usd) in (float, int) and 0 < cost_usd < .05)
        if (run_id not in targets or reuse_probes_from != "flash-probe-2f4be237b12c"
                or (cost_usd != .05 and not smaller)):
            raise ValueError("Expected designated Flash diagnostic and approved cap up to $0.05")
        return config
    if config["llm"]["model"] == DSV4:
        check_profile(config)
        targets = {f"helsinki_smoke_01-dsv4-{config['architecture']}-{n:02}" for n in (1, 2, 3)}
        probe = PROBE_DS
        if config.get("execution"):
            probe = PROBE_LOW
            targets = {f"helsinki_smoke_01-dsv4-low-{config['architecture']}-{n:02}" for n in range(1, 100)}
        if run_id not in targets or (reuse_probes_from, cost_usd) != (probe, COMMON_LIMITS["cost_usd"]):
            raise ValueError("Require designated DeepSeek run, separate probes and common cap")
        return config
    if config["llm"]["model"] == GPT54:
        if config["limits"] == COMMON_LIMITS:
            check_profile(config)
            targets = {RUNS_40K[config["architecture"]]}
            if config["architecture"] == "blackboard":
                targets.update((BOARD40_RETRY, BOARD41_RETRY, BOARD42_RETRY))
            if run_id not in targets or (reuse_probes_from, cost_usd) != (PROBE54, COMMON_LIMITS["cost_usd"]):
                raise ValueError("Require the designated 40k run, prior probes and $1.20 cap")
            return config
        target = POOL54 if config["architecture"] == "workflow" else RUN54
        if config["limits"]["output_tokens"] == BASELINE_OUTPUT_TOKENS:
            target = POOL54_OUTPUT_DIAGNOSTIC if target == POOL54 else RUN54_27K
        if config["architecture"] == "mas":
            target = MAS54_V2 if config["implementation_version"] == "simple_mas_v2" else MAS54
        if config["architecture"] == "blackboard":
            target = BOARD54
        if (run_id, reuse_probes_from, cost_usd) != (target, PROBE54, .60):
            raise ValueError("Require the designated GPT-5.4 run, prior probes and $0.60 cap")
        return config
    followup = config.get("workflow_contract") in {"joint_decision", "sequential_temporal", "sequential_pool", "sequential_pool_v2", "planning_v1"}
    if config.get("workflow_contract") == "planning_v1" and cost_usd != config["limits"]["cost_usd"]:
        raise ValueError("Single Agent requires the frozen development cap")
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


def authorized_run(config, dataset, request, pricing, readiness, *, run_id=None, reuse_probes_from=None, cost_usd=None, batch_share=None):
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
    if config["llm"]["model"] == FLASH:
        from time import monotonic
        batch_share = cost_usd
        generate = client.generate
        def progress(messages, tools, runtime, actor, schema=None):
            print(f"Flash #{runtime.counts['llm_calls']+1} | {monotonic()-runtime.started:.0f}s | "
                  f"USD {runtime.counts['cost_usd']:.6f}/{cost_usd:g} | "
                  f"compiled {runtime.counts.get('candidate_publications', 0)}", flush=True)
            return generate(messages, tools, runtime, actor, schema)
        client.generate = progress
    if batch_share is not None:
        if not config.get("execution") or not 0 < batch_share <= config["limits"]["cost_usd"]:
            raise ValueError("Invalid batch allocation")
        client.batch_share = batch_share
        readiness = dict(readiness, batch_share_usd=batch_share)
    root = ROOT / config["runs_dir"] / (run_id or request.id)
    root.mkdir(parents=True, exist_ok=False)
    write_json(root / "preflight.json", readiness)
    if prior is not None:
        write_json(root / "reused_probes.json", prior)
    else:
        _run_new_probes(config, client, dataset, request, pricing, root)
    profile = {"weights": public_weights(request, {}), "answers": {}}
    if config["workflow_contract"] in {"sequential_pool", "sequential_pool_v2", "planning_v1"}:
        from src.profiles_v2 import development_profile
        profile = development_profile()
    target = root / "full"
    result = persist_helsinki_run(target, config, config["architecture"], request.id, client, profile, pricing=pricing, run_id=run_id)
    previous = read_json(target / "evaluation.json")
    replay = replay_helsinki_run(target, config, profile) if config["workflow_contract"] in {"sequential_pool", "sequential_pool_v2", "planning_v1"} else replay_helsinki_run(target, config)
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
    parser.add_argument("--probes-only", action="store_true", help="Only the separate GPT-5.4 or DeepSeek compatibility checks")
    parser.add_argument("--resume-probes", action="store_true", help="Resume the verified TASK_32 probe at call 3")
    parser.add_argument("--allow-api", action="store_true", help="Authorize billed probes and one full run")
    parser.add_argument("--run-id", help="New directory and full-run identifier for an approved separate attempt")
    parser.add_argument("--reuse-probes-from", metavar="RUN_ID", help="Reuse successful probes for the pinned upstream")
    parser.add_argument("--cost-usd", type=float, help="Explicit ceiling for a run reusing probes")
    args = parser.parse_args()
    try:
        config = load_config(args.config)
        if args.resume_probes and not args.probes_only:
            raise ValueError("--resume-probes requires --probes-only")
        if args.probes_only:
            if (not args.allow_api or config["llm"]["model"] not in {GPT54, DSV4}
                    or args.run_id != (PROBE_DS if config["llm"]["model"] == DSV4 else PROBE54)
                    or args.reuse_probes_from is not None or args.cost_usd is not None):
                raise ValueError("Separate model probes require explicit authorization and the designated probe ID")
            print(json.dumps(probes_only(config, *preflight(config), resume=args.resume_probes), indent=2))
            return 0
        if args.allow_api or args.reuse_probes_from is not None or args.cost_usd is not None:
            check_profile(config)
            config = _apply_cost_cap(config, args.run_id, args.reuse_probes_from, args.cost_usd)
        dataset, request, pricing, readiness = preflight(config)
        if (config.get("implementation_version") in {"single_agent_v2", "single_agent_v3", "single_agent_v4", "sequential_pool_v2", "simple_mas_v1", "simple_mas_v2", "blackboard_v1"}
                and args.reuse_probes_from and not args.allow_api):
            readiness["reused_probes"] = _reuse_probes(config, request, readiness, args.reuse_probes_from)
        if config["llm"]["model"] == FLASH:
            readiness["batch_share_usd"] = args.cost_usd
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

