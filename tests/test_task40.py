"""No provider calls. HTTP failures are injected through the installed SDK."""
import json
import unittest
from unittest.mock import patch
from copy import deepcopy

from src.architectures.board_view import board_view, restore_view
from src.llm import APIUnavailable
from src.openrouter_402 import delay, IN_FLIGHT
from src.runtime import AssignmentReserve, Runtime, Limits, LimitExceeded
from tests import test_openrouter_helsinki as wire
from tests.test_task39 import config
from tests.routing_support import ROOT


class BoardViewTests(unittest.TestCase):
    def test_roundtrip(self):
        card = dict(id="offer", price=None, evidence_seq=9, name="same", source_url="https://example.org")
        source = dict(card, handoff_id="b1")
        del source["id"]
        record = dict(intent=dict(stops=[dict(key="s1", kind="meal")]), sources={"offer": source},
                      diagnostic=None, events=[["transfer", "route_1"]])
        first = dict(role="logistics", handoff_id="b2", summary="trip", versions={"v1": record},
                     conflicts=[dict(subject="stay", issue="time", change="later")])
        second = dict(deepcopy(first), handoff_id="b3", conflicts=[])
        third = dict(deepcopy(first), handoff_id="b4")
        third["versions"]["v1"]["sources"]["offer"]["evidence_seq"] = 10
        original = dict(board=[dict(handoff_id="b1", role="stay", offers={"offer": card}, summary="stay"),
                               first, second, third], previous=[dict(summary="trip", ids=["v1"])])
        saved = deepcopy(original)
        view = json.loads(json.dumps(board_view(original)))
        self.assertEqual(original, saved)
        self.assertEqual(view["board"][2]["versions"]["v1"], {"same_version_in": "b2"})
        self.assertEqual(view["board"][1]["versions"]["v1"]["sources"]["offer"], {"offer_in": "b1"})
        self.assertEqual(view["board"][3]["versions"]["v1"]["sources"]["offer"]["evidence_seq"], 10)
        self.assertEqual(restore_view(view), original)

    def test_real_trace_if_present(self):
        path = ROOT/"runs/helsinki-openrouter/helsinki_smoke_01-task39-blackboard-gpt54-40k-01/full"
        if not path.exists():
            self.skipTest("Local TASK_39 archive unavailable")
        from types import SimpleNamespace
        with patch.dict("sys.modules", {"_bootstrap": SimpleNamespace(ROOT=ROOT)}):
            from scripts.measure_board_context import measure
        data = measure(path)
        self.assertEqual(len(data["requests"]), 16)
        self.assertLess(data["totals"]["context_after"], data["totals"]["context_before"])
        self.assertLess(data["requests"][-1]["estimate_after"], 46712)

    def test_run_id(self):
        runner = wire.runner
        runner._apply_cost_cap(config("blackboard-v1"), runner.BOARD40_RETRY, runner.PROBE54, 1.20)
        runner._apply_cost_cap(config("blackboard-v1"), runner.BOARD41_RETRY, runner.PROBE54, 1.20)
        with self.assertRaises(ValueError):
            runner._apply_cost_cap(config("mas-v2"), runner.BOARD40_RETRY, runner.PROBE54, 1.20)


@unittest.skipUnless(wire.import_sdk, "SDK required")
class PaymentTests(unittest.TestCase):
    def setup_client(self, *, source=IN_FLIGHT, reason="in_flight_budget_exhausted", after="3",
                     failures=1, usage=False, **limits):
        import httpx
        params = dict(config("blackboard-v1")["llm"])
        params.pop("tokenizer")
        client, _ = wire.DiagnosticWireTests.client(self, **params)
        self.sent = []
        def handler(request):
            self.sent.append(request.content)
            if len(self.sent) > failures:
                row = wire.completion(content="ok")
                row["model"] = wire.runner.GPT54
                row["usage"]["completion_tokens_details"] = {"reasoning_tokens": 2}
                return httpx.Response(200, json=row)
            meta = dict(limit_source=source, reason=reason, remedy_hint="private-sentinel", raw="private-sentinel")
            body = dict(error=dict(message="private-sentinel", metadata=meta, code=402))
            if usage:
                body.update(usage={"cost": 1})
            headers = {"X-Request-ID": "req_0123456789abcdef", "Authorization": "private-sentinel"}
            if after is not None:
                headers["Retry-After"] = after
            return httpx.Response(402, headers=headers, json=body)
        http = self.enterContext(httpx.Client(transport=httpx.MockTransport(handler)))
        client.client = client.sdk.OpenAI(api_key="private-sentinel", http_client=http, max_retries=0,
                                         base_url=params["base_url"])
        rt = Runtime("trial", limits=Limits(cost_usd=1.20, **limits), pricing=wire.RATES)
        self.send = lambda: client.generate([], [], rt, "logistics")
        self.sleep = self.enterContext(patch("src.llm.time.sleep"))
        return rt

    def test_success_and_safe_journal(self):
        rt = self.setup_client()
        self.send()
        self.sleep.assert_called_once_with(3)
        self.assertEqual(self.sent[0], self.sent[1])
        self.assertEqual(rt.counts["llm_calls"], 1)
        self.assertEqual(rt.counts["llm_attempts"], 2)
        self.assertEqual(rt.counts["provider_cost_reports"], 1)
        self.assertTrue(rt.counts["usage_complete"])
        event = next(e for e in rt.events if e["kind"] == "llm_http_outcome")
        self.assertEqual(event["retry_decision"], "retry")
        self.assertEqual(event["payment"]["limit_source"], IN_FLIGHT)
        self.assertEqual(event["payment"]["retry_after"], "3")
        self.assertEqual(event["payment"]["x-request-id"], "req_0123456789abcdef")
        self.assertNotIn("private-sentinel", json.dumps(rt.events))

    def test_task40_retry_after_120(self):
        rt = self.setup_client(after="120", **{k: v for k, v in config("blackboard-v1")["limits"].items()
                                             if k != "cost_usd"})
        rt.started -= 226
        rt.counts.update(llm_attempts=14, llm_calls=14, input_tokens=133226, output_tokens=14925,
                         cost_usd=.552908)
        self.send()
        self.sleep.assert_called_once_with(120)
        self.assertEqual(self.sent[0], self.sent[1])
        self.assertEqual((rt.counts["llm_calls"], rt.counts["llm_attempts"]), (15, 16))
        self.assertEqual(rt.counts["provider_cost_reports"], 1)

    def test_task40_deadline(self):
        rt = self.setup_client(after="120", seconds=900)
        rt.started -= 781
        with self.assertRaisesRegex(LimitExceeded, "wall_time"):
            self.send()
        self.sleep.assert_not_called()
        self.assertEqual(len(self.sent), 1)

    def test_failure_is_bounded(self):
        rt = self.setup_client(failures=10)
        with self.assertRaisesRegex(APIUnavailable, "retry_limit"):
            self.send()
        self.assertEqual((len(self.sent), self.sleep.call_count), (3, 2))
        self.assertEqual(rt.counts["cost_usd"], 0)
        self.assertTrue(rt.counts["token_usage_complete"])

    def test_no_blind_retry(self):
        for args in [dict(source="openrouter_credits"), dict(source="openrouter_key_limit"),
                     dict(source=None), dict(reason="weight_exceeds_budget"), dict(usage=True),
                     dict(after=None), dict(after="private-sentinel"), dict(after="901")]:
            with self.subTest(args=args):
                rt = self.setup_client(**args)
                with self.assertRaises((APIUnavailable, LimitExceeded)):
                    self.send()
                self.assertEqual(len(self.sent), 1)
                self.sleep.assert_not_called()
                self.assertNotIn("private-sentinel", json.dumps(rt.events))
                if "after" not in args:
                    self.assertFalse(rt.counts["usage_complete"])
        self.assertEqual(delay("Thu, 01 Jan 1970 00:00:00 GMT")[1], 0)

    def test_local_and_global_limits(self):
        for limits, error in [({}, "assignment_reserve"), ({"llm_attempts": 1}, "llm_attempts"),
                              ({"seconds": 2}, "wall_time")]:
            rt = self.setup_client(**limits)
            if not limits:
                rt.protected_attempts = rt.limits.llm_attempts-1
            with self.assertRaisesRegex((APIUnavailable, LimitExceeded, AssignmentReserve), error):
                self.send()
            self.assertEqual(len(self.sent), 1)
            self.sleep.assert_not_called()

    def test_reserve_again(self):
        rt = self.setup_client()
        self.sleep.side_effect = lambda _: rt.counts.update(cost_usd=1.1999)
        with self.assertRaisesRegex(LimitExceeded, "cost_reservation"):
            self.send()
        self.assertEqual(len(self.sent), 1)
