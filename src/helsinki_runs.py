"""Isolated Helsinki engineering pilot and offline replay of its sealed evidence."""

from pathlib import Path
import re
import uuid

from .batch import seal_run, verify_run
from .catalog import load_configured_dataset
from .contracts import digest, jsonable, read_json, write_json
from .evaluator import Evaluator, validate_profile
from .experiments import ROOT, run_one, validate_pricing, version_hash
from .llm import APIUnavailable, OpenAIClient
from .routing.evidence import RouteEvidence, open_routing
from .routing.locations import LocationCatalog
from .routing.store import RouteStore
from .runtime import Limits, Runtime
from .outcome_metrics import SCORING, score_outcomes
from .schemas import parse_scenario
from .checks import validate_trip
from .checks.snapshot_feasibility import assess_snapshot
from .selection import public_weights
from .profiles_v2 import DICTIONARY, VERSION, PrivateProfile, disclose, parse_private


def _model_settings(llm):
    fields = ("model", "provider", "transport", "generation", "provider_routing", "num_ctx",
              "timeout_seconds", "upstream_model", "tokenizer", "context_window",
              "max_completion_tokens", "max_attempts")
    return {k: llm[k] for k in fields if k in llm}


def load_pilot_case(config, scenario_id):
    dataset = load_configured_dataset(ROOT / config["dataset_config"])
    if dataset.manifest is None:
        raise ValueError("Helsinki pilot requires a configured city snapshot")
    cases = read_json(ROOT / config["cases"])
    request = parse_scenario(cases[scenario_id])
    pilot = dataset.manifest["pilot"]
    if (request.id != scenario_id or request.snapshot_id != dataset.manifest["dataset_id"] or
            (request.origin_city, request.destination_city, request.start_date.isoformat(), request.end_date.isoformat(),
             request.timezone, request.currency, request.adults, request.nights) !=
            tuple(pilot[k] for k in ("origin", "destination", "departure_date", "return_date", "timezone", "currency", "adults", "nights"))):
        raise ValueError("Pilot request differs from the snapshot dates, cities, party or currency")
    return dataset, request


def persist_helsinki_run(directory, config, architecture, scenario_id, client, profile, *,
                         valhalla_client=None, pricing=None, run_id=None):
    """Use a new route cache for each architecture/run, including explicit test clients."""
    directory = Path(directory)
    run_id = run_id or directory.name
    contract = config.get("experiment_contract")
    extra = {}
    if contract is not None or config.get("workflow_contract") == "planning_v1" or architecture == "contract_control":
        from .experiment_contract import settings
        extra = settings(config, architecture)
    dataset, request = load_pilot_case(config, scenario_id)
    if isinstance(profile, dict) and profile.get("version") == VERSION:
        profile = parse_private(profile)
    if isinstance(profile, PrivateProfile):
        if architecture != "workflow" and not contract:
            raise ValueError("Explicit experiment contract required for v2")
        profile.public.check(request)
        profile.target.check(request)
    else:
        validate_profile(profile)
    limit = config.get("alternative_limit", 10)
    if type(limit) is not int or not 1 <= limit <= 10:
        raise ValueError("alternative_limit must be an integer from 1 to 10")
    limits = Limits(**config.get("limits", {}))
    if client.mode != "real" and pricing is None and limits.cost_usd is not None:
        pricing = read_json(ROOT / config["pricing"])
    runtime = Runtime(run_id, directory / "events.jsonl", limits, pricing)
    if hasattr(client, "batch_share"):
        runtime.batch_share = client.batch_share
        extra["batch_share_usd"] = client.batch_share
    runtime.parallel_domains = config.get("execution") == "parallel_low_v1"
    runtime.implementation_version = extra.get("implementation_version")
    from .event_contract import VERSION as event_version, enabled as flat_events
    if flat_events(runtime):
        extra["event_contract"] = event_version
    runtime.reservation_policy = extra.get("reservation_policy")
    runtime.intent_submission = runtime.implementation_version in {"single_agent_v4", "simple_mas_v1", "simple_mas_v2", "blackboard_v1"}
    if config.get("workflow_contract") in {"sequential_pool", "sequential_pool_v2", "planning_v1"}:
        from .architectures.sequential_pool import BranchLimits
        if not isinstance(profile, PrivateProfile) or (architecture != "workflow" and not contract):
            raise ValueError("Pool requires workflow and explicit v2 profile")
        if contract and architecture != "workflow":
            from .experiment_contract import PlanningLimits
            runtime.branch_limits = PlanningLimits(**config["branching"])
        else:
            runtime.branch_limits = BranchLimits(**config["branching"])
        if config["workflow_contract"] == "sequential_pool_v2":
            from .architectures.sequential_pool import Recovery
            runtime.recovery = Recovery(**config["recovery"])
    if "schedule_quality" in config:
        from .temporal import ScheduleQuality
        runtime.schedule_quality = ScheduleQuality(**config["schedule_quality"])
    access = ROOT / config["routing_access"]
    directory.mkdir(parents=True, exist_ok=False)
    route_path = directory / "routes.sqlite"
    routing, evidence = open_routing(dataset, ROOT / config["graph_manifest"], route_path,
                                    access_path=access, client=valhalla_client)
    llm = config["llm"]
    snapshot_policy = config.get("snapshot_feasibility_policy")
    workflow_contract = config.get("workflow_contract", "legacy") if architecture == "workflow" or contract else "legacy"
    manifest = {"run_kind": "helsinki_pilot", "run_id": run_id, "scenario_id": request.id,
                "architecture": architecture, "mode": client.mode, "mock_client": client.mode != "real",
                "client_type": type(client).__name__,
                "evaluation_mode": "strict", "assumptions_hash": None, "snapshot_id": request.snapshot_id,
                "snapshot_hash": digest(dataset.catalogs), "snapshot_manifest_hash": digest(dataset.manifest),
                "request_hash": digest(request), "profile_hash": digest(profile), "code_hash": version_hash(),
                "model": _model_settings(llm),
                "model_digest": getattr(client, "model_digest", None), "snapshot_feasibility_policy": snapshot_policy,
                "pricing": pricing, "graph": dataset.manifest["routing"], "routing_access_hash": digest(read_json(access)),
                "cache_policy": "cold_per_run", "alternative_limit": limit, "limits": jsonable(runtime.limits),
                "workflow_contract": workflow_contract, "diagnostic_profile": config.get("diagnostic_profile")}
    if isinstance(profile, PrivateProfile):
        from .checks.snapshot_feasibility import PILOT
        from .utility_v2 import QUALITY_VERSION
        if snapshot_policy == PILOT:
            from .evaluator_v2 import PARETO
            manifest["pareto_version"] = PARETO
            manifest["quality_version"] = QUALITY_VERSION
        manifest.update(evaluation_mode=VERSION, evaluator_version=VERSION, feature_dictionary=DICTIONARY,
                        scoring_version=SCORING)
    manifest["duration_policy"] = "advisory_v1"
    if runtime.schedule_quality:
        manifest["schedule_quality"] = jsonable(runtime.schedule_quality)
    if runtime.branch_limits:
        manifest["branching"] = jsonable(runtime.branch_limits)
        if workflow_contract == "sequential_pool_v2":
            manifest["recovery"] = jsonable(runtime.recovery)
    manifest.update(extra)
    if contract:
        manifest["llm_accounting"] = "logical_turns_v1"
        manifest["interface_version"] = "planning_evidence_v2"
    write_json(directory / "request.json", request)
    write_json(directory / "manifest.json", manifest)
    runtime.event("runner", "run_start", mode=client.mode, cache_policy="cold_per_run", snapshot_id=request.snapshot_id)
    result, details, _, _ = run_one(architecture, request, dataset.catalogs, client, runtime, profile,
                                   routing=routing, route_evidence=evidence, alternative_limit=limit, snapshot_policy=snapshot_policy,
                                   workflow_contract=workflow_contract, experiment_contract=contract)
    for key in ("routing_tools", "valhalla_http_attempts", "route_cache_hits"):
        result.resources.setdefault(key, 0)
    saved = result.to_dict()
    write_json(directory / "result.json", saved)
    if manifest.get("pareto_version") and details.get("selection_v2"):
        details["other_verified"] = other_verified(details["selection_v2"])
    write_json(directory / "candidates.json", details)
    write_json(directory / "route_index.json", {"route_ids": evidence.store.ids(),
                "final_route_ids": sorted({event["reference_id"] for plan in [*result.plans, *result.snapshot_plans, *(row["plan"] for row in result.conditional_plans)]
                                           for event in plan["items"] if event["type"] == "transfer"})})
    evaluation = _evaluate(dataset, request, saved, profile, evidence, limit, snapshot_policy, details,
                           manifest.get("quality_version"), pareto_version=manifest.get("pareto_version"))
    if manifest.get("scoring_version") == SCORING:
        evaluation = score_outcomes(evaluation, manifest["limits"])
    write_json(directory / "evaluation.json", evaluation)
    write_json(directory / "summary.json", {"mode": client.mode, "status": result.status, **result.resources})
    seal_run(directory)
    return saved


def other_verified(selection):
    """Separate, unranked shelf of submitted snapshot trips outside the display set."""
    return [dict(index=i, reason=item["reason"], plan=selection["pool"][i],
                 cost_minor=row["cost"], walking_minutes=row["walking"],
                 dominated_by=item.get("dominator"))
            for item in selection["rejected"] if item["reason"] in ("dominated", "limit")
            for i in [item["index"]] for row in [selection["checks"][i]] if row["snapshot"]]


def _evaluate(dataset, request, result, profile, evidence, limit, snapshot_policy=None, details=None,
              quality_version=None, legacy_sources=False, pareto_version=None):
    if isinstance(profile, PrivateProfile):
        from .evaluator_v2 import EvaluatorV2
        from .checks.snapshot_feasibility import POLICIES
        if snapshot_policy not in POLICIES:
            raise ValueError("Expected frozen Helsinki policy")
        evaluator = EvaluatorV2(dataset.catalogs, request, evidence, policy=snapshot_policy,
                                quality_version=quality_version, legacy_sources=legacy_sources, pareto_version=pareto_version)
        public = profile.public
        if details is not None:
            for topic, value in details["revealed"].items():
                if jsonable(profile.answers().get(topic)) != jsonable(value):
                    raise ValueError("Disclosure differs from sealed profile")
                public = disclose(public, topic, value)
            if details["selection_v2"] is not None:
                repeated = evaluator.select(details["submitted_plans"], public, limit)
                if "reporting_version" in result["resources"]:
                    from .experiment_contract import report_counts
                    counts = report_counts(repeated, details["submitted_plans"])
                    if any(result["resources"].get(k) != v for k, v in counts.items()):
                        raise ValueError("V2 submission counts differ on replay")
                if "other_verified" in details and digest(details["other_verified"]) != digest(other_verified(repeated)):
                    raise ValueError("Additional verified trips differ on replay")
                if digest(repeated) != digest(details["selection_v2"]):
                    raise ValueError("Public selection differs on replay")
                if (result["snapshot_plans"] or result["status"] not in {"budget_exhausted", "resource_limit", "error"}) and (
                        result["snapshot_plans"] != repeated["final"]):
                    raise ValueError("Displayed v2 plans differ from selection")
        report = evaluator.evaluate(result["snapshot_plans"], profile, limit=limit, public=public,
                                    status=result["status"])
        report.update(run_id=result["run_id"], scenario_id=request.id, architecture=result["architecture"],
                      mode=result["mode"], evaluation_mode=VERSION, resources=result["resources"])
        return report
    report = Evaluator().evaluate(dataset.catalogs, request, result, profile, route_evidence=evidence, alternative_limit=limit,
                                  legacy_sources=legacy_sources)
    if snapshot_policy:
        checked = []
        for plan in result.get("snapshot_plans", []):
            strict = validate_trip(dataset.catalogs, request, plan, route_evidence=evidence, legacy_sources=legacy_sources).to_dict()
            checked.append(assess_snapshot(dataset.catalogs, request, plan, strict, snapshot_policy))
        report["snapshot_feasibility"] = {"policy": snapshot_policy, "passed_count": sum(r["status"] == "passed" for r in checked),
                                          "plans": checked}
    return report


def replay_helsinki_run(directory, config, profile=None):
    directory = Path(directory)
    if not verify_run(directory):
        raise ValueError("Helsinki run artifacts are incomplete or changed")
    manifest = read_json(directory / "manifest.json")
    if "experiment_contract" in manifest or "experiment_contract" in config:
        from .experiment_contract import settings
        expected = settings(config, manifest["architecture"])
        expected.update(model=_model_settings(config["llm"]), limits=jsonable(Limits(**config["limits"])),
                        cache_policy="cold_per_run", alternative_limit=config["alternative_limit"],
                        workflow_contract=config["workflow_contract"], diagnostic_profile=config["diagnostic_profile"])
        if "interface_version" in manifest:
            expected["interface_version"] = "planning_evidence_v2"
        if "event_contract" in manifest:
            from .event_contract import VERSION as event_version
            expected["event_contract"] = event_version
        if "schedule_quality" in config:
            from .temporal import ScheduleQuality
            expected["schedule_quality"] = jsonable(ScheduleQuality(**config["schedule_quality"]))
        if "branching" in config:
            from .architectures.sequential_pool import BranchLimits, Recovery
            from .experiment_contract import PlanningLimits
            cls = BranchLimits if manifest["architecture"] == "workflow" else PlanningLimits
            expected["branching"] = jsonable(cls(**config["branching"]))
            if "recovery" in config:
                expected["recovery"] = jsonable(Recovery(**config["recovery"]))
        if "llm_accounting" in manifest:
            expected["llm_accounting"] = "logical_turns_v1"
        if "assignment_limits" in expected and "llm_accounting" not in manifest:
            # Sealed TASK_37–41 artifacts used physical per-assignment counters.
            expected["assignment_limits"] = {
                role: dict(tools=cap["tools"], llm_attempts=cap["llm_calls"])
                for role, cap in expected["assignment_limits"].items()}
        if any(manifest.get(k) != v for k, v in expected.items()):
            raise ValueError("Replay protocol differs from sealed run")
    if manifest.get("run_kind") != "helsinki_pilot":
        raise ValueError("Expected a Helsinki pilot run")
    dataset, request = load_pilot_case(config, manifest["scenario_id"])
    if manifest.get("evaluator_version") is not None:
        if isinstance(profile, dict):
            profile = parse_private(profile)
        if (manifest["evaluator_version"] != VERSION or manifest["feature_dictionary"] != DICTIONARY
                or not isinstance(profile, PrivateProfile)):
            raise ValueError("Replay requires the matching private profile and evaluator version")
    elif profile is None and (manifest["model"].get("provider") == "ollama" or
                            manifest.get("diagnostic_profile") == "public_preferences"):
        profile = {"weights": public_weights(request, {}), "answers": {}}
    if not isinstance(profile, PrivateProfile):
        validate_profile(profile)
    if manifest.get("snapshot_feasibility_policy") != config.get("snapshot_feasibility_policy"):
        raise ValueError("Snapshot feasibility policy differs from the sealed run")
    access = ROOT / config["routing_access"]
    for key, value in (("snapshot_hash", dataset.catalogs), ("snapshot_manifest_hash", dataset.manifest),
                       ("request_hash", request), ("profile_hash", profile), ("routing_access_hash", read_json(access))):
        if manifest[key] != digest(value):
            raise ValueError("Saved input hash differs: " + key)
    locations = dataset.locations.with_additional(LocationCatalog.load(access))
    store = RouteStore(directory / "routes.sqlite", read_only=True)
    if manifest.get("implementation_version") in {"simple_mas_v1", "simple_mas_v2", "blackboard_v1"}:
        from .architectures.simple_mas import verify_receipts
        verify_receipts(directory, manifest, store)
    evidence = RouteEvidence(store, locations, dataset.manifest, dataset.fares)
    if list(store.ids()) != read_json(directory / "route_index.json")["route_ids"]:
        raise ValueError("Saved route index differs")
    result = read_json(directory / "result.json")
    details = read_json(directory / "candidates.json") if isinstance(profile, PrivateProfile) else None
    if manifest.get("experiment_contract") and details is not None:
        from .run_audit import verify_journal
        if manifest["graph"] != dataset.manifest["routing"] or manifest["snapshot_id"] != request.snapshot_id:
            raise ValueError("Saved graph or snapshot identity differs")
        verify_journal(directory, manifest, profile, result, details)
    report = _evaluate(dataset, request, result, profile, evidence,
                       manifest["alternative_limit"], manifest.get("snapshot_feasibility_policy"), details,
                       manifest.get("quality_version"), legacy_sources="duration_policy" not in manifest,
                       pareto_version=manifest.get("pareto_version"))
    if "scoring_version" not in manifest:
        return report
    return score_outcomes(report, manifest["limits"], version=manifest["scoring_version"])


def local_helsinki_run(config, architecture, scenario_id, split, run_id):
    from .ollama import LOCAL_PRICING, OllamaClient

    if split != "dev":
        raise ValueError("Ollama Helsinki diagnostics are restricted to development scenarios")
    if config.get("private_profiles") is not None:
        raise ValueError("No hidden preferences in the local diagnostic")
    _, request = load_pilot_case(config, scenario_id)
    profile = {"weights": public_weights(request, {}), "answers": {}}
    run_id = run_id or f"{scenario_id}-{architecture}-ollama-{uuid.uuid4().hex[:8]}"
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        raise ValueError("Invalid run ID")
    client = OllamaClient(config["llm"])
    return persist_helsinki_run(ROOT / config["runs_dir"] / run_id, config, architecture, scenario_id,
                                 client, profile, pricing=LOCAL_PRICING)


def real_helsinki_run(config, architecture, scenario_id, split, run_id, *, allow_api=False):
    """Entry only after the parent command has checked explicit API authorization."""
    if not allow_api or not config["llm"].get("api_enabled"):
        raise APIUnavailable("Helsinki live requests require explicit authorization and an enabled API profile")
    if split != "dev":
        raise ValueError("The Helsinki pilot has development smoke cases only")
    if not config.get("private_profiles"):
        raise ValueError("A private evaluation profile file must be configured for a real pilot")
    if Limits(**config.get("limits", {})).cost_usd is None:
        raise ValueError("Set a positive per-run cost_usd limit before real runs")
    profile = read_json(ROOT / config["private_profiles"])[scenario_id]
    pricing = validate_pricing(config, read_json(ROOT / config["pricing"]))
    run_id = run_id or f"{scenario_id}-{architecture}-{uuid.uuid4().hex[:8]}"
    if not re.fullmatch(r"[A-Za-z0-9_-]+", run_id):
        raise ValueError("Invalid run ID")
    client = OpenAIClient(config["llm"], allow_api=allow_api)
    return persist_helsinki_run(ROOT / config["runs_dir"] / run_id, config, architecture, scenario_id, client, profile, pricing=pricing)
