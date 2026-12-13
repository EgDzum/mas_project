"""Separate live sessions and fail-closed cross-process accounting."""

import json
import os
import sqlite3
import tomllib
from contextlib import closing, contextmanager
from datetime import UTC, datetime
from decimal import Decimal
from dataclasses import replace
import time
from pathlib import Path
from uuid import uuid4

from src.llm import OpenAIClient
from src.runtime import LimitExceeded, Limits, Runtime

ROOT = Path(__file__).resolve().parents[1]
HOME = ROOT / "runs/live"
CAP = 200_000_000  # USD nanodollars


def utc():
    return datetime.now(UTC).isoformat()


def save(file, value):
    tmp = file.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(value, ensure_ascii=False, indent=2, allow_nan=False),
        encoding="utf-8",
    )
    tmp.replace(file)


def load(file):
    return json.loads(file.read_bytes())


def session():
    d = HOME / uuid4().hex[:16]
    d.mkdir(parents=True)
    return d


class LiveClient(OpenAIClient):
    search = False

    def payload(self, messages, tools, schema, maximum):
        p = super().payload(messages, tools, schema, maximum)
        body = p["extra_body"]
        body["provider"] = dict(
            body["provider"], max_price={"prompt": 0.02, "completion": 0.5}
        )
        if self.search:
            p["extra_body"]["plugins"] = [
                {"id": "web", "engine": "parallel", "mode": "fast", "max_results": 4}
            ]
        return p

    def _decode_reply(self, response, value, usage):
        reply = super()._decode_reply(response, value, usage)
        if self.search:
            self.citations = [
                a["url_citation"]
                for a in value["choices"][0]["message"].get("annotations") or []
                if "url_citation" in a
            ]
            self.links = [
                a["url_citation"]["url"]
                for a in value["choices"][0]["message"].get("annotations") or []
                if "url_citation" in a
            ]
        return reply


class LiveRuntime(Runtime):
    search = False

    # Only switch at the boundary between a completed planner pass and research.
    # Monetary counters remain cumulative, including fees and unknown usage.
    shared = (
        "cost_usd",
        "usage_complete",
        "token_usage_complete",
        "provider_cost_reports",
        "reported_provider_cost_usd",
        "estimated_cost_usd",
    )
    web = None

    def split(self, *, extended=False):
        if self.web is not None:
            raise RuntimeError("Research quota already allocated")
        limits = replace(self.limits, questions=0, max_output_tokens=2400)
        if extended:
            limits = replace(
                limits,
                llm_attempts=160,
                input_tokens=960000,
                output_tokens=96000,
                tools=180,
                seconds=1800,
            )
        self.web = LiveRuntime(self.run_id, limits=limits, pricing=self.pricing)
        self.web.seconds = 0.0
        self.web.spent = 0.0
        self.web.closed = False
        self.web.active = False

    def can_research(self):
        w = self.web
        return bool(
            w
            and not w.active
            and not w.closed
            and w.counts["llm_attempts"] + 3 < w.limits.llm_attempts
            and w.counts["tools"] < w.limits.tools
            and w.seconds < w.limits.seconds
            and self.counts["cost_usd"] + 0.026 <= self.limits.cost_usd
        )

    @contextmanager
    def research(self):
        w = self.web
        if w is None or w.active or w.closed:
            raise LimitExceeded("research_closed")
        self.check()
        w.active = True
        start = time.monotonic()
        before = self.counts["cost_usd"]
        planning = self.counts, self.limits, self.started
        self.counts, self.limits, self.started = w.counts, w.limits, start - w.seconds
        for key in self.shared:
            if key in planning[0]:
                self.counts[key] = planning[0][key]
        try:
            self.event("web", "research_start")
            self.check()
            yield
        except LimitExceeded:
            w.closed = True
            raise
        finally:
            elapsed = time.monotonic() - start
            w.seconds += elapsed
            w.spent += self.counts["cost_usd"] - before
            self.counts, self.limits, self.started = planning
            self.started += elapsed
            for key in self.shared:
                if key in w.counts:
                    self.counts[key] = w.counts[key]
            w.active = False
            self.event("web", "research_end", exhausted=w.closed, seconds=elapsed)

    def accounting(self):
        result = self.summary()
        if self.web is None:
            return result
        w = self.web
        metrics = (
            "llm_attempts",
            "llm_calls",
            "input_tokens",
            "output_tokens",
            "cached_input_tokens",
            "reasoning_tokens",
            "visible_output_tokens",
            "tools",
            "tool_attempts",
            "invalid_tool_attempts",
            "searches",
            "errors",
            "transitous_http_attempts",
            "transitous_cache_hits",
        )
        result["phases"] = {}
        for name, runtime, seconds, spent in (
            ("planning", self, result["seconds"], self.counts["cost_usd"] - w.spent),
            ("research", w, w.seconds, w.spent),
        ):
            result["phases"][name] = dict(
                {k: runtime.counts.get(k, 0) for k in metrics},
                seconds=seconds,
                accounted_usd=spent,
                limits=runtime.summary()["limits"],
            )
        for k in metrics:
            x, y = self.counts.get(k, 0), w.counts.get(k, 0)
            result[k] = None if x is None or y is None else x + y
        result["seconds"] += w.seconds
        result["limits"] = {"shared_cost_usd": self.limits.cost_usd}
        return result

    def reserve_llm(self, *args, **kwargs):
        # Search can add unseen tokens. Reserve full 1M context + output + search.
        if self.search and self.counts["cost_usd"] + 0.026 > self.limits.cost_usd:
            raise LimitExceeded("web_search_reserve")
        return super().reserve_llm(*args, **kwargs)

    def record_usage(self, usage):
        if self.search:
            self.counts["searches"] = self.counts.get("searches", 0) + 1
            # Protect against plugin fees not itemized in the response.
            self.counts["cost_usd"] += 0.001
        super().record_usage(usage)


def client():
    if not os.getenv("OPENROUTER_API_KEY") and (ROOT / ".env").is_file():
        for line in (ROOT / ".env").read_text(encoding="utf-8-sig").splitlines():
            k, _, v = line.partition("=")
            if k.strip().removeprefix("export ") == "OPENROUTER_API_KEY":
                os.environ["OPENROUTER_API_KEY"] = v.strip().strip("'\"")
                break
    cfg = tomllib.loads((ROOT / "configs/llm.openrouter-flash.toml").read_text())
    if (
        cfg["base_url"] != "https://openrouter.ai/api/v1"
        or cfg["model"] != "deepseek/deepseek-v4.1-flash-1017"
        or cfg["generation"] != {"reasoning": {"enabled": False}}
        or cfg["provider_routing"]["only"] != ["relace/prime"]
        or not cfg["diagnostic_wire_checks"]
    ):
        raise ValueError("Unexpected provider profile")
    return LiveClient(cfg, allow_api=True)


@contextmanager
def funded(d, usd, *, planning=False):
    """Reserve before sending. Interrupted/uncosted jobs keep their full share."""
    money = Decimal(str(usd))
    if not money.is_finite() or not 0 < money <= Decimal(".20"):
        raise ValueError("Invalid budget")
    share = int(money * 10**9)
    if share < 1:
        raise ValueError("Budget below accounting precision")
    pricing = load(ROOT / "configs/pricing.openrouter-flash.json")
    if (
        pricing["input_per_million"],
        pricing["output_per_million"],
        pricing["cached_input_per_million"],
    ) != (0.02, 0.5, 0.015):
        raise ValueError("Unexpected rates")
    llm = client()
    limits = Limits(
        cost_usd=share / 1e9,
        llm_attempts=40,
        input_tokens=400000,
        output_tokens=40000,
        tools=70,
        seconds=900,
        max_output_tokens=9000 if planning else 2400,
        valhalla_http_attempts=450,
        search_page_size=6,
    )
    rt = LiveRuntime(d.name, d / "events.jsonl", limits, pricing)
    with closing(sqlite3.connect(HOME / "budget.sqlite", isolation_level=None)) as db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, held INTEGER, settled INTEGER)"
        )
        db.execute("BEGIN IMMEDIATE")
        held = db.execute("SELECT COALESCE(SUM(held),0) FROM jobs").fetchone()[0]
        if held + share > CAP:
            raise ValueError(
                f"Budget remaining USD {(CAP - held) / 1e9:.8f}, requested {money}"
            )
        db.execute("INSERT INTO jobs VALUES (?,?,0)", (d.name, share))
        db.commit()
        try:
            yield llm, rt
        finally:
            r = rt.accounting()
            safe = (
                r["usage_complete"]
                and r["token_usage_complete"]
                and r.get("provider_cost_reports", 0) == r["llm_attempts"]
            )
            if safe:
                amount = int(
                    (Decimal(str(r["cost_usd"])) * 10**9).to_integral_value(
                        rounding="ROUND_CEILING"
                    )
                )
                db.execute(
                    "UPDATE jobs SET held=?,settled=1 WHERE id=?", (amount, d.name)
                )
            total = db.execute("SELECT SUM(held) FROM jobs").fetchone()[0]
            save(d / "usage.json", r)
            print(
                f"USD {r['cost_usd']} | cumulative incl. holds {total / 1e9:.9f}/{CAP / 1e9:.2f}",
                flush=True,
            )
