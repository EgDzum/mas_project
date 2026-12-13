"""Protocol tests only. SDK requests never leave the mock transport."""
import json
from hashlib import sha256
import unittest
from unittest.mock import patch

from src.contracts import read_json
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case, persist_helsinki_run, replay_helsinki_run
from src.llm import APIUnavailable, ScriptedClient, input_reservations, load_tokenizer
from src.runtime import Runtime, Limits, LimitExceeded
from tests import test_openrouter_helsinki as wire, test_sequential_pool as support
from tests.routing_support import ROOT
from tests.test_single_agent_v4 import granularity

runner = wire.runner


def answer(*actions, reasoning=5):
    calls = [dict(id="id-"+name, type="function", function=dict(name=name, arguments=json.dumps(args)))
             for name, args in actions]
    value = wire.completion(calls=calls, finish="tool_calls")
    value["model"] = "openai/gpt-5.4-2026-03-05"
    value["choices"][0]["message"]["reasoning_details"] = [
        {"type": "reasoning.encrypted", "data": "opaque-test", "index": 0}]
    if reasoning is not None:
        value["usage"]["completion_tokens_details"] = dict(reasoning_tokens=reasoning)
    return value


class ModelTests(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config(ROOT/"configs/helsinki.openrouter-single-v4-gpt54.toml")
        self.price = read_json(ROOT/self.cfg["pricing"])

    def test_profile(self):
        runner.check_profile(self.cfg)
        runner.check_profile(load_config(ROOT/"configs/helsinki.openrouter-single-v4.toml"))
        runner._apply_cost_cap(self.cfg, runner.RUN54, runner.PROBE54, .60)
        for prior, cost in [("prior41", .60), (runner.PROBE54, .61), (None, .60)]:
            with self.assertRaises(ValueError):
                runner._apply_cost_cap(self.cfg, runner.RUN54, prior, cost)
        self.cfg["llm"]["provider_routing"]["allow_fallbacks"] = True
        with self.assertRaises(ValueError):
            runner.check_profile(self.cfg)

    def test_standard_pricing(self):
        row = dict(tag="openai", status=0, provider_name="OpenAI", name="OpenAI | openai/gpt-5.4-20260305",
                   supported_parameters=list(runner.REQUIRED_PARAMETERS-{"temperature"} | {"reasoning"}),
                   supports_tool_choice={"function": True}, context_length=1050000, max_completion_tokens=128000,
                   max_prompt_tokens=922000, pricing=dict(prompt="0.0000025", input_cache_read="0.00000025",
                                                         completion="0.000015"))
        meta = {"data": dict(id=runner.GPT54, endpoints=[row])}
        self.assertEqual(row, runner.public_endpoint(self.cfg, self.price, meta))
        for change in (dict(request="1"), dict(prompt="0.000002"), dict(internal_reasoning="1")):
            with patch.dict(row["pricing"], change), self.assertRaises(ValueError):
                runner.public_endpoint(self.cfg, self.price, meta)
        row["supported_parameters"].remove("reasoning")
        with self.assertRaises(ValueError):
            runner.public_endpoint(self.cfg, self.price, meta)

    def test_reservations(self):
        for limit, reason in [({"cost_usd": .134}, "cost_reservation"), ({"input_tokens": 10}, "token_reservation")]:
            rt = Runtime("cap", limits=Limits(max_output_tokens=9000, **limit), pricing=self.price)
            with self.assertRaisesRegex(LimitExceeded, reason):
                rt.reserve_llm(11, actor="probe", monetary_input_tokens=200)
            self.assertEqual(0, rt.counts["llm_attempts"])

    def test_only_verified_ciphertext_changes_token_reservation(self):
        enc = load_tokenizer("o200k_base")
        details = [dict(type="reasoning.summary", summary="public summary"),
                   dict(type="reasoning.encrypted", format="openai-responses-v1", data="abc123"*1100)]
        msg = dict(role="assistant", reasoning_details=details)
        wire_data = dict(model=runner.GPT54, messages=[msg])
        original = json.dumps(wire_data)
        event = dict(kind="llm_response", provider_upstream="OpenAI", model=runner.GPT54,
                     usage=dict(reasoning_tokens=314, output_tokens=382), raw=dict(choices=[dict(message=msg)]))
        old = input_reservations(wire_data, enc)
        new = input_reservations(wire_data, enc, events=[event])
        self.assertLess(new[0], old[0])
        self.assertEqual(new[1], old[1])
        self.assertEqual(original, json.dumps(wire_data))
        for invalid in [dict(event, usage={}), dict(event, raw={}), dict(event, provider_upstream="other")]:
            self.assertEqual(old, input_reservations(wire_data, enc, events=[invalid]))
        for other in (dict(wire_data, model="openai/gpt-4.1"),
                      dict(wire_data, messages=[dict(msg, role="user")])):
            self.assertEqual(input_reservations(other, enc), input_reservations(other, enc, events=[event]))
        rt = Runtime("cost", limits=Limits(cost_usd=.02, max_output_tokens=1000), pricing=self.price)
        with self.assertRaisesRegex(LimitExceeded, "cost_reservation"):
            rt.reserve_llm(new[0], actor="probe", monetary_input_tokens=new[1])

    @unittest.skipUnless(wire.import_sdk, "SDK required")
    def test_v4_complete_with_encrypted_exchanges(self):
        support.PoolTests.setUp(self)
        answers = []
        for reply in granularity("C"):
            value = answer(*[(c["name"], json.loads(c["arguments"])) for c in reply.output])
            message = value["choices"][0]["message"]
            for i, call in enumerate(message["tool_calls"]):
                call["id"] += str(i)
            message["reasoning_details"][0].update(format="openai-responses-v1", data="abc123"*1000)
            answers.append(value)
        client, sent = self.mock_llm(*answers)
        client.mode = "test"
        path = self.home/"encrypted"
        with patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph):
            res = persist_helsinki_run(path, self.cfg, "single_agent", self.req.id, client, self.profile,
                                        valhalla_client=self.http)
        self.assertEqual(res["status"], "snapshot_feasible")
        self.assertEqual(len(sent), 3)
        events = [json.loads(line) for line in (path/"events.jsonl").read_text(encoding="utf-8").splitlines()]
        for req in [e for e in events if e["kind"] == "llm_request"][1:]:
            old, money = input_reservations(req["payload"], client.encoder)
            self.assertLess(req["estimated_global_input_tokens"], old)
            self.assertEqual(req["monetary_input_tokens"], money)
            self.assertIn("abc123"*1000, json.dumps(req["payload"]))
        self.assertEqual(read_json(path/"evaluation.json"), replay_helsinki_run(path, self.cfg, self.profile))

    @unittest.skipUnless(wire.import_sdk, "SDK required")
    def test_resume_only_unsent_third_call(self):
        support.PoolTests.setUp(self)
        client, sent = self.mock_llm(
            answer(("read_state", {"version": "missing"}),
                   ("search_stays", dict(filters_json="{}", offset=0, limit=1))),
            answer(("submit_intent", dict(parent="root", scope="none", transport=None, program=None,
                                           stay=dict(offer_id="hel_stay_001", rooms=1)))),
            answer(("finish_search", {})))
        ds, req = load_pilot_case(self.cfg, self.cfg["scenario"])
        ready = dict(code_hash="before", snapshot_hash="test", model=runner.GPT54, upstream="OpenAI",
                     generation=self.cfg["llm"]["generation"], rates=self.price, graph=ds.manifest["routing"],
                     limits=self.cfg["limits"], probe_limits=self.cfg["probe_limits"])
        access = self.home/self.cfg["routing_access"]
        access.parent.mkdir(parents=True, exist_ok=True)
        access.write_bytes((ROOT/self.cfg["routing_access"]).read_bytes())
        root = self.home/self.cfg["runs_dir"]/runner.PROBE54
        args = (self.cfg, ds, req, self.price, ready)
        with patch.object(runner, "ROOT", self.home), patch.object(runner, "OpenAIClient", return_value=client), \
                patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph):
            with patch("src.llm.input_reservations", side_effect=[(1500,2500),(2000,3000),(13000,16000)]):
                with self.assertRaises(APIUnavailable):
                    runner.probes_only(*args)
            self.assertEqual(len(sent), 2)
            hashes = {k: sha256((root/k).read_bytes()).hexdigest() for k in runner.CHECKPOINT}
            with self.assertRaises(ValueError):
                runner.probes_only(*args, resume=True)
            ready["code_hash"] = "after"
            with patch.object(runner, "CHECKPOINT", hashes):
                stats = runner.probes_only(*args, resume=True)
                self.assertEqual(stats["input_tokens"], 60)
                self.assertEqual(stats["tool_attempts"], 4)
                self.assertAlmostEqual(stats["reported_provider_cost_usd"], .00036)
                runner._reuse_probes(self.cfg, req, ready, runner.PROBE54)
                with self.assertRaises(FileExistsError):
                    runner.probes_only(*args, resume=True)
            self.assertEqual(len(sent), 3)
            self.assertEqual(sent[-1][1]["tools"][0]["function"]["name"], "finish_search")
            self.assertEqual(hashes, {k: sha256((root/k).read_bytes()).hexdigest() for k in hashes})

    def test_independent_replay(self):
        support.PoolTests.setUp(self)
        client = ScriptedClient(granularity("C"))
        path = self.home/"v4"
        with patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph):
            result = persist_helsinki_run(path, self.cfg, "single_agent", self.req.id, client, self.profile,
                                          valhalla_client=self.http)
        self.assertEqual("snapshot_feasible", result["status"])
        self.assertEqual(read_json(path/"evaluation.json"), replay_helsinki_run(path, self.cfg, self.profile))
        self.assertNotIn('"target"', json.dumps(client.requests))

    def mock_llm(self, *answers):
        params = dict(self.cfg["llm"])
        params.pop("tokenizer")
        client, sent = wire.DiagnosticWireTests.client(self, *answers, **params)
        client.encoder = load_tokenizer("o200k_base")
        return client, sent

    @unittest.skipUnless(wire.import_sdk, "SDK required")
    def test_missing_breakdown_and_wrong_provider(self):
        action = ("finish_search", {})
        client, sent = self.mock_llm(answer(action, reasoning=None), dict(answer(action), provider="Other"))
        rt = Runtime("usage", pricing=self.price)
        client.generate([], [], rt, "probe")
        self.assertIsNone(rt.counts["reasoning_tokens"])
        self.assertIsNone(rt.counts["visible_output_tokens"])
        self.assertEqual(8, rt.counts["output_tokens"])
        with self.assertRaises(APIUnavailable):
            client.generate([], [], rt, "probe")
        self.assertEqual(2, len(sent))
        self.assertIsNone(rt.counts["reasoning_tokens"])

    @unittest.skipUnless(wire.import_sdk, "SDK required")
    def test_length_charged_once_even_without_cache_details(self):
        value = answer(("finish_search", {}), reasoning=8)
        value["choices"][0]["finish_reason"] = "length"
        del value["usage"]["prompt_tokens_details"]
        client, sent = self.mock_llm(value)
        rt = Runtime("length", pricing=self.price)
        with self.assertRaisesRegex(LimitExceeded, "^finish_reason:length$"):
            client.generate([], [], rt, "probe")
        self.assertEqual(len(sent), 1)
        self.assertIsNone(rt.counts["cached_input_tokens"])
        self.assertEqual(rt.counts["output_tokens"], 8)
        self.assertEqual(rt.counts["visible_output_tokens"], 0)
        self.assertAlmostEqual(rt.counts["cost_usd"], .00017)

    @unittest.skipUnless(wire.import_sdk, "SDK required")
    def test_probe_and_separate_gate(self):
        one = answer(("read_state", {"version": "missing"}),
                     ("search_stays", dict(filters_json="{}", offset=0, limit=1)))
        two = answer(("submit_intent", dict(parent="root", scope="none", transport=None, program=None,
                                              stay=dict(offer_id="hel_stay_001", rooms=1))))
        client, sent = self.mock_llm(one, two, answer(("finish_search", {})))
        support.PoolTests.setUp(self)
        ds, req = load_pilot_case(self.cfg, self.cfg["scenario"])
        ready = dict(code_hash="test", snapshot_hash="test")
        access = self.home/self.cfg["routing_access"]
        access.parent.mkdir(parents=True, exist_ok=True)
        access.write_bytes((ROOT/self.cfg["routing_access"]).read_bytes())
        with patch.object(runner, "ROOT", self.home), patch.object(runner, "OpenAIClient", return_value=client), \
                patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph):
            stats = runner.probes_only(self.cfg, ds, req, self.price, ready)
            runner._reuse_probes(self.cfg, req, ready, runner.PROBE54)
            with self.assertRaises(ValueError):
                runner._reuse_probes(self.cfg, req, dict(ready, code_hash="different"), runner.PROBE54)
            with self.assertRaises(FileExistsError):
                runner.probes_only(self.cfg, ds, req, self.price, ready)
        self.assertEqual(3, len(sent))
        self.assertEqual((24, 15, 9), tuple(stats[k] for k in ("output_tokens","reasoning_tokens","visible_output_tokens")))
        self.assertAlmostEqual(stats["estimated_cost_usd"], 3*(18*2.5+2*.25+8*15)/1e6)
        self.assertAlmostEqual(stats["reported_provider_cost_usd"], .00036)
        for _, body in sent:
            self.assertNotIn("temperature", body)
            self.assertEqual({"effort":"medium"}, body["reasoning"])
            self.assertFalse(body["provider"]["allow_fallbacks"])
            self.assertNotIn('"target"', json.dumps(body))
        assistant = sent[1][1]["messages"][1]
        self.assertEqual(one["choices"][0]["message"]["reasoning_details"], assistant["reasoning_details"])
        self.assertEqual(2, len(assistant["tool_calls"]))
        self.assertNotIn("opaque-test", json.dumps(assistant["tool_calls"]))
        self.assertIn("unknown_version", json.dumps(sent[1][1]["messages"]))
        self.assertTrue(sent[1][1]["tools"][0]["function"]["strict"])
