"""Versioned development protocol, independent of any particular decision order."""
from dataclasses import dataclass
from pathlib import Path
import json

from .contracts import digest, jsonable, read_json
from .llm import ScriptedClient
from .runtime import LimitExceeded

VERSION = "planning_v1"
IMPLEMENTATIONS = {"workflow": "sequential_pool_v2", "contract_control": "scripted_v1",
                   "single_agent": "single_agent_v2"}
ROOT = Path(__file__).resolve().parents[1]
BASELINE = ROOT / "docs/baseline_sequential_pool_v2.json"


@dataclass(frozen=True)
class PlanningLimits:
    internal_candidates: int
    schedule_attempts: int
    compiler_attempts: int


def development_config(architecture, implementation_version=None):
    """Derive versioned entries from the same frozen development profile."""
    from .experiments import load_config
    mas = ((architecture == "mas" and implementation_version in {"simple_mas_v1", "simple_mas_v2"})
           or (architecture == "blackboard" and implementation_version == "blackboard_v1"))
    if architecture not in IMPLEMENTATIONS and not mas:
        raise ValueError("No versioned planning implementation for this architecture")
    config = load_config(ROOT / "configs/helsinki.openrouter-pool-v2.toml")
    if digest(config) != read_json(BASELINE)["configuration_hash"]:
        raise ValueError("Frozen development configuration changed")
    implementation = implementation_version if mas else IMPLEMENTATIONS[architecture]
    if architecture == "single_agent" and implementation_version in {"single_agent_v3", "single_agent_v4"}:
        implementation = implementation_version
    elif implementation_version is not None and implementation_version != implementation:
        raise ValueError("Unexpected planning implementation")
    config.update(architecture=architecture, experiment_contract=VERSION, implementation_version=implementation)
    if architecture != "workflow":
        config.pop("recovery")
        config["workflow_contract"] = VERSION
        config["branching"] = {key: config["branching"][key] for key in
                               ("internal_candidates", "schedule_attempts", "compiler_attempts")}
    return config


FLASH = "deepseek/deepseek-v4.1-flash-1017"
DSV4 = "deepseek/deepseek-v4-pro"
GPT54 = "openai/gpt-5.4"
BASELINE_OUTPUT_TOKENS = 27000
COMMON_LIMITS = dict(llm_attempts=40, input_tokens=250000, output_tokens=40000,
                     tools=70, seconds=900, cost_usd=1.20, max_output_tokens=9000,
                     questions=3, valhalla_http_attempts=450, search_page_size=6)
FLASH_LIMITS = dict(COMMON_LIMITS, input_tokens=400000)
COMMON_IMPLEMENTATIONS = {"workflow": "sequential_pool_v2", "single_agent": "single_agent_v4",
                          "mas": "simple_mas_v2", "blackboard": "blackboard_v1"}


def expected_profile(architecture, implementation, model, *, output_tokens=20000):
    expected = development_config(architecture, implementation)
    if model == FLASH:
        cfg = expected_profile(architecture, implementation, DSV4, output_tokens=output_tokens)
        cfg.update(limits=FLASH_LIMITS.copy(), pricing="configs/pricing.openrouter-flash.json", execution="flash_common_v2",
                   snapshot_feasibility_policy="helsinki_snapshot_v2",
                   llm_config="configs/llm.openrouter-flash.toml")
        cfg["llm"].update(model=FLASH, upstream_model="deepseek/deepseek-v4.1-flash-20261017",
                          generation={"reasoning": {"enabled": False}}, max_completion_tokens=943718)
        cfg["llm"]["provider_routing"].update(order=["relace/prime"], only=["relace/prime"])
        return cfg
    current = output_tokens == COMMON_LIMITS["output_tokens"]
    if current and (model not in {GPT54, DSV4} or COMMON_IMPLEMENTATIONS.get(architecture) != implementation):
        raise ValueError("Unexpected common implementation")
    if model == DSV4:
        if not current:
            raise ValueError("DeepSeek requires the common 40k protocol")
        expected.update(llm_config="configs/llm.openrouter-dsv4.toml",
                        pricing="configs/pricing.openrouter-dsv4.json", limits=COMMON_LIMITS.copy())
        expected["llm"].update(model=DSV4, upstream_model=DSV4+"-20260423",
                               context_window=1048576, max_completion_tokens=393216,
                               generation={"reasoning": {"effort": "high"}})
        expected["llm"]["provider_routing"].update(order=["baidu/fp8"], only=["baidu/fp8"])
        expected["probe_limits"].update(llm_attempts=4, input_tokens=24000, output_tokens=5600,
                                        max_output_tokens=1400, tools=4, cost_usd=.01)
        return expected
    if architecture in {"mas", "blackboard"} and not current and (
            model != GPT54 or output_tokens != BASELINE_OUTPUT_TOKENS):
        raise ValueError("MAS requires a versioned GPT-5.4 protocol")
    if model == GPT54:
        if (architecture, implementation) not in {("single_agent", "single_agent_v4"),
                                                  ("mas", "simple_mas_v1"),
                                                  ("mas", "simple_mas_v2"),
                                                  ("blackboard", "blackboard_v1"),
                                                  ("workflow", "sequential_pool_v2")}:
            raise ValueError("Unexpected GPT-5.4 development architecture")
        expected.update(llm_config="configs/llm.openrouter-gpt54.toml",
                        pricing="configs/pricing.openrouter-gpt54.json")
        expected["llm"].update(model=GPT54, upstream_model="openai/gpt-5.4-2026-03-05",
                               context_window=1050000, max_completion_tokens=128000,
                               generation={"reasoning": {"effort": "medium"}})
        expected["limits"].update(cost_usd=.60)
        expected["probe_limits"].update(output_tokens=4200, max_output_tokens=1400, tools=4, cost_usd=.10)
        if current:
            expected["limits"] = COMMON_LIMITS.copy()
        elif output_tokens == BASELINE_OUTPUT_TOKENS:
            expected["limits"]["output_tokens"] = BASELINE_OUTPUT_TOKENS
    return expected


def low_profile(config):
    if config["llm"]["model"] != DSV4:
        raise ValueError("Low profile requires DeepSeek")
    config["llm"]["generation"] = {"reasoning": {"effort": "low"}}
    config["execution"] = "parallel_low_v1"
    return config


HEL20 = "hel20_v1"


def hel20_config(base, scenario):
    """Only the registered test split can replace the development input."""
    pins = read_json(ROOT / "data/benchmark/hel20_pins.json")
    if (digest(pins) != "355be2f7a468754a77ad05e0a0c8cc86d7839a507d3525702565be8127cc2d13"
            or scenario not in pins or base["llm"]["model"] != FLASH):
        raise ValueError("Unregistered HEL20 input")
    return dict(base, experiment_contract=HEL20, scenario=scenario, cases="data/benchmark/hel20.json",
                diagnostic_profile=HEL20, runs_dir="runs/hel20")


def settings(config, architecture):
    expected = expected_profile(architecture, config.get("implementation_version"), config["llm"]["model"],
                                output_tokens=config["limits"]["output_tokens"])
    if config.get("execution") == "parallel_low_v1":
        low_profile(expected)
    if config["llm"]["model"] == FLASH and (config.get("execution") == "flash_common_v1" or
            (architecture == "single_agent" and config.get("execution") == "flash_single_v1")):
        expected.update(limits=COMMON_LIMITS.copy(), execution=config["execution"], snapshot_feasibility_policy="helsinki_snapshot_v1")
    if config.get("experiment_contract") == HEL20:
        expected = hel20_config(expected, config["scenario"])
    if config != expected:
        raise ValueError("Development contract, implementation or configuration mismatch")
    extra = {"execution": config["execution"]} if config.get("execution") else {}
    if config["limits"] in (COMMON_LIMITS, FLASH_LIMITS):
        if config["llm"]["model"] == FLASH:
            extra.update(resource_profile=config["execution"], reservation_policy="full_wire_v1")
        elif config["llm"]["model"] == DSV4:
            extra.update(resource_profile="dsv4_40k_v1", reservation_policy="full_wire_v1")
        else:
            extra.update(resource_profile="gpt54_40k_v1", reservation_policy="verified_reasoning_v1")
    if config["implementation_version"] in {"simple_mas_v2", "blackboard_v1"}:
        from .architectures.mas_budget import LIMITS
        extra["assignment_limits"] = jsonable(LIMITS)
    return dict(experiment_contract=config["experiment_contract"], implementation_version=config["implementation_version"], **extra,
                configuration_hash=digest(config), reporting_version="counts_v1", shift_checkout=True,
                route_cache="cold_per_run", selection_limit=config["alternative_limit"])


def check_run(architecture, version, workflow_contract, runtime, client, limit, request, catalogs, profile, evidence):
    from .architectures.sequential_pool import BranchLimits, Recovery
    from .temporal import ScheduleQuality
    from .runtime import Limits
    config = expected_profile(architecture, getattr(runtime, "implementation_version", None),
                              runtime.pricing.get("model"), output_tokens=runtime.limits.output_tokens)
    if getattr(runtime, "parallel_domains", False):
        low_profile(config)
    baseline = read_json(BASELINE)
    reference = baseline["reference_manifest"]
    if version == HEL20:
        config = hel20_config(config, request.id)
        pins = read_json(ROOT / "data/benchmark/hel20_pins.json")
        if pins[request.id] != [digest(request), digest(profile)]:
            raise ValueError("Different HEL20 request or profile")
    elif (version != VERSION or digest(request) != reference["request_hash"]
          or digest(profile.public) != baseline["public_profile_hash"]
          or (client.mode == "real" and digest(profile) != reference["profile_hash"])):
        raise ValueError("Frozen pilot inputs differ")
    if (digest(catalogs) != reference["snapshot_hash"]
            or digest(evidence.manifest) != reference["snapshot_manifest_hash"]):
        raise ValueError("Frozen pilot inputs differ")
    limits_type = BranchLimits if architecture == "workflow" else PlanningLimits
    if (workflow_contract != config["workflow_contract"] or
            runtime.limits != Limits(**config["limits"]) or limit != config["alternative_limit"] or
            runtime.branch_limits != limits_type(**config["branching"]) or
            runtime.schedule_quality != ScheduleQuality(**config["schedule_quality"]) or
            runtime.pricing != read_json(ROOT / config["pricing"])):
        raise ValueError("Different development resources or planning contract")
    if architecture == "workflow":
        if getattr(runtime, "recovery", None) != Recovery(**config["recovery"]):
            raise ValueError("Expected frozen workflow recovery")
    elif architecture == "contract_control" and (type(client) is not ScriptedClient or client.mode != "test"):
        raise ValueError("Only offline scripted controls are implemented")
    if client.mode == "real" and getattr(client, "config", None) != config["llm"]:
        raise ValueError("Unexpected provider configuration")


def report_counts(selection, submitted):
    rows = selection["checks"] if selection else []
    final = [rows[i] for i in selection["selected"]] if selection else []
    counts = dict(submitted_count=len(submitted), reporting_version="counts_v1")
    for prefix, group in (("submitted", rows), ("final", final)):
        counts[prefix+"_strict_valid_count"] = sum(row["strict"] for row in group)
        counts[prefix+"_snapshot_feasible_count"] = sum(row["snapshot"] for row in group)
        counts[prefix+"_snapshot_only_count"] = sum(row["snapshot"] and not row["strict"] for row in group)
    return counts


def scripted_control(client, registry):
    """Test driver only. No fallback decisions or automatic candidate generation."""
    from .architectures.common import _call_tool
    session = registry.planning
    runtime = registry.runtime
    tools = registry.definitions
    names = {t["name"] for t in tools}
    messages = [dict(role="user", content=json.dumps(jsonable(dict(
        request=registry.request, public=registry.public_profile, policy=registry.snapshot_policy,
        limit=registry.alternative_limit)), ensure_ascii=False))]
    status, reason = "completed", "finish_search"
    try:
        while not session.finished:
            reply = client.generate(messages, tools, runtime, "control")
            parent = runtime.events[-1]["seq"]
            if not reply.output:
                raise ValueError("Script must explicitly call finish_search")
            messages.extend(reply.output)
            for call in reply.output:
                _, result = _call_tool(call, registry, "control", names, None, set(), parent)
                if call["name"].startswith("search_") and "items" in result:
                    result = registry.search_view(call["name"], result)
                messages.append(dict(type="function_call_output", call_id=call["call_id"],
                                     output=json.dumps(result, ensure_ascii=False)))
                if session.finished:
                    break
    except LimitExceeded as exc:
        status, reason = "resource_limit", str(exc)
    return dict(status=status, plans=list(session.pool.values()), explanation=reason,
                unresolved=[] if session.pool else [reason],
                workflow_state=dict(versions=session.history, submitted_versions=list(session.pool),
                                    stop=reason))
