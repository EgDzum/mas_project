"""DeepSeek protocol, offline SDK transport only."""
from contextlib import nullcontext
from datetime import date
from functools import partial
from io import BytesIO
import json
import unittest
from unittest.mock import patch

from src.contracts import read_json
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case
from tests import test_gpt54 as sdk
from tests.routing_support import ROOT

runner = sdk.runner


def profile(label):
    return load_config(ROOT/f"configs/helsinki.openrouter-{label}-dsv4-40k.toml")


class DeepSeekTests(unittest.TestCase):
    def setUp(self):
        self.cfg = profile("single-v4")
        self.price = read_json(ROOT/self.cfg["pricing"])

    def test_isolated_limits(self):
        for label in ("single-v4", "mas-v2", "blackboard-v1", "pool-v2"):
            cfg = profile(label)
            run = "helsinki_smoke_01-dsv4-"+cfg["architecture"]+"-01"
            runner._apply_cost_cap(cfg, run, runner.PROBE_DS, 1.20)
            for prior, cost in ((runner.PROBE54, 1.20), (runner.PROBE_DS, 1.21)):
                with self.assertRaises(ValueError):
                    runner._apply_cost_cap(cfg, run, prior, cost)
            with patch.dict(cfg["llm"]["provider_routing"], allow_fallbacks=True), self.assertRaises(ValueError):
                runner.check_profile(cfg)

    def endpoint_metadata(self):
        row = dict(tag="baidu/fp8", status=0, provider_name="Baidu", quantization="fp8",
                   name="Baidu | "+self.cfg["llm"]["upstream_model"],
                   supported_parameters=list(runner.REQUIRED_PARAMETERS | {"reasoning"}),
                   supports_tool_choice={"auto": True, "function": False},
                   context_length=1048576, max_completion_tokens=393216,
                   pricing=dict(prompt="0.00000020787", input_cache_read="0.00000001722",
                                completion="0.00000041574", discount=.877))
        return {"data": dict(id=runner.DSV4, endpoints=[row])}

    def test_endpoint(self):
        meta = self.endpoint_metadata()
        row = meta["data"]["endpoints"][0]
        runner.public_endpoint(self.cfg, self.price, meta)
        for change in (dict(prompt="0.00000169"), dict(request="0.001")):
            with patch.dict(row["pricing"], change), self.assertRaises(ValueError):
                runner.public_endpoint(self.cfg, self.price, meta)
        row["supports_tool_choice"]["auto"] = False
        with self.assertRaises(ValueError):
            runner.public_endpoint(self.cfg, self.price, meta)

    def test_preflight_all_interfaces(self):
        sdk.support.PoolTests.setUp(self)
        metadata = json.dumps(self.endpoint_metadata()).encode()

        def local(cfg, dataset, store):
            return runner.open_routing(dataset, ROOT/cfg["graph_manifest"], store.with_name(cfg["architecture"]+".sqlite"),
                                       access_path=ROOT/cfg["routing_access"], client=self.http)

        with (patch.object(runner, "urlopen", side_effect=lambda *a, **k: BytesIO(metadata)),
              patch.object(runner, "open_local", side_effect=local),
              patch.object(runner, "TemporaryDirectory", side_effect=lambda **k: nullcontext(self.home)),
              patch.object(runner, "validate_pricing", partial(runner.validate_pricing, today=date(2026, 12, 12))),
              patch.object(runner, "load_tokenizer", return_value=None),
              patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph),
              patch.object(runner, "OpenAIClient", side_effect=AssertionError("No generation in preflight"))):
            for label in ("single-v4", "mas-v2", "blackboard-v1", "pool-v2"):
                with self.subTest(label=label):
                    *_, ready = runner.preflight(profile(label))
                    self.assertEqual(ready["mode"], "preflight_no_generation")
                    self.assertTrue(ready["empty_route_store"])
                    self.assertEqual(ready["model"], runner.DSV4)

    def test_preflight_rejects_drift(self):
        from src.profiles_v2 import development_profile
        from src.architectures import single_agent_v4
        ds, req = load_pilot_case(self.cfg, self.cfg["scenario"])
        current = development_profile()
        with self.assertRaisesRegex(ValueError, "tools_hash"):
            runner.check_deepseek_control(self.cfg, ds, req, current, [])
        with self.assertRaisesRegex(ValueError, "profile_hash"):
            runner.check_deepseek_control(self.cfg, ds, req, {}, [])
        with patch.object(single_agent_v4.Progress, "prompt", "single_agent_v3.txt"), self.assertRaisesRegex(
                ValueError, "prompt_hash"):
            runner.check_deepseek_control(self.cfg, ds, req, current, [])

    def test_probe_02_rejects_bad_batch_before_execution(self):
        from types import SimpleNamespace
        from unittest.mock import Mock
        from src.planning import INTENT_TOOLS
        from src.architectures.decisions import object_schema, STRING, INTEGER
        runtime = runner.Runtime("probe", pricing=self.price)
        registry = SimpleNamespace(runtime=runtime, execute=Mock(), definitions=[
            dict(name="read_state", parameters=INTENT_TOOLS["read_state"][1]),
            dict(name="search_stays", parameters=object_schema(filters_json=STRING, offset={"type":"integer", "minimum":0}, limit=INTEGER))])
        client = Mock()
        client.generate.return_value.output = [
            dict(type="function_call", call_id="a", name="read_state", arguments='{"version": ""}'),
            dict(type="function_call", call_id="b", name="search_stays", arguments='{"filters_json": "{}"}')]
        with self.assertRaisesRegex(runner.APIUnavailable, "read_state.*version"):
            runner.run_planning_probes(client, registry)
        prompt = client.generate.call_args.args[0][0]["content"]
        self.assertIn('{"version":"missing"}', prompt)
        self.assertIn('{"filters_json":"{}","offset":0,"limit":1}', prompt)
        registry.execute.assert_not_called()
        self.assertEqual(runtime.events[-1]["paths"], [["version"]])

    @unittest.skipUnless(sdk.wire.import_sdk, "SDK required")
    def test_all_probes(self):
        responses = [
            sdk.answer(("read_state", {"version": "missing"}),
                       ("search_stays", dict(filters_json="{}", offset=0, limit=1))),
            sdk.answer(("submit_intent", dict(parent="root", scope="none", transport=None, program=None,
                                              stay=dict(offer_id="hel_stay_001", rooms=1)))),
            sdk.answer(("finish_search", {})),
            sdk.wire.completion(content='{"status":"ready"}')]
        for r in responses:
            r.update(model=runner.DSV4, provider="Baidu")
            message = r["choices"][0]["message"]
            message.pop("reasoning_details", None)
            message["reasoning"] = "test"
        client, sent = sdk.ModelTests.mock_llm(self, *responses)
        sdk.support.PoolTests.setUp(self)
        ds, req = load_pilot_case(self.cfg, self.cfg["scenario"])
        ready = dict(code_hash="test", snapshot_hash="test", model=runner.DSV4, upstream="Baidu",
                     generation=self.cfg["llm"]["generation"], rates=self.price, graph={},
                     probe_limits=self.cfg["probe_limits"], limits=self.cfg["limits"])
        access = self.home/self.cfg["routing_access"]
        access.parent.mkdir(parents=True, exist_ok=True)
        access.write_bytes((ROOT/self.cfg["routing_access"]).read_bytes())
        with (patch.object(runner, "ROOT", self.home), patch.object(runner, "OpenAIClient", return_value=client),
              patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph)):
            runner.probes_only(self.cfg, ds, req, self.price, ready)
            runner._reuse_probes(profile("blackboard-v1"), req, ready, runner.PROBE_DS)
            with self.assertRaises(ValueError):
                runner._reuse_probes(self.cfg, req, dict(ready, code_hash="changed"), runner.PROBE_DS)
        self.assertEqual(len(sent), 4)
        self.assertEqual(sent[1][1]["messages"][1]["reasoning"], "test")
        self.assertTrue(sent[-1][1]["response_format"]["json_schema"]["strict"])
        for _, body in sent:
            self.assertEqual(body["provider"]["only"], ["baidu/fp8"])
            self.assertEqual(body["provider"]["max_price"], dict(
                prompt=self.price["input_per_million"], completion=self.price["output_per_million"], request=0))
            self.assertNotIn("tool_choice", body)
