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
    if architecture not in IMPLEMENTATIONS:
        raise ValueError("No versioned planning implementation for this architecture")
    config = load_config(ROOT / "configs/helsinki.openrouter-pool-v2.toml")
    if digest(config) != read_json(BASELINE)["configuration_hash"]:
        raise ValueError("Frozen development configuration changed")
    implementation = IMPLEMENTATIONS[architecture]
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


GPT54 = "openai/gpt-5.4"
BASELINE_OUTPUT_TOKENS = 27000


def expected_profile(architecture, implementation, model, *, output_tokens=20000):
    expected = development_config(architecture, implementation)
    if model == GPT54:
        if (architecture, implementation) not in {("single_agent", "single_agent_v4"),
                                                  ("workflow", "sequential_pool_v2")}:
            raise ValueError("Unexpected GPT-5.4 development architecture")
        expected.update(llm_config="configs/llm.openrouter-gpt54.toml",
                        pricing="configs/pricing.openrouter-gpt54.json")
        expected["llm"].update(model=GPT54, upstream_model="openai/gpt-5.4-2026-03-05",
                               context_window=1050000, max_completion_tokens=128000,
                               generation={"reasoning": {"effort": "medium"}})
        expected["limits"].update(cost_usd=.60)
        expected["probe_limits"].update(output_tokens=4200, max_output_tokens=1400, tools=4, cost_usd=.10)
        if output_tokens == BASELINE_OUTPUT_TOKENS:
            expected["limits"]["output_tokens"] = BASELINE_OUTPUT_TOKENS
    return expected


def settings(config, architecture):
    if config != expected_profile(architecture, config.get("implementation_version"), config["llm"]["model"],
                                  output_tokens=config["limits"]["output_tokens"]):
        raise ValueError("Development contract, implementation or configuration mismatch")
    return dict(experiment_contract=VERSION, implementation_version=config["implementation_version"],
                configuration_hash=digest(config), reporting_version="counts_v1", shift_checkout=True,
                route_cache="cold_per_run", selection_limit=config["alternative_limit"])


def check_run(architecture, version, workflow_contract, runtime, client, limit, request, catalogs, profile, evidence):
    from .architectures.sequential_pool import BranchLimits, Recovery
    from .temporal import ScheduleQuality
    from .runtime import Limits
    config = expected_profile(architecture, getattr(runtime, "implementation_version", None),
                              runtime.pricing.get("model"), output_tokens=runtime.limits.output_tokens)
    baseline = read_json(BASELINE)
    reference = baseline["reference_manifest"]
    if (digest(request) != reference["request_hash"] or digest(catalogs) != reference["snapshot_hash"]
            or digest(evidence.manifest) != reference["snapshot_manifest_hash"]
            or digest(profile.public) != baseline["public_profile_hash"]
            or (client.mode == "real" and digest(profile) != reference["profile_hash"])):
        raise ValueError("Frozen pilot inputs differ")
    limits_type = BranchLimits if architecture == "workflow" else PlanningLimits
    if (version != VERSION or workflow_contract != config["workflow_contract"] or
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
