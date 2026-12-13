"""Offline CSV/JSON aggregation. Test doubles are excluded by default."""
from collections import defaultdict
from pathlib import Path
import csv
import json
from statistics import mean

from .contracts import digest, read_json, write_json


def verified_report(directory, config, profile):
    """Load a single sealed run and bind the independently recomputed evaluation."""
    from .helsinki_runs import replay_helsinki_run
    directory = Path(directory)
    result = replay_helsinki_run(directory, config, profile)
    if digest(result) != digest(read_json(directory / "evaluation.json")):
        raise ValueError("Stored evaluation differs from replay")
    manifest = read_json(directory / "manifest.json")
    if any(result.get(key) != manifest[key] for key in ("run_id", "scenario_id", "architecture", "mode")):
        raise ValueError("Evaluation identity differs from manifest")
    # One architecture per series. The public/private request pair is locked
    # within each scenario, not across unrelated scenarios.
    different = {"run_id", "scenario_id", "request_hash", "profile_hash"}
    series = digest({k: v for k, v in manifest.items() if k not in different})
    # settings() checks the allowed implementation-specific settings on replay.
    # Keep common branch limits, even when Fixed also specifies width/recovery.
    specific = {"run_id", "architecture", "implementation_version", "workflow_contract",
                "configuration_hash", "assignment_limits", "recovery"}
    block = {k: v for k, v in manifest.items() if k not in specific}
    block["branching"] = {k: v for k, v in block.get("branching", {}).items()
                          if k not in {"width", "proposals", "extra_rounds"}}
    evidence = dict(series=series, inputs=digest([manifest["request_hash"], manifest["profile_hash"]]),
                    seal=digest(read_json(directory / "complete.json")), block=digest(block),
                    implementation=manifest.get("implementation_version"))
    evidence["evaluation"] = digest([result, evidence])
    return dict(result, evidence=evidence)


def verify_block(reports):
    """Audit one paired scenario/repeat, without inferring the study design from successes."""
    from .experiment_contract import COMMON_IMPLEMENTATIONS
    if set(reports) != set(COMMON_IMPLEMENTATIONS):
        raise ValueError("A paired block needs four architectures")
    runs, seals, blocks = set(), set(), set()
    for role, result in reports.items():
        if result.get("architecture") != role or result.get("mode") != "real":
            raise ValueError("Block role or mode mismatch")
        _check_runs({(result["scenario_id"], 1): result})
        proof = result["evidence"]
        if proof["implementation"] != COMMON_IMPLEMENTATIONS[role]:
            raise ValueError("Block implementation mismatch")
        runs.add(result["run_id"])
        seals.add(proof["seal"])
        blocks.add(proof["block"])
    if len(runs) != 4 or len(seals) != 4 or len(blocks) != 1:
        raise ValueError("Duplicate run or incompatible paired block")
    return digest({role: reports[role]["evidence"] for role in reports})


def _check_runs(reports):
    ids, seals, series, inputs = set(), set(), set(), {}
    for (sid, _), row in reports.items():
        if row.get("mode") != "real" and "evidence" not in row:
            continue  # unlabelled metric fixtures have no run journal
        proof = row.get("evidence", {})
        run = row.get("run_id")
        if (not run or run in ids or not proof.get("seal") or proof["seal"] in seals
                or not proof.get("series") or not proof.get("inputs")
                or proof.get("evaluation") != digest([{k: v for k, v in row.items() if k != "evidence"},
                                                      {k: v for k, v in proof.items() if k != "evaluation"}])):
            raise ValueError("Duplicate or unverified run. Load each archive through verified_report")
        ids.add(run)
        seals.add(proof["seal"])
        series.add(proof["series"])
        if len(series) != 1 or inputs.setdefault(sid, proof["inputs"]) != proof["inputs"]:
            raise ValueError("Mixed experiment conditions or scenario inputs")


def aggregate_v2(strata, reports, repeats=3, *, verified_refusals=()):
    """One architecture. Keys are (scenario_id, 1-based repeat). Never infer strata from outcomes."""
    from .profiles_v2 import VERSION
    if not strata or set(strata.values()) - {"feasible", "conflict"} or type(repeats) is not int or repeats < 1:
        raise ValueError("Invalid preregistered design")
    expected = {(sid, i) for sid in strata for i in range(1, repeats+1)}
    if set(reports)-expected or set(verified_refusals)-set(reports):
        raise ValueError("Undeclared run or missing certificate source")
    _check_runs(reports)
    if verified_refusals and any(r.get("mode") == "real" for r in reports.values()):
        raise ValueError("A set of run keys cannot certify real-world infeasibility")
    if len({(r.get("architecture"), r.get("mode")) for r in reports.values()}) > 1:
        raise ValueError("Mixed architectures or execution modes")
    from .outcome_metrics import SCORING, PREVIOUS_SCORING, EXCLUDED
    versions = {r.get("scoring_version") for r in reports.values()}
    if len(versions) > 1 or versions - {None, SCORING, PREVIOUS_SCORING}:
        raise ValueError("Mixed or unsupported scoring versions")
    for (sid, i), r in reports.items():
        if r["version"] != VERSION or r.get("scenario_id", sid) != sid:
            raise ValueError("Incompatible evaluation")
        if (sid, i) in verified_refusals and (strata[sid] != "conflict" or r["rows"] or
                                             r["status"] != "no_feasible_plan"):
            raise ValueError("Only independently certified empty refusals are admissible")

    def summary(keys):
        positive = sorted(k for k in keys if strata[k[0]] == "feasible")
        negatives = keys-set(positive)
        metrics = [reports[k]["metrics"] if k in reports else {} for k in positive]
        hits = sum(m.get("SnapshotSuccess@10", False) for m in metrics)
        correct = len(negatives.intersection(verified_refusals))
        values = {name: mean(m.get(name, 0) for m in metrics) if metrics else None
                  for policy in ("Strict", "Snapshot") for k in (1, 5, 10)
                  for field in ("Feasible", "Success", "Utility", "UtilityUpper")
                  for name in [f"{policy}{field}@{k}"] if name not in EXCLUDED}
        feasible = [m["SnapshotUtility@10"] for m in metrics if m.get("SnapshotFeasible@10")]
        extra = {}
        if versions & {SCORING, PREVIOUS_SCORING}:
            observed = [reports[k]["process"] for k in keys if k in reports]
            rates = {name: sum(p[field] for p in observed)/len(keys) for name, field in
                     (("CompletionRate", "completed"), ("ResourceLimitRate", "resource_limit"),
                      ("ErrorRate", "error"), ("OtherStopRate", "other_stop"), ("DeliveryRate", "delivered"))}
            rates["MissingRate"] = (len(keys)-len(observed))/len(keys)
            legacy = {key: sum(reports[k]["legacy_metrics"].get(key, 0) for k in positive if k in reports)
                      / len(positive) if positive else None for key in values}
            extra.update(scoring_version=next(iter(versions)), process=rates, legacy_metrics=legacy)
        return dict(**extra, n=len(keys), missing=len(keys-set(reports)), feasible_n=len(positive),
                    metrics=values, conflict_n=len(negatives),
                    refusal_rate=correct/len(negatives) if negatives else None,
                    all_plan_success=hits/len(keys), all_correct=(hits+correct)/len(keys),
                    snapshot_feasible_only_n=len(feasible),
                    snapshot_feasible_only_mean=mean(feasible) if feasible else None,
                    five_distinct=mean(m.get("SnapshotDistinct@10", 0) >= 5 for m in metrics) if metrics else None)

    first = summary({k for k in expected if k[1] == 1})
    return dict(first=first, all_repeats=summary(expected),
                reaches_80=first["metrics"]["SnapshotSuccess@10"] >= .8 if first["feasible_n"] else None)


def export_runs(runs, output, include_test=False):
    from .outcome_metrics import comparison_metrics
    rows = []
    for path in sorted(Path(runs).glob("*/evaluation.json")):
        value = read_json(path)
        if value["mode"] != "real" and not include_test:
            continue
        rows.append({k: value[k] for k in ("run_id", "scenario_id", "architecture", "mode")} | {
            "evaluation_mode": value.get("evaluation_mode", "strict"), "assumptions_hash": value.get("assumptions_hash")} | {
            k: v for k, v in comparison_metrics(value["metrics"]).items() if not isinstance(v, (list, dict))} |
                    {"trace_file": str(path.parent / "events.jsonl")})
        if "scoring_version" in value:
            rows[-1].update(scoring_version=value["scoring_version"], status=value["status"], **value["process"])
    root = Path(output)
    if len({row["mode"] for row in rows}) > 1:
        raise ValueError("Do not mix real and synthetic results in one report")
    if len({(row["evaluation_mode"], row["assumptions_hash"], row.get("scoring_version")) for row in rows}) > 1:
        raise ValueError("Do not mix evaluation environments in one report")
    write_json(root / "runs.json", rows)
    keys = sorted(set().union(*(r.keys() for r in rows))) if rows else ["run_id", "scenario_id", "architecture", "mode"]
    with (root / "runs.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=keys)
        writer.writeheader()
        writer.writerows(rows)
    return rows


def build_report(source, output):
    rows = read_json(Path(source) / "runs.json")
    modes = {r["mode"] for r in rows}
    environments = {(r.get("evaluation_mode", "strict"), r.get("assumptions_hash"), r.get("scoring_version"))
                    for r in rows}
    if len(environments) > 1:
        raise ValueError("Do not mix evaluation environments in one report")
    if len(modes) > 1:
        raise ValueError("Do not mix real and synthetic results in one report")
    mode = next(iter(modes), "no_data")
    evaluation_mode = next(iter(environments), ("strict", None, None))[0]
    groups = defaultdict(list)
    for row in rows:
        groups[row["architecture"]].append(row)
    metrics = ["success_at_1", "success_at_5", "feasible_at_1", "feasible_at_5", "valid_fraction", "best_utility", "questions", "llm_calls", "llm_attempts", "input_tokens", "output_tokens", "tools", "seconds", "cost_usd", "conflict_correct"]
    summary = []
    for architecture, values in sorted(groups.items()):
        result = {"architecture": architecture, "runs": len(values), "mode": mode, "evaluation_mode": evaluation_mode}
        for key in metrics:
            numbers = [v[key] for v in values if isinstance(v.get(key), (int, float))]
            result[key] = mean(numbers) if numbers else None
            result[f"{key}_n"] = len(numbers)
            result[f"{key}_min"] = min(numbers) if numbers else None
            result[f"{key}_max"] = max(numbers) if numbers else None
        summary.append(result)
    root = Path(output)
    write_json(root / "comparison.json", summary)
    columns = ["architecture", "mode", "evaluation_mode", "runs", *metrics]
    with (root / "comparison.csv").open("w", newline="", encoding="utf-8-sig") as stream:
        writer = csv.DictWriter(stream, fieldnames=columns, extrasaction="ignore")
        writer.writeheader()
        writer.writerows(summary)
    lines = ["# Architecture comparison", "", "No real runs are available." if not rows else ("MOCK / SYNTHETIC. Not evidence of LLM performance." if mode != "real" else "Means are descriptive; inspect scenario-level results and ranges."), "", f"Evaluation environment: {evaluation_mode}. Synthetic assumptions never establish real travel feasibility.", "",
             "| " + " | ".join(columns) + " |", "|" + "---|"*len(columns)]
    for row in summary:
        lines.append("| " + " | ".join(str(round(row[c], 4)) if isinstance(row[c], float) else str(row[c]) for c in columns) + " |")
    (root / "comparison.md").write_text("\n".join(lines)+"\n", encoding="utf-8")
    trace_lines = ["# Saved run traces", "", "REAL" if mode == "real" else "MOCK / SYNTHETIC — no real LLM performance is asserted.", ""]
    chosen = []
    for success in (True, False):
        for row in rows:
            if bool(row.get("success_at_5")) == success and row not in chosen:
                chosen.append(row)
                if sum(bool(r.get("success_at_5")) == success for r in chosen) >= 2:
                    break
    if not chosen:
        trace_lines.append("No real runs are available; no success/failure traces are asserted.")
    for row in chosen:
        trace_lines.extend([f"## {row['run_id']}", "", f"Architecture: {row['architecture']}; Success@5: {row.get('success_at_5')}; best utility: {row.get('best_utility')}", ""])
        path = Path(row["trace_file"])
        if not path.exists():
            trace_lines.append("Trace file missing.")
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            event = json.loads(line)
            if event["kind"] in {"stage", "tool_call", "delegation", "condition_change", "run_error", "invalid_output"}:
                action = event.get("name", event.get("stage", event.get("specialist", "")))
                trace_lines.append(f"- {event['seq']}: {event['actor']} / {event['kind']} / {action}")
        trace_lines.append("")
    (root / "traces.md").write_text("\n".join(trace_lines)+"\n", encoding="utf-8")
    if rows:
        from .charts import bar_chart
        for name in ("success_at_1", "success_at_5", "valid_fraction", "best_utility", "cost_usd", "seconds"):
            values = [(r["architecture"], r[name]) for r in summary if r[name] is not None]
            if values:
                (root / f"{name}.svg").write_text(bar_chart(values, name, mode, evaluation_mode), encoding="utf-8")
    return summary
