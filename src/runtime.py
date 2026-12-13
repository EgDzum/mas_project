"""Run-wide resource accounting and append-only action tracing."""
from __future__ import annotations
from dataclasses import dataclass, asdict
from datetime import datetime, timezone
from pathlib import Path
import json
import math
import threading
import time

from .contracts import jsonable


class AssignmentReserve(RuntimeError):
    """A retry would consume physical attempts protected for later roles."""


class LimitExceeded(RuntimeError):
    pass


@dataclass
class Limits:
    llm_attempts: int = 40
    input_tokens: int = 150000
    output_tokens: int = 30000
    tools: int = 100
    questions: int = 3
    seconds: int = 600
    max_output_tokens: int = 4000
    cost_usd: float | None = None
    valhalla_http_attempts: int = 120
    search_page_size: int = 3

    def __post_init__(self):
        if type(self.search_page_size) is not int or not 1 <= self.search_page_size <= 20:
            raise ValueError("search_page_size must be an integer from 1 to 20")
        for key in ("llm_attempts", "input_tokens", "output_tokens", "tools", "questions", "valhalla_http_attempts"):
            if type(getattr(self, key)) is not int or getattr(self, key) < 0:
                raise ValueError(f"{key} must be a nonnegative integer")
        if self.questions > 3:
            raise ValueError("At most three questions per run")
        if type(self.seconds) not in {int, float} or not math.isfinite(self.seconds) or self.seconds <= 0:
            raise ValueError("seconds must be positive and finite")
        if type(self.max_output_tokens) is not int or self.max_output_tokens <= 0:
            raise ValueError("max_output_tokens must be positive")
        if self.cost_usd is not None and (type(self.cost_usd) not in {int, float} or not math.isfinite(self.cost_usd) or self.cost_usd <= 0):
            raise ValueError("cost_usd must be positive and finite")


class Runtime:
    def __init__(self, run_id, path=None, limits=None, pricing=None):
        self.run_id = run_id
        self.path = Path(path) if path else None
        self.limits = limits or Limits()
        self.protected_attempts = 0
        self.pricing = pricing or {}
        self.schedule_quality = None
        self.branch_limits = None
        if self.pricing:
            rates = [self.pricing.get(k) for k in ("input_per_million", "cached_input_per_million", "output_per_million")]
            if any(type(v) not in {int, float} or not math.isfinite(v) or v < 0 for v in rates):
                raise ValueError("Pricing must contain finite nonnegative rates")
        self.started = time.monotonic()
        self.events = []
        self.lock = threading.RLock()
        self.counts = dict(llm_calls=0, llm_attempts=0, input_tokens=0, cached_input_tokens=0,
                           output_tokens=0, tools=0, questions=0, errors=0, cost_usd=0.0, usage_complete=True,
                           token_usage_complete=True, tool_attempts=0, invalid_tool_attempts=0)

    def planning_attempt(self, key, amount=1):
        if type(amount) is not int or amount < 1:
            raise ValueError("Expected a positive planning charge")
        with self.lock:
            if self.branch_limits:
                self.check()
                if self.counts.get(key, 0) + amount > getattr(self.branch_limits, key):
                    raise LimitExceeded(key)
            self.counts[key] = self.counts.get(key, 0) + amount

    def question_attempt(self):
        with self.lock:
            self.counts["question_attempts"] = self.counts.get("question_attempts", 0) + 1

    def attempt_tool(self):
        with self.lock:
            self.check()
            if self.counts["tool_attempts"] >= self.limits.tools or self.counts["tools"] >= self.limits.tools:
                raise LimitExceeded("tools")
            self.counts["tool_attempts"] += 1

    def check(self):
        if not self.counts["token_usage_complete"]:
            raise LimitExceeded("unknown_billable_usage")
        if time.monotonic() - self.started >= self.limits.seconds:
            raise LimitExceeded("wall_time")
        for key in ("llm_attempts", "input_tokens", "output_tokens", "tools", "questions"):
            if self.counts[key] > getattr(self.limits, key):
                raise LimitExceeded(key)
        if self.limits.cost_usd is not None and not self.counts["usage_complete"]:
            raise LimitExceeded("unknown_billable_usage")
        if self.limits.cost_usd is not None and self.counts["cost_usd"] >= min(
                self.limits.cost_usd, getattr(self, "batch_share", self.limits.cost_usd)):
            raise LimitExceeded("cost_usd")

    def consume(self, resource, amount=1):
        with self.lock:
            self.check()
            if self.counts.get(resource, 0) + amount > getattr(self.limits, resource):
                raise LimitExceeded(resource)
            self.counts[resource] = self.counts.get(resource, 0) + amount

    def routing_attempt(self, action, attempt, timeout):
        self.consume("valhalla_http_attempts")
        with self.lock:
            key = "valhalla_http_" + ("matrix" if action == "sources_to_targets" else action)
            self.counts[key] = self.counts.get(key, 0) + 1
            self.counts.setdefault("valhalla_http_retries", 0)
            self.counts["valhalla_http_retries"] += int(attempt > 1)
        self.event("routing", "valhalla_http_attempt", action=action, attempt=attempt)
        remaining = self.limits.seconds - (time.monotonic() - self.started)
        if remaining <= 0:
            raise LimitExceeded("wall_time")
        return min(timeout, remaining)

    def routing_cache_hit(self):
        with self.lock:
            self.counts["route_cache_hits"] = self.counts.get("route_cache_hits", 0) + 1
            self.event("routing", "route_cache_hit")

    def routing_tool_call(self, name):
        with self.lock:
            self.counts["routing_tools"] = self.counts.get("routing_tools", 0) + 1
            counter = "routing_" + name + "_calls"
            self.counts[counter] = self.counts.get(counter, 0) + 1

    def reserve_llm(self, input_tokens, *, actor="llm", monetary_input_tokens=None, output_ceiling=None):
        with self.lock:
            try:
                return self._reserve_llm(input_tokens, monetary_input_tokens, output_ceiling)
            except LimitExceeded as exc:
                self.event(actor, "llm_reservation_rejected", budget="global", reason=str(exc),
                           estimated_input_tokens=input_tokens, used_input_tokens=self.counts["input_tokens"],
                           monetary_input_tokens=monetary_input_tokens,
                           remaining_input_tokens=self.limits.input_tokens - self.counts["input_tokens"],
                           remaining_output_tokens=self.limits.output_tokens - self.counts["output_tokens"],
                           llm_attempts=self.counts["llm_attempts"], cost_limit_usd=self.limits.cost_usd,
                           accounted_cost_usd=self.counts["cost_usd"])
                raise

    def _reserve_llm(self, input_tokens, monetary_input_tokens, output_ceiling):
        self.check()
        output = min(self.limits.max_output_tokens, self.limits.output_tokens - self.counts["output_tokens"])
        if output_ceiling is not None:
            output = min(output, output_ceiling)
        if output <= 0 or self.counts["input_tokens"] + input_tokens > self.limits.input_tokens:
            raise LimitExceeded("token_reservation")
        if self.limits.cost_usd is not None:
            if not self.pricing:
                raise ValueError("Pricing required for monetary limit")
            input_rate = max(self.pricing["input_per_million"], self.pricing["cached_input_per_million"])
            billed_input = input_tokens if monetary_input_tokens is None else monetary_input_tokens
            reserve = (billed_input * input_rate + output * self.pricing["output_per_million"]) / 1e6
            ceiling = min(self.limits.cost_usd, getattr(self, "batch_share", self.limits.cost_usd))
            if self.counts["cost_usd"] + reserve > ceiling:
                raise LimitExceeded("cost_reservation")
        self.consume("llm_attempts")
        return output

    def record_usage(self, usage):
        if not isinstance(usage, dict) or any(type(usage.get(k)) is not int or usage[k] < 0 for k in ("input_tokens", "output_tokens")):
            self.mark_unknown_usage()
            return
        incoming, outgoing = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
        details = usage.get("input_tokens_details") or {}
        cached = details.get("cached_tokens", 0) if isinstance(details, dict) else None
        if cached is None and "reasoning_tokens" in usage:
            self.counts["cached_input_tokens"] = None
            cached = 0  # Reserve all input at the uncached rate when the breakdown is unknown.
        if type(cached) is not int or not 0 <= cached <= incoming:
            self.mark_unknown_usage()
            return
        self.counts["input_tokens"] += incoming
        self.counts["output_tokens"] += outgoing
        if "reasoning_tokens" in usage:
            for key in ("reasoning_tokens", "visible_output_tokens"):
                old, count = self.counts.get(key, 0), usage.get(key)
                self.counts[key] = old + count if old is not None and count is not None else None
        if self.counts["cached_input_tokens"] is not None:
            self.counts["cached_input_tokens"] += cached
        if self.pricing:
            estimate = ((incoming-cached)*self.pricing["input_per_million"] + cached*self.pricing["cached_input_per_million"] + outgoing*self.pricing["output_per_million"]) / 1e6
            if "reasoning_tokens" in usage:
                self.counts["estimated_cost_usd"] = self.counts.get("estimated_cost_usd", 0) + estimate
            cost = usage.get("provider_cost_usd")
            if type(cost) in {int, float} and math.isfinite(cost) and cost >= 0:
                self.counts["reported_provider_cost_usd"] = self.counts.get("reported_provider_cost_usd", 0) + cost
                self.counts["provider_cost_reports"] = self.counts.get("provider_cost_reports", 0) + 1
                estimate = max(estimate, cost)
            self.counts["cost_usd"] += estimate
        else:
            self.counts["usage_complete"] = False
        self.check()

    def mark_unknown_usage(self):
        self.counts["usage_complete"] = False
        self.counts["token_usage_complete"] = False
        self.check()

    def event(self, actor, kind, **payload):
        with self.lock:
            value = {"run_id": self.run_id, "seq": len(self.events)+1,
                     "at": datetime.now(timezone.utc).isoformat(), "actor": actor, "kind": kind,
                     "parent_id": payload.pop("parent_id", None), **jsonable(payload)}
            self.events.append(value)
            if self.path:
                self.path.parent.mkdir(parents=True, exist_ok=True)
                with self.path.open("a", encoding="utf-8") as stream:
                    stream.write(json.dumps(value, ensure_ascii=False) + "\n")
            return value["seq"]

    def summary(self):
        return {**self.counts, "cost_usd": self.counts["cost_usd"] if self.counts["usage_complete"] else None,
                "seconds": time.monotonic()-self.started, "limits": asdict(self.limits)}
