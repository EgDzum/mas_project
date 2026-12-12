"""Versioned scoring of independently reviewed Helsinki v2 final outputs."""
from math import isfinite
from statistics import mean

from .evaluator_v2 import KS, THRESHOLD
from .profiles_v2 import VERSION


PREVIOUS_SCORING = "helsinki-outcomes-2.1"
SCORING = "helsinki-outcomes-2.2"
EXCLUDED = {"StrictFeasible@1"}
NORMAL = {"completed", "strict_valid", "snapshot_feasible", "no_feasible_plan"}


def budget_issue(resources, limits):
    if resources.get("limits") != limits:
        raise ValueError("Resource limits differ from manifest")
    if any(resources.get(k) is not True for k in ("usage_complete", "token_usage_complete")):
        return "incomplete_usage"
    for key in ("llm_attempts", "input_tokens", "output_tokens", "tools", "tool_attempts",
                "questions", "valhalla_http_attempts", "seconds", "cost_usd"):
        cap = limits["tools" if key == "tool_attempts" else key]
        used = resources.get(key)
        if type(used) not in (int, float) or not isfinite(used) or used < 0:
            return "invalid_usage:" + key
        if cap is not None and used > cap:
            return "over_limit:" + key
    return None


def comparison_metrics(metrics):
    return {k: v for k, v in metrics.items() if k not in EXCLUDED}


def score_outcomes(review, limits, *, version=SCORING):
    """Apply only after v2 validation, public selection and final-plan checks."""
    if review["version"] != VERSION or "scoring_version" in review:
        raise ValueError("Expected unmodified Helsinki v2 evaluation")
    status = review["status"]
    limited = status in {"resource_limit", "budget_exhausted"}
    issue = budget_issue(review["resources"], limits)
    eligible = issue is None and (limited or status in NORMAL)
    process = dict(completed=status in NORMAL, resource_limit=limited, error=status == "error",
                   other_stop=status not in NORMAL and not limited and status != "error",
                   budget_issue=issue, delivered=bool(review["rows"]), eligible=eligible)
    metrics = review["metrics"].copy()
    for mode in ("strict", "snapshot"):
        for k in KS:
            scores = [row[mode+"_utility"] for row in review["rows"][:k]
                      if eligible and row[mode] and not row[mode+"_duplicate"]]
            lower = max((u["lower"] for u in scores), default=0.)
            upper = max((u["upper"] for u in scores), default=0.)
            for name, value in dict(Feasible=bool(scores), Success=lower >= THRESHOLD,
                                    Utility=lower, UtilityUpper=upper,
                                    Uncertain=lower < THRESHOLD <= upper,
                                    UnknownMass=mean(u["unknown_mass"] for u in scores) if scores else None).items():
                metrics[f"{mode.title()}{name}@{k}"] = value
    if version == PREVIOUS_SCORING:
        return dict(review, scoring_version=version, process=process, metrics=metrics,
                    legacy_metrics=review["metrics"])
    if version != SCORING:
        raise ValueError("Unsupported scoring version")
    return dict(review, scoring_version=version, process=process, metrics=comparison_metrics(metrics),
                legacy_metrics=comparison_metrics(review["metrics"]))
