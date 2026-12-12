"""Protocol controls with SDK mock transport and recorded city routes only."""
import json
import unittest
from unittest.mock import patch

from src.contracts import read_json
from src.experiments import load_config
from src.helsinki_runs import persist_helsinki_run, replay_helsinki_run
from src.llm import load_tokenizer, input_reservations
from src.runtime import Limits, Runtime, LimitExceeded
from tests import test_openrouter_helsinki as wire, test_recovery_pool as pool
from tests.recovery_control import repair_script
from tests.routing_support import ROOT


class Workflow54Tests(unittest.TestCase):
    def setUp(self):
        self.cfg = load_config(ROOT/"configs/helsinki.openrouter-pool-v2-gpt54.toml")

    def test_equal_resources_locked_strategy(self):
        runner = wire.runner
        runner.check_profile(self.cfg)
        single = load_config(ROOT/"configs/helsinki.openrouter-single-v4-gpt54.toml")
        for key in ("limits", "llm", "pricing", "scenario", "diagnostic_profile", "dataset_config",
                    "alternative_limit", "schedule_quality", "snapshot_feasibility_policy"):
            self.assertEqual(self.cfg[key], single[key])
        fixed = load_config(ROOT/"configs/helsinki.openrouter-pool-v2.toml")
        for key in ("recovery", "branching"):
            self.assertEqual(self.cfg[key], fixed[key])
        runner._apply_cost_cap(self.cfg, runner.POOL54, runner.PROBE54, .60)
        for args in [(runner.RUN54, runner.PROBE54, .60), (runner.POOL54, "old", .60),
                     (runner.POOL54, runner.PROBE54, .61)]:
            with self.assertRaises(ValueError):
                runner._apply_cost_cap(self.cfg, *args)
        for section, key, wrong in [("limits", "tools", 46), ("branching", "width", 7),
                                    ("recovery", "rounds", 1), ("llm", "generation", {"temperature": 0})]:
            with patch.dict(self.cfg[section], {key: wrong}), self.assertRaises(ValueError):
                runner.check_profile(self.cfg)

    def test_output_diagnostic(self):
        runner = wire.runner
        cfg = load_config(ROOT/"configs/helsinki.openrouter-pool-v2-gpt54-27k.toml")
        self.assertEqual(cfg, dict(self.cfg, limits=dict(self.cfg["limits"], output_tokens=27000)))
        runner.check_profile(cfg)
        runner._apply_cost_cap(cfg, runner.POOL54_OUTPUT_DIAGNOSTIC, runner.PROBE54, .60)
        with self.assertRaises(ValueError):
            runner._apply_cost_cap(cfg, runner.POOL54, runner.PROBE54, .60)
        with patch.dict(cfg["limits"], output_tokens=28000), self.assertRaises(ValueError):
            runner.check_profile(cfg)
        for profile, expected in [(self.cfg, 2423), (cfg, 9000)]:
            rt = Runtime("food", limits=Limits(**profile["limits"]), pricing=read_json(ROOT/cfg["pricing"]))
            rt.counts.update(output_tokens=17577, input_tokens=35376, cost_usd=.349791, llm_attempts=8)
            self.assertEqual(rt.reserve_llm(12529, monetary_input_tokens=31027), expected)
            rt.counts.update(cost_usd=.55)
            with self.assertRaisesRegex(LimitExceeded, "cost_reservation"):
                rt.reserve_llm(12529, monetary_input_tokens=31027)

    def test_common_gpt54_baselines(self):
        runner = wire.runner
        single = load_config(ROOT/"configs/helsinki.openrouter-single-v4-gpt54-27k.toml")
        workflow = load_config(ROOT/"configs/helsinki.openrouter-pool-v2-gpt54-27k.toml")
        frozen = read_json(ROOT/"docs/baselines_gpt54_27k.json")
        from src.contracts import digest
        for cfg in (single, workflow):
            runner.check_profile(cfg)
            self.assertEqual(cfg["limits"], frozen["limits"])
            self.assertEqual(digest(cfg), frozen["profiles"][cfg["architecture"]]["configuration_hash"])
        runner._apply_cost_cap(single, runner.RUN54_27K, runner.PROBE54, .60)
        with self.assertRaises(ValueError):
            runner._apply_cost_cap(single, runner.RUN54, runner.PROBE54, .60)
        with patch.dict(single["limits"], output_tokens=27001), self.assertRaises(ValueError):
            runner.check_profile(single)

    @unittest.skipUnless(wire.import_sdk, "SDK required")
    def test_diagnostic_recovery(self):
        self.cfg = load_config(ROOT/"configs/helsinki.openrouter-pool-v2-gpt54-27k.toml")
        self.test_recovery_structured_outputs_with_reasoning()

    @unittest.skipUnless(wire.import_sdk, "SDK required")
    def test_recovery_structured_outputs_with_reasoning(self):
        pool.RecoveryTests.setUp(self)
        responses = []
        for i, reply in enumerate(repair_script()):
            calls = [dict(id=c["call_id"], type="function", function=dict(name=c["name"], arguments=c["arguments"]))
                     for c in reply.output if c.get("type") == "function_call"]
            response = wire.completion(content=reply.text or None, calls=calls, finish="tool_calls" if calls else "stop")
            response["model"] = wire.runner.GPT54
            response["usage"]["completion_tokens_details"] = {"reasoning_tokens": 5}
            response["choices"][0]["message"]["reasoning_details"] = [
                dict(type="reasoning.encrypted", format="openai-responses-v1", data=str(i)+"opaque"*800)]
            responses.append(response)
        params = dict(self.cfg["llm"])
        params.pop("tokenizer")
        client, sent = wire.DiagnosticWireTests.client(self, *responses, **params)
        client.encoder = load_tokenizer("o200k_base")
        client.mode = "test"
        path = self.home/"workflow"
        with patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph):
            result = persist_helsinki_run(path, self.cfg, "workflow", self.req.id, client, self.profile,
                                          valhalla_client=self.http)
        self.assertEqual("snapshot_feasible", result["status"], result["unresolved"])
        self.assertEqual(read_json(path/"evaluation.json"), replay_helsinki_run(path, self.cfg, self.profile))
        events = [json.loads(s) for s in (path/"events.jsonl").read_text(encoding="utf-8").splitlines()]
        requests = [x for x in events if x["kind"] == "llm_request"]
        self.assertEqual(len(sent), len(responses))
        self.assertEqual(result["resources"]["reasoning_tokens"], len(sent)*5)
        self.assertEqual(result["resources"]["output_tokens"], len(sent)*8)
        structured, carried = set(), False
        for (_, payload), record in zip(sent, requests, strict=True):
            self.assertEqual(payload["reasoning"], {"effort": "medium"})
            self.assertNotIn("temperature", payload)
            self.assertNotIn('"target"', json.dumps(payload))
            self.assertEqual(payload["max_tokens"], 9000)
            if "response_format" in payload:
                self.assertNotIn("tools", payload)
                self.assertEqual(payload["response_format"]["type"], "json_schema")
                self.assertTrue(payload["response_format"]["json_schema"]["strict"])
                structured.add(record["stage"])
            else:
                self.assertTrue(payload["tools"])
            if any(m.get("reasoning_details") for m in payload["messages"]):
                carried = True
                before, money = input_reservations(record["payload"], client.encoder)
                self.assertLess(record["estimated_global_input_tokens"], before)
                self.assertEqual(record["monetary_input_tokens"], money)
        self.assertTrue(carried)
        self.assertEqual(structured, {"transport", "accommodation", "activities", "food"})
