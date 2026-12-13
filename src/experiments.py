"""Real-run orchestration with explicit API and data gates; offline matrix preview."""
from __future__ import annotations
from dataclasses import replace
from datetime import date
from pathlib import Path
import json
import math
import random
import tomllib
import uuid

from .architectures import PLANNERS
from .audit import readiness
from .catalog import load_catalogs, load_public_scenario, load_plan
from .checks import validate_trip
from .contracts import RunResult, digest, jsonable, read_json, write_json
from .evaluator import Evaluator, verify_conflict, validate_profile
from .llm import OpenAIClient, APIUnavailable
from .evidence import valid_url
from .runtime import Runtime, Limits, LimitExceeded
from .selection import conditional_candidates, select
from .simulator import UserSimulator
from .tools import ToolRegistry

ROOT = Path(__file__).resolve().parents[1]


def load_config(path):
    path = Path(path).resolve()
    with path.open("rb") as stream:
        config = tomllib.load(stream)
    llm_path = ROOT / config.get("llm_config", "configs/llm.toml")
    with llm_path.open("rb") as stream:
        config["llm"] = tomllib.load(stream)
    return config


def validate_pricing(config, pricing, *, max_age_days=7, today=None):
    """Fail closed when provider pricing is mismatched, malformed or stale."""
    try:
        checked = date.fromisoformat(pricing["verified_at"])
    except (KeyError, TypeError, ValueError) as exc:
        raise ValueError("Pricing verification date must be ISO YYYY-MM-DD") from exc
    rates = [pricing.get(k) for k in ("input_per_million", "cached_input_per_million", "output_per_million")]
    source = pricing.get("source_url")
    if (pricing.get("provider") != config["llm"].get("provider") or
            pricing.get("model") != config["llm"].get("model") or
            pricing.get("currency") != "USD" or pricing.get("unit") != "tokens_per_million" or
            not valid_url(source) or config["llm"].get("provider") == "openrouter" and
            not source.startswith("https://openrouter.ai/") or
            any(type(value) not in (int, float) or not math.isfinite(value) or value < 0 for value in rates)):
        raise ValueError("Verified provider/model pricing required")
    age = ((today or date.today())-checked).days
    if age < 0 or age > max_age_days:
        raise ValueError("Pricing is stale; recheck the official provider page before paid requests")
    return pricing


def matrix(scenario_ids, repeats=2, seed=42, *, experiment_contract=None):
    """Keep the original three legacy planners separate from the Helsinki block."""
    from .experiment_contract import COMMON_IMPLEMENTATIONS, VERSION
    if experiment_contract not in (None, VERSION):
        raise ValueError("Unknown experiment contract")
    architectures = COMMON_IMPLEMENTATIONS if experiment_contract else PLANNERS
    scenario_ids = tuple(scenario_ids)
    if len(set(scenario_ids)) != len(scenario_ids) or type(repeats) is not int or repeats < 1:
        raise ValueError("Duplicate scenarios or invalid repeat count")
    jobs = []
    for repeat in range(1, repeats+1):
        block = [{"scenario_id": case, "architecture": architecture, "repeat": repeat}
                 for case in scenario_ids for architecture in architectures]
        random.Random(seed+repeat).shuffle(block)
        jobs.extend(block)
    return jobs


def version_hash():
    files = sorted(p for folder in ("src", "prompts", "configs", "scripts") for p in (ROOT/folder).rglob("*") if p.is_file() and "__pycache__" not in p.parts)
    files += [ROOT / name for name in ("pyproject.toml", "requirements.lock.txt")]
    return digest({str(p.relative_to(ROOT)): p.read_bytes().hex() for p in files})


def validate_case(root, case, catalogs, request, *, context=None):
    if case.get("status") != ("synthetic_validated" if context else "verified"):
        raise ValueError(f"Scenario not verified: {case['id']}")
    if case.get("public_hash") != digest(request):
        raise ValueError("Public scenario differs from reviewed case")
    if case["expected"] == "feasible":
        plan = load_plan(ROOT / ("evaluation/benchmark/reference_plans" if context else "evaluation/reference_plans") / f"{request.id}.json")
        if validate_trip(catalogs, request, plan, context=context).exit_code:
            raise ValueError("Feasible scenario witness does not pass")
    elif case["expected"] == "infeasible":
        proof = read_json(ROOT / ("evaluation/benchmark/feasibility" if context else "evaluation/feasibility") / f"{request.id}.json")
        if not verify_conflict(catalogs, request, proof, context=context):
            raise ValueError("Conflict certificate not established")
    else:
        raise ValueError("Unknown feasibility label")
    if case.get("changes"):
        probe = ToolRegistry(catalogs, request, Runtime("preflight"), context=context)
        for change in case["changes"]:
            apply_change(probe, change)
        final_witness = load_plan(ROOT / ("evaluation/benchmark/reference_plans" if context else "evaluation/reference_plans") / f"{request.id}.final.json")
        if validate_trip(probe.catalogs, probe.request, final_witness, context=probe.context).exit_code:
            raise ValueError("Changed conditions lack a valid final witness")


def run_one(architecture, request, catalogs, client, runtime, profile, *, changes=None, context=None,
            routing=None, route_evidence=None, alternative_limit=None, snapshot_policy=None, workflow_contract="legacy",
            experiment_contract=None):
    """Does not load private files. Test clients must be supplied explicitly."""
    from .profiles_v2 import AtomicSimulator, PrivateProfile
    v2 = isinstance(profile, PrivateProfile)
    if v2 and architecture != "workflow" and not experiment_contract:
        raise ValueError("Explicit experiment contract required for v2")
    if experiment_contract is not None or workflow_contract == "planning_v1" or architecture == "contract_control":
        from .experiment_contract import check_run, scripted_control, report_counts
        if not v2 or changes or routing is None or route_evidence is None or route_evidence.store.ids():
            raise ValueError("Expected a frozen v2 run with cold route store")
        check_run(architecture, experiment_contract, workflow_contract, runtime, client, alternative_limit,
                  request, catalogs, profile, route_evidence)
    if v2:
        from .evaluator_v2 import EvaluatorV2
        from .checks.snapshot_feasibility import POLICIES
        if snapshot_policy not in POLICIES or not route_evidence or context or (changes and workflow_contract not in {"sequential_pool", "sequential_pool_v2"}):
            raise ValueError("v2 requires one frozen Helsinki scenario and its route store")
        profile.public.check(request)
        profile.target.check(request)
    selection = None
    simulator = AtomicSimulator(profile) if v2 else UserSimulator(profile)
    registry = ToolRegistry(catalogs, request, runtime, simulator, context=context,
                            routing=routing, route_evidence=route_evidence, alternative_limit=alternative_limit,
                            snapshot_policy=snapshot_policy, workflow_contract=workflow_contract)
    result = RunResult(runtime.run_id, architecture, request.id, digest(catalogs), mode=client.mode,
                       trace=str(runtime.path or ""))
    rejected, submitted, versions, validation_log = [], [], [], []
    try:
        for version, change in enumerate([None, *(changes or [])], 1):
            if change:
                request = apply_change(registry, change)
                if v2:
                    profile.target.check(request)
                    registry.public_profile.check(request)
                    selection = None
                    result.plans, result.snapshot_plans = [], []
                registry.previous_result = result.to_dict()
                runtime.event("runner", "condition_change", version=version, change=change)
            result.request_version = version
            registry.request_version = version
            rejected, submitted = [], []
            validation_start = len(validation_log)
            if architecture == "contract_control":
                submission = scripted_control(client, registry)
            elif architecture == "blackboard" and experiment_contract:
                from .architectures.blackboard import Blackboard
                submission = Blackboard(client, registry).run()
            else:
                submission = PLANNERS[architecture]().run(client, registry)
            submitted = submission["plans"]
            runtime.event("runner", "submission", request_version=version, submission=submission)
            if v2:
                selection = EvaluatorV2(catalogs, request, route_evidence, policy=snapshot_policy).select(
                    submitted, registry.public_profile, registry.alternative_limit)
                rejected = selection["rejected"]
                result.explanation, result.unresolved = submission["explanation"], submission["unresolved"]
                result.status = submission["status"]
                limited = result.status in {"budget_exhausted", "resource_limit", "error"}
                if not limited or workflow_contract in {"sequential_pool", "sequential_pool_v2", "planning_v1"}:
                    result.snapshot_plans = selection["final"]
                    result.plans = [submitted[i] for i in selection["selected"] if selection["checks"][i]["strict"]]
                if not limited:
                    if result.snapshot_plans:
                        result.status = "strict_valid" if result.plans else "snapshot_feasible"
                    elif submitted or result.status == "completed":
                        result.status = "insufficient_evidence"
                versions.append(dict(version=version, result=result.to_dict(), resources_cumulative=runtime.summary(),
                                     workflow_state=submission.get("workflow_state")))
                continue
            plans, rejected = select(registry.catalogs, registry.request, submitted, registry.revealed,
                                     context=registry.context, route_evidence=registry.route_evidence,
                                     limit=registry.alternative_limit, validation_log=validation_log if route_evidence else None)
            result.plans = plans
            result.conditional_plans = (conditional_candidates(rejected, registry.alternative_limit - len(plans))
                                        if route_evidence and len(plans) < registry.alternative_limit else [])
            result.status = submission["status"]
            if submitted and not plans:
                result.status = "insufficient_data"
            if not submitted and result.status == "completed":
                result.status = "insufficient_data"
            result.explanation, result.unresolved = submission["explanation"], submission["unresolved"]
            if snapshot_policy:
                from .checks.snapshot_feasibility import assess_snapshot
                current_validation = validation_log[validation_start:]
                for entry in current_validation:
                    if "report" in entry:
                        raw = submitted[entry["candidate_index"]]
                        entry["snapshot_feasibility"] = assess_snapshot(registry.catalogs, registry.request, raw, entry["report"], snapshot_policy)
                result.snapshot_plans = [submitted[e["candidate_index"]] for e in current_validation
                                         if e.get("snapshot_feasibility", {}).get("status") == "passed"][:registry.alternative_limit]
                if result.snapshot_plans and not result.plans:
                    result.status = "snapshot_feasible"
            if route_evidence and result.status == "no_feasible_plan":
                result.status = "insufficient_data"
                result.explanation = "Strict feasibility has not been established from the available pilot evidence."
                result.unresolved = [*result.unresolved, "The open pilot catalog cannot certify global infeasibility."]
            if result.conditional_plans:
                result.unresolved = list(dict.fromkeys([*result.unresolved, "Conditional candidates require the saved checks and confirmations."]))
            versions.append({"version": version, "result": result.to_dict(), "resources_cumulative": runtime.summary()})
            if "workflow_state" in submission:
                versions[-1]["workflow_state"] = submission["workflow_state"]
    except LimitExceeded as exc:
        result.status, result.plans, result.conditional_plans, result.snapshot_plans = "budget_exhausted", [], [], []
        result.unresolved.append(str(exc))
    except Exception as exc:
        runtime.counts["errors"] += 1
        runtime.event("runner", "run_error", error_type=type(exc).__name__, message=str(exc) if client.mode == "test" else "See typed error; provider payload excluded")
        result.status, result.plans, result.conditional_plans, result.snapshot_plans = "error", [], [], []
        result.unresolved.append(type(exc).__name__)
    result.resources = runtime.summary()
    result.resources["submitted_count"] = len(submitted)
    result.resources["submitted_valid_fraction"] = (len(submitted)-len(rejected))/len(submitted) if submitted else 0
    result.resources["candidate_valid_fraction"] = sum(c["valid"] for c in registry.candidates)/len(registry.candidates) if registry.candidates else None
    result.resources["conditional_plan_count"] = len(result.conditional_plans)
    details = {"submitted_plans": submitted, "rejected": rejected, "versions": versions}
    if v2:
        details.update(selection_v2=selection, revealed=registry.revealed)
        result.resources["submitted_valid_fraction"] = (
            sum(row["strict"] for row in selection["checks"])/len(submitted) if selection and submitted else 0)
        result.resources["submitted_snapshot_valid_fraction"] = selection["valid_fraction"] if selection else 0
    if route_evidence:
        details["validation"] = validation_log
    if experiment_contract:
        result.resources.update(report_counts(selection, submitted))
    return result, details, registry.request, registry.catalogs


def apply_change(registry, change):
    from .schemas import parse_scenario
    before_catalogs = registry.catalogs
    if change["type"] == "budget":
        raw = jsonable(registry.request)
        raw["budget_kopecks"] = change["budget_kopecks"]
        registry.request = parse_scenario(raw)
    elif change["type"] == "unavailable":
        key = change["reference_id"]
        found = False
        for kind, doc in list(registry.catalogs.items()):
            items = []
            for item in doc.items:
                if item.id == key:
                    if not hasattr(item, "availability_status"):
                        raise ValueError("This object has no availability field")
                    item = replace(item, availability_status="unavailable")
                    found = True
                items.append(item)
            registry.catalogs = {**registry.catalogs, kind: replace(doc, items=items)}
        if not found:
            raise ValueError("Changed offer does not exist")
        if registry.context:
            registry.context = registry.context.changed(before_catalogs, registry.catalogs, change)
        from .schemas import PILOT_CATALOG_VERSION
        registry.rows = {k: [registry._row(i, d.schema_version == PILOT_CATALOG_VERSION) for i in d.items]
                         for k, d in registry.catalogs.items()}
    else:
        raise ValueError("Unknown condition change")
    registry.latest_change = dict(change)
    return registry.request


def persist_run(directory, architecture, request, catalogs, client, runtime, profile, manifest,
                *, changes=None, expected="feasible", proof=None, context=None):
    """Same artifact/evaluation path for explicit test doubles and authorized real calls."""
    from .batch import seal_run
    directory = Path(directory)
    if directory.exists():
        raise ValueError("Run directory already exists; preserve existing evidence")
    if manifest.get("mode") != client.mode:
        raise ValueError("Client and artifact modes must match")
    if context and (manifest.get("evaluation_mode") != "benchmark_assumptions" or manifest.get("assumptions_hash") != context.registry_hash):
        raise ValueError("Synthetic environment must be explicitly labelled and hash-bound")
    validate_profile(profile)
    labels = {"mode": client.mode, "mock_client": client.mode != "real",
              "synthetic": context is not None or client.mode != "real",
              "evaluation_mode": "benchmark_assumptions" if context else "strict",
              "assumptions_hash": context.registry_hash if context else None}
    runtime.path = directory / "events.jsonl"
    write_json(directory / "manifest.json", {**manifest, **labels})
    runtime.event("runner", "run_start", **labels)
    result, details, final_request, final_catalogs = run_one(
        architecture, request, catalogs, client, runtime, profile, changes=changes, context=context)
    write_json(directory / "result.json", result)
    write_json(directory / "candidates.json", {**labels, **details})
    final_context = context
    if context:
        probe = ToolRegistry(catalogs, request, Runtime("context-replay"), context=context)
        for change in (changes or [])[:max(0, result.request_version-1)]:
            apply_change(probe, change)
        final_context = probe.context
    evaluation = Evaluator().evaluate(final_catalogs, final_request, result.to_dict(), profile, expected, proof, context=final_context)
    evaluation["versions"] = evaluate_versions(catalogs, request, details, {"changes": changes or [], "expected": expected}, profile, proof, context=context)
    write_json(directory / "evaluation.json", evaluation)
    write_json(directory / "summary.json", {**labels, **result.resources})
    seal_run(directory)
    return result.to_dict()


def real_run(config, architecture, scenario_id, split="dev", allow_api=False, run_id=None):
    # Fail closed before creating a provider client or any experiment artifacts.
    if not allow_api or not config["llm"].get("api_enabled"):
        raise APIUnavailable("Real requests disabled: API key and explicit later authorization required")
    if config.get("run_kind") == "helsinki_pilot":
        if config["llm"].get("provider") == "ollama":
            from .helsinki_runs import local_helsinki_run
            return local_helsinki_run(config, architecture, scenario_id, split, run_id)
        from .helsinki_runs import real_helsinki_run
        return real_helsinki_run(config, architecture, scenario_id, split, run_id, allow_api=allow_api)
    root = ROOT / config.get("data_dir", "data/benchmark")
    ready = readiness(root)
    if not ready["ready"]:
        raise ValueError("Benchmark is not ready: " + json.dumps(ready["issues"], ensure_ascii=False))
    suite = read_json(root / "suite.json")
    case = next(c for c in suite["cases"] if c["id"] == scenario_id and c["split"] == split)
    catalogs = load_catalogs(root / "snapshot")
    request = load_public_scenario(root / "scenarios" / split / f"{scenario_id}.json")
    from .assumptions import load_context
    context = load_context(root, catalogs, config.get("evaluation_mode", "strict"))
    validate_case(root, case, catalogs, request, context=context)
    private = ROOT / ("evaluation/benchmark" if context else "evaluation")
    profile = read_json(private / "profiles" / f"{scenario_id}.json")
    validate_profile(profile)
    if case.get("profile_hash") != digest(profile):
        raise ValueError("Private profile differs from reviewed case")
    pricing = read_json(ROOT / config.get("pricing", "configs/pricing.json"))
    validate_pricing(config, pricing)
    run_id = run_id or f"{scenario_id}-{architecture}-{uuid.uuid4().hex[:8]}"
    directory = ROOT / config.get("runs_dir", "runs/main") / run_id
    if directory.exists():
        raise ValueError("Run directory already exists; refusing to overwrite evidence")
    limits = Limits(**config.get("limits", {}))
    if limits.cost_usd is None or limits.cost_usd <= 0:
        raise ValueError("Set a positive per-run cost_usd limit before real runs")
    runtime = Runtime(run_id, directory / "events.jsonl", limits, pricing)
    client = OpenAIClient(config["llm"], allow_api=allow_api)
    manifest = {"run_id": run_id, "mode": "real", "architecture": architecture, "scenario_id": scenario_id,
                "config": config, "code_hash": version_hash(), "snapshot_hash": digest(catalogs),
                "request_hash": digest(request), "profile_hash": digest(profile), "case_hash": digest(case), "pricing": pricing,
                "evaluation_mode": "benchmark_assumptions" if context else "strict", "assumptions_hash": context.registry_hash if context else None}
    proof = read_json(private / "feasibility" / f"{scenario_id}.json") if case["expected"] == "infeasible" else None
    return persist_run(directory, architecture, request, catalogs, client, runtime, profile, manifest,
                       changes=case.get("changes"), expected=case["expected"], proof=proof, context=context)


def evaluate_versions(catalogs, request, details, case, profile, proof, *, context=None):
    registry = ToolRegistry(catalogs, request, Runtime("version-evaluation"), context=context)
    values = []
    for version in details.get("versions", []):
        if version["version"] > 1:
            apply_change(registry, case["changes"][version["version"]-2])
        result = dict(version["result"], resources=version["resources_cumulative"])
        values.append({"version": version["version"], "evaluation": Evaluator().evaluate(registry.catalogs, registry.request, result, profile, case["expected"], proof, context=registry.context)})
    return values


def replay_saved_run(directory, catalogs, request, profile, case, proof=None, *, context=None):
    """Recompute evaluation from sealed artifacts and explicitly supplied hashed inputs."""
    from .batch import verify_run, seal_run
    directory = Path(directory)
    if not verify_run(directory):
        raise ValueError("Run artifacts are incomplete or changed")
    manifest = read_json(directory / "manifest.json")
    if manifest.get("evaluation_mode", "strict") != ("benchmark_assumptions" if context else "strict") or manifest.get("assumptions_hash") != (context.registry_hash if context else None):
        raise ValueError("Saved evaluation environment differs")
    for key, value in (("snapshot_hash", catalogs), ("request_hash", request), ("profile_hash", profile)):
        if manifest.get(key) != digest(value):
            raise ValueError("Saved input hash changed: " + key)
    if "case_hash" in manifest and manifest["case_hash"] != digest(case):
        raise ValueError("Saved case hash changed")
    registry = ToolRegistry(catalogs, request, Runtime("offline-evaluation"), context=context)
    saved_result = read_json(directory / "result.json")
    for change in case.get("changes", [])[:max(0, saved_result.get("request_version", 1)-1)]:
        apply_change(registry, change)
    value = Evaluator().evaluate(registry.catalogs, registry.request, saved_result, profile, case["expected"], proof, context=registry.context)
    value["versions"] = evaluate_versions(catalogs, request, read_json(directory / "candidates.json"), case, profile, proof, context=context)
    write_json(directory / "evaluation.json", value)
    seal_run(directory)
    return value


def reevaluate_runs(runs):
    """Recompute from hashed inputs, never from model-asserted scores."""
    completed = 0
    for path in sorted(Path(runs).glob("*/manifest.json")):
        manifest = read_json(path)
        if manifest.get("mode") != "real" or not (path.parent / "result.json").exists():
            continue
        from .batch import verify_run
        if not verify_run(path.parent):
            raise ValueError(f"Run artifacts are incomplete or changed: {manifest['run_id']}")
        config = manifest["config"]
        root = ROOT / config["data_dir"]
        catalogs = load_catalogs(root / "snapshot")
        suite = read_json(root / "suite.json")
        case = next(c for c in suite["cases"] if c["id"] == manifest["scenario_id"])
        request = load_public_scenario(root / "scenarios" / case["split"] / f"{case['id']}.json")
        from .assumptions import load_context
        context = load_context(root, catalogs, manifest.get("evaluation_mode", "strict"))
        private = ROOT / ("evaluation/benchmark" if context else "evaluation")
        profile = read_json(private / "profiles" / f"{case['id']}.json")
        proof = read_json(private / "feasibility" / f"{case['id']}.json") if case["expected"] == "infeasible" else None
        replay_saved_run(path.parent, catalogs, request, profile, case, proof, context=context)
        completed += 1
    return completed
