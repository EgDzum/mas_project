"""Shared 40k protocol and verified reasoning accounting. No outbound traffic."""
from copy import deepcopy
import json
import unittest
from unittest.mock import patch

from src.contracts import read_json
from src.experiment_contract import COMMON_LIMITS, settings
from src.experiments import load_config
from src.llm import input_reservations, load_tokenizer
from src.runtime import LimitExceeded, Limits, Runtime
from tests import test_blackboard as board
from tests import test_openrouter_helsinki as wire
from tests.routing_support import ROOT


def config(label, size=40):
    return load_config(ROOT/f"configs/helsinki.openrouter-{label}-gpt54-{size}k.toml")


class CommonLimitsTests(unittest.TestCase):
    def test_equal_limits_frozen_profiles(self):
        runner = wire.runner
        for label in ("pool-v2", "single-v4", "mas-v2", "blackboard-v1"):
            current, old = config(label), config(label, 27)
            limits = dict(old["limits"], tools=70, llm_attempts=40, input_tokens=250000,
                          output_tokens=40000, cost_usd=1.20, seconds=900)
            self.assertEqual(current, dict(old, limits=limits))
            role = current["architecture"]
            before = settings(old, role)
            after = settings(current, role)
            self.assertEqual(before.get("assignment_limits"), after.get("assignment_limits"))
            self.assertNotIn("reservation_policy", before)
            self.assertEqual(after["reservation_policy"], "verified_reasoning_v1")
            runner.check_profile(current)
            run = runner.RUNS_40K[role]
            runner._apply_cost_cap(current, run, runner.PROBE54, 1.20)
            for args in ((run, runner.PROBE54, 1.21), (run, None, 1.20), (runner.BOARD54, runner.PROBE54, 1.20)):
                with self.assertRaises(ValueError):
                    runner._apply_cost_cap(current, *args)
            with patch.dict(current["limits"], tools=71), self.assertRaises(ValueError):
                runner.check_profile(current)

    def test_verified_cost(self):
        enc = load_tokenizer("o200k_base")
        details = [dict(type="reasoning.summary", summary="observable"*200),
                   dict(type="reasoning.encrypted", format="openai-responses-v1", data="abc123"*5000)]
        msg = dict(role="assistant", reasoning_details=details)
        payload = dict(model="openai/gpt-5.4", messages=[msg, msg, dict(role="user", content="музей"*500)])
        original = deepcopy(payload)
        response = dict(kind="llm_response", provider_upstream="OpenAI", model=payload["model"],
                        actor="logistics", parent_id=10, run_id="pilot",
                        usage=dict(reasoning_tokens=500, output_tokens=900, provider_cost_usd=.02),
                        raw=dict(choices=[dict(message=msg)]))
        paid = dict(kind="llm_usage_accounted", actor="logistics", parent_id=10, run_id="pilot")
        def reserve(events, data=payload):
            return input_reservations(data, enc, events=events, verified_cost=True)
        old = input_reservations(payload, enc, events=[response, paid])
        new = reserve([response, paid])
        self.assertEqual(payload, original)
        self.assertEqual(old[0], new[0])
        self.assertEqual(new[1], old[1]-60000+1250)
        self.assertGreaterEqual(new[1], new[0])
        full = input_reservations(payload, enc)
        for events in ([response], [paid, response], [response, dict(paid, parent_id=9)],
                       [response, dict(paid, run_id="other")], [dict(response, provider_upstream="other"), paid],
                       [dict(response, usage=dict(response["usage"], reasoning_tokens=None)), paid],
                       [dict(response, usage=dict(response["usage"], provider_cost_usd=None)), paid]):
            self.assertEqual(reserve(events), full)
        altered = deepcopy(payload)
        altered["messages"][0]["reasoning_details"][1]["data"] += "x"
        for other in (altered, dict(payload, model="openai/gpt-4.1")):
            self.assertEqual(reserve([response, paid], other), input_reservations(other, enc))
        self.assertEqual(input_reservations(payload, events=[response, paid], verified_cost=True),
                         input_reservations(payload))
        rt = Runtime("cost", limits=Limits(**COMMON_LIMITS), pricing=read_json(ROOT/config("mas-v2")["pricing"]))
        rt.counts.update(cost_usd=1.10)
        with self.assertRaisesRegex(LimitExceeded, "cost_reservation"):
            rt.reserve_llm(new[0], monetary_input_tokens=new[1])
        self.assertEqual(rt.counts["llm_attempts"], 0)

    @unittest.skipUnless(wire.import_sdk, "SDK required")
    def test_new_runtime_sdk_and_sealed_replay(self):
        team = board.BoardTests("test_sdk")
        self.addCleanup(team.doCleanups)
        team.setUp()
        team.cfg = config("blackboard-v1")
        team.test_sdk()
        root = team.home/"run"
        manifest = read_json(root/"manifest.json")
        self.assertEqual(manifest["limits"], COMMON_LIMITS)
        self.assertEqual(manifest["reservation_policy"], "verified_reasoning_v1")
        events = [json.loads(line) for line in (root/"events.jsonl").read_bytes().splitlines()]
        requests = [r for r in events if r["kind"] == "llm_request"]
        self.assertTrue(any(r["monetary_input_tokens"] < r["context_input_bound"] for r in requests))
        for req in requests:
            self.assertGreaterEqual(req["monetary_input_tokens"], req["estimated_global_input_tokens"])
            self.assertEqual(req["reserved_output_tokens"], 9000)

    def test_recorded_stops_fit_under_new_limits(self):
        for label, inputs, outputs, cost, estimate, bound in [
                ("mas-v2", 95439, 10434, .3951075, 18762, 47482),
                ("blackboard-v1", 47954, 10827, .28229, 33362, 121770)]:
            for size in (27, 40):
                cfg = config(label, size)
                rt = Runtime("reserve", limits=Limits(**cfg["limits"]), pricing=read_json(ROOT/cfg["pricing"]))
                rt.counts.update(input_tokens=inputs, output_tokens=outputs, cost_usd=cost)
                if size == 27:
                    reason = "token_reservation" if label == "mas-v2" else "cost_reservation"
                    with self.assertRaisesRegex(LimitExceeded, reason):
                        rt.reserve_llm(estimate, monetary_input_tokens=bound)
                else:
                    self.assertEqual(rt.reserve_llm(estimate, monetary_input_tokens=bound), 9000)
