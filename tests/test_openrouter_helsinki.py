"""Exercise the Helsinki adapter on mock HTTP, without paid or external calls."""

import importlib.util
import json
from dataclasses import asdict
from datetime import date
from pathlib import Path
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src.architectures.candidate_workflow import _repair_targets
from src.architectures.decisions import DECISION_SCHEMAS, object_schema, submission_schema
from src.architectures.plan_compiler import CompileIssue
from src.architectures.typed_workflow import _patch_targets
from src.experiments import load_config, validate_pricing
from src.helsinki_runs import load_pilot_case
from src.llm import APIUnavailable, OpenAIClient, Reply, ScriptedClient, input_reservations, validate_strict_schema
from src.routing.evidence import RouteEvidence
from src.routing.store import RouteStore
from src.runtime import Limits, LimitExceeded, Runtime
from src.tools import ToolRegistry
from tests.routing_support import ROOT, scratch
from tests.test_plan_compiler import state_from_control
from tests.test_routing import helsinki_available

with patch.dict("sys.modules", {"_bootstrap": SimpleNamespace(ROOT=ROOT)}):
    import scripts.run_openrouter_helsinki as runner
    from scripts.run_openrouter_helsinki import CONFIG, authorized_run, check_profile, public_endpoint, run_probes


import_sdk = importlib.util.find_spec("openai") is not None and importlib.util.find_spec("httpx") is not None
VERIFICATION_DAY = date(2026, 12, 12)
RATES = {"input_per_million": 2, "cached_input_per_million": 0.5, "output_per_million": 8}


def completion(*, content=None, calls=None, finish="stop", usage=True, choices=True, provider="OpenAI"):
    message = {"role": "assistant", "content": content}
    if calls:
        message["tool_calls"] = calls
    value = {"id": "gen-offline", "object": "chat.completion", "created": 1234, "model": "openai/gpt-4.1",
             "provider": provider, "choices": [{"index": 0, "finish_reason": finish, "message": message}] if choices else []}
    if usage:
        value["usage"] = {"prompt_tokens": 20, "completion_tokens": 8, "total_tokens": 28, "cost": .00012,
                          "prompt_tokens_details": {"cached_tokens": 2}}
    return value


class DiagnosticConfigurationTests(unittest.TestCase):
    def test_pins_budget_and_rejects_stale_prices(self):
        config = load_config(CONFIG)
        check_profile(config)
        pricing = json.loads((ROOT / config["pricing"]).read_bytes())
        self.assertEqual(pricing, validate_pricing(config, pricing, today=VERIFICATION_DAY))
        with self.assertRaisesRegex(ValueError, "stale"):
            validate_pricing(config, dict(pricing, verified_at="2026-11-25"), today=VERIFICATION_DAY)
        config["llm"]["provider_routing"]["allow_fallbacks"] = True
        with self.assertRaises(ValueError):
            check_profile(config)

    def test_rejects_upstream_without_required_capabilities(self):
        metadata = {"data": {"id": "openai/gpt-4.1", "endpoints": [
            {"tag": "openai", "status": 0, "supported_parameters": ["tools"]},
            {"tag": "azure", "status": 0, "supported_parameters": ["tools", "response_format"]},
        ]}}
        with self.assertRaisesRegex(ValueError, "compatible"):
            public_endpoint(load_config(CONFIG), RATES, metadata)

    def test_nested_contracts_repair_and_invalid_schemas(self):
        for stage in DECISION_SCHEMAS:
            validate_strict_schema(submission_schema(stage))
        issue = CompileIssue("transfer_overlap", None, "Earlier transfer", field=("events", 1), event_index=1)
        targets = _repair_targets(None, [issue], _patch_targets)
        validate_strict_schema(object_schema(edits=object_schema(**{name: spec for name, (_, _, spec) in targets.items()})))
        invalid = object_schema(nested={"type": "object", "properties": {"x": {"type": "string"}}, "required": []})
        with self.assertRaises(APIUnavailable):
            validate_strict_schema(invalid)

    def test_estimate_and_monetary_reserve_are_independent(self):
        encoder = SimpleNamespace(encode_ordinary=lambda text: list(range(4)))
        estimated, monetary = input_reservations({"content": "музей" * 100}, encoder)
        self.assertLess(estimated, monetary)
        runtime = Runtime("distinct", limits=Limits(input_tokens=estimated, cost_usd=.01, max_output_tokens=1),
                          pricing={**RATES, "input_per_million": 10})
        with self.assertRaisesRegex(LimitExceeded, "cost_reservation"):
            runtime.reserve_llm(estimated, monetary_input_tokens=monetary)


@unittest.skipUnless(import_sdk, "Optional API SDK is required for mock HTTP tests")
class DiagnosticWireTests(unittest.TestCase):
    def client(self, *answers, **changes):
        import httpx
        import openai

        sent = []
        replies = iter(answers)

        def fake_http(request):
            sent.append((request, json.loads(request.content)))
            answer = next(replies)
            if answer == "timeout":
                raise httpx.ReadTimeout("offline timeout", request=request)
            if isinstance(answer, int):
                return httpx.Response(answer, json={"error": {"message": "offline response"}})
            return httpx.Response(200, json=answer)

        llm = dict(load_config(CONFIG)["llm"], tokenizer=None, **changes)
        http = self.enterContext(httpx.Client(transport=httpx.MockTransport(fake_http)))
        constructor = openai.OpenAI
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "offline-secret-sentinel"}, clear=True):
            with patch.object(openai, "OpenAI", side_effect=lambda **kw: constructor(http_client=http, **kw)) as ctor:
                client = OpenAIClient(llm, allow_api=True)
        self.assertEqual(0, ctor.call_args.kwargs["max_retries"])
        return client, sent

    def runtime(self, **limits):
        return Runtime("task11-http", limits=Limits(**{"cost_usd": .30, **limits}), pricing=RATES)

    def test_no_key_and_locked_endpoint(self):
        config = load_config(CONFIG)["llm"]
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaisesRegex(APIUnavailable, "OPENROUTER_API_KEY"):
                OpenAIClient(config, allow_api=True)
        with patch.dict("os.environ", {"OPENROUTER_API_KEY": "test"}, clear=True):
            with self.assertRaisesRegex(APIUnavailable, "base_url"):
                OpenAIClient(dict(config, base_url="https://invalid.example"), allow_api=True)

    def test_http_payload_tool_calls_nested_schema_and_billing(self):
        lookup = {"id": "call_1", "type": "function",
                  "function": {"name": "search_transport", "arguments": '{"filters_json":"{}","limit":2,"offset":0}'}}
        draft = {"status": "completed", "decision": {"events": [{"kind": "outbound", "activity_index": None,
                                                                 "start_at": None, "duration_minutes": None,
                                                                 "mode": None, "route_id": None}]}, "unresolved": []}
        client, sent = self.client(completion(calls=[lookup], finish="tool_calls"), completion(content=json.dumps(draft)))
        runtime = self.runtime()
        tools = [{"type": "function", "name": "search_transport", "description": "catalog",
                  "parameters": object_schema(filters_json={"type": "string"}, offset={"type": "integer"},
                                              limit={"type": "integer"}), "strict": True}]
        messages = [{"role": "user", "content": "Find offers."}]
        first = client.generate(messages, tools, runtime, "probe")
        messages.extend(first.output)
        messages.append({"type": "function_call_output", "call_id": "call_1", "output": '{"items":[]}'})
        reply = client.generate(messages, [], runtime, "probe", submission_schema("itinerary"))
        self.assertEqual(draft, json.loads(reply.text))
        self.assertEqual("https://openrouter.ai/api/v1/chat/completions", str(sent[0][0].url))
        self.assertLessEqual(sent[0][0].extensions["timeout"]["read"], 75)
        self.assertNotIn("response_format", sent[0][1])
        self.assertEqual("search_transport", sent[0][1]["tools"][0]["function"]["name"])
        self.assertEqual(["openai"], sent[0][1]["provider"]["only"])
        self.assertFalse(sent[0][1]["provider"]["allow_fallbacks"])
        self.assertTrue(sent[0][1]["provider"]["require_parameters"])
        self.assertNotIn("tools", sent[1][1])
        self.assertEqual("call_1", sent[1][1]["messages"][-1]["tool_call_id"])
        self.assertEqual(submission_schema("itinerary"), sent[1][1]["response_format"]["json_schema"]["schema"])
        self.assertEqual(.00024, runtime.summary()["reported_provider_cost_usd"])
        self.assertNotIn("offline-secret-sentinel", json.dumps(runtime.events))
        self.assertEqual(sent[1][1], [event["payload"] for event in runtime.events if event["kind"] == "llm_request"][-1])

    def test_invalid_schema_mixed_modes_and_resource_refusals_do_not_send(self):
        client, sent = self.client()
        for runtime, reason in ((self.runtime(cost_usd=.0001), "cost_reservation"),
                                (self.runtime(input_tokens=1), "token_reservation"),
                                (self.runtime(output_tokens=0), "token_reservation"),
                                (self.runtime(llm_attempts=0), "llm_attempts")):
            with self.subTest(reason=reason):
                with self.assertRaisesRegex(LimitExceeded, reason):
                    client.generate([], [], runtime, "probe", submission_schema("transport"))
                self.assertEqual("llm_reservation_rejected", runtime.events[-1]["kind"])
        with self.assertRaisesRegex(APIUnavailable, "root|type"):
            client.generate([], [], self.runtime(), "probe", {"type": "array", "items": {"type": "string"}})
        with self.assertRaisesRegex(APIUnavailable, "separate"):
            client.generate([], [{"name": "x"}], self.runtime(), "probe", submission_schema("transport"))
        self.assertEqual([], sent)

    def test_http_errors_and_incomplete_attempts_never_retry(self):
        for answer, reason in ((429, "RateLimitError"), ("timeout", "unknown_billable_usage"),
                               (completion(usage=False), "unknown_billable_usage"),
                               (completion(choices=False), "exactly one choice"),
                               (completion(finish="length"), "length"),
                               (completion(provider="Azure"), "upstream")):
            with self.subTest(reason=reason), scratch() as directory:
                client, sent = self.client(answer)
                runtime = Runtime("partial", Path(directory) / "events.jsonl", Limits(cost_usd=.30), RATES)
                with self.assertRaises(Exception) as failure:
                    client.generate([], [], runtime, "probe", submission_schema("transport"))
                self.assertIn(reason, type(failure.exception).__name__ + str(failure.exception))
                self.assertEqual(1, len(sent))
                journal = [json.loads(line) for line in runtime.path.read_text().splitlines()]
                self.assertEqual("llm_request", journal[0]["kind"])
                self.assertNotIn("offline-secret-sentinel", json.dumps(journal))
                if isinstance(answer, dict):
                    response = next(event for event in journal if event["kind"] == "llm_response")
                    self.assertEqual("gen-offline", response["response_id"])
                    if "usage" in answer:
                        self.assertEqual(.00012, runtime.summary()["reported_provider_cost_usd"])

    def test_empty_provider_cost_is_a_separate_stop(self):
        answer = completion(content="{}")
        del answer["usage"]["cost"]
        client, sent = self.client(answer)
        runtime = self.runtime()
        with self.assertRaisesRegex(LimitExceeded, "unknown_billable_usage"):
            client.generate([], [], runtime, "probe", submission_schema("transport"))
        self.assertEqual(1, len(sent))
        self.assertIsNone(runtime.summary()["cost_usd"])


@unittest.skipUnless(helsinki_available(), "Helsinki timezone data required")
class DiagnosticProbeTests(unittest.TestCase):
    def setUp(self):
        self.config = load_config(CONFIG)
        self.dataset, self.request = load_pilot_case(self.config, self.config["scenario"])

    def test_three_probes_and_bad_json_replay(self):
        directions = {}
        for direction in ("outbound", "return"):
            directions[direction + "_id"] = min(i.id for i in self.dataset.catalogs["transport"].items
                                                if i.direction == direction)
        calls = [{"type": "function_call", "name": "search_transport", "call_id": str(index),
                  "arguments": json.dumps({"filters_json": json.dumps({"direction": direction}), "offset": 0, "limit": 2})}
                 for index, direction in enumerate(("outbound", "return"))]
        decision = Reply(text=json.dumps({"status": "completed", "decision": directions, "unresolved": []}))
        events = [{"kind": kind, "activity_index": None, "start_at": None, "duration_minutes": None,
                   "mode": None, "route_id": None} for kind in ("outbound", "return")]
        nested = Reply(text=json.dumps({"status": "completed", "decision": {"events": events}, "unresolved": []}))
        for result in (nested, Reply(text="broken JSON")):
            with self.subTest(valid=result is nested), scratch() as directory:
                runtime = Runtime("probe-tests", limits=Limits(**self.config["probe_limits"]), pricing=RATES)
                registry = ToolRegistry(self.dataset.catalogs, self.request, runtime,
                                        route_evidence=RouteEvidence(RouteStore(Path(directory) / "routes.sqlite"),
                                                                    self.dataset.locations, self.dataset.manifest))
                client = ScriptedClient([Reply(output=calls), decision, result])
                if result is nested:
                    run_probes(client, registry)
                    self.assertEqual(["A", "B", "C"], [e["probe"] for e in runtime.events if e["kind"] == "probe_passed"])
                else:
                    with self.assertRaises(ValueError):
                        run_probes(client, registry)
                self.assertEqual(3, len(client.requests))
                self.assertEqual([], registry.route_evidence.store.ids() if isinstance(registry.route_evidence.store.ids(), list)
                                 else list(registry.route_evidence.store.ids()))

    def test_failed_probe_persists_partial_artifacts_without_full_run(self):
        with scratch() as directory:
            self.config["runs_dir"] = str(directory)
            broken = ScriptedClient([Reply(text="No tool call")])
            with patch.object(runner, "OpenAIClient", return_value=broken), patch.object(
                runner, "open_local", return_value=(None, RouteEvidence(
                    RouteStore(Path(directory) / "empty.sqlite"), self.dataset.locations, self.dataset.manifest))
            ):
                with self.assertRaises(APIUnavailable):
                    authorized_run(self.config, self.dataset, self.request, RATES, {"mode": "fixture"})
            root = Path(directory) / self.request.id
            self.assertTrue((root / "probes.jsonl").exists())
            self.assertTrue((root / "probe_resources.json").exists())
            self.assertFalse((root / "full").exists())

    def test_followup_cap_reuses_verified_probes_and_preserves_every_other_limit(self):
        with scratch() as directory:
            self.config["runs_dir"] = str(directory)
            parent = Path(directory) / "previous"
            original = parent / "full"
            original.mkdir(parents=True)
            (original / "manifest.json").write_text(json.dumps({
                "mode": "real", "scenario_id": self.request.id, "snapshot_hash": "pinned",
                "model": self.config["llm"],
            }), encoding="utf-8")
            rows = [{"kind": "probe_passed", "probe": probe} for probe in ("A", "B", "C")]
            rows.extend([{"kind": "llm_response", "provider_upstream": "OpenAI", "model": "openai/gpt-4.1"}] * 3)
            (parent / "probes.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")

            def persist(target, config, *args, **kwargs):
                target.mkdir()
                (target / "evaluation.json").write_text("{}", encoding="utf-8")
                self.assertEqual(self.config["limits"] | {"cost_usd": .19}, config["limits"])
                self.assertEqual("followup", kwargs["run_id"])
                return {"status": "fixture"}

            with patch.object(runner, "verify_run", return_value=True), patch.object(
                runner, "OpenAIClient", return_value=ScriptedClient([])
            ) as client, patch.object(runner, "_run_new_probes") as probes, patch.object(
                runner, "persist_helsinki_run", side_effect=persist
            ), patch.object(runner, "replay_helsinki_run", return_value={}):
                for cap in (.20, None, float("nan")):
                    with self.assertRaisesRegex(ValueError, "cost cap"):
                        authorized_run(self.config, self.dataset, self.request, RATES, {"snapshot_hash": "pinned"},
                                       run_id="followup", reuse_probes_from="previous", cost_usd=cap)
                client.assert_not_called()
                result = authorized_run(self.config, self.dataset, self.request, RATES, {"snapshot_hash": "pinned"},
                                        run_id="followup", reuse_probes_from="previous", cost_usd=.19)
            self.assertEqual("fixture", result["status"])
            probes.assert_not_called()
            trace = json.loads((Path(directory) / "followup/reused_probes.json").read_text(encoding="utf-8"))
            self.assertEqual(("previous", 0), (trace["source_run_id"], trace["new_llm_calls"]))

    def test_joint_followup_uses_authorized_cap_in_preflight_and_runtime(self):
        joint_path = ROOT / "configs/helsinki.openrouter-joint.toml"
        config = load_config(joint_path)
        check_profile(config)
        self.assertEqual(self.config["limits"], config["limits"])
        self.assertEqual(self.config["probe_limits"], config["probe_limits"])
        with scratch() as directory:
            config["runs_dir"] = str(directory)
            run = Path(directory) / "joint-followup"
            client = ScriptedClient([*[Reply(text="done") for _ in range(3)],
                                     Reply(text='{"status":"insufficient_data","decision":null,"unresolved":["fixture"]}')])

            def no_http_routing(dataset, manifest, store_path, **kwargs):
                return None, RouteEvidence(RouteStore(store_path), dataset.locations, dataset.manifest)

            with patch.object(runner, "OpenAIClient", return_value=client) as factory, patch.object(
                runner, "_reuse_probes", return_value={"source_run_id": "previous", "new_llm_calls": 0}
            ), patch.object(runner, "_run_new_probes") as probes, patch(
                "src.helsinki_runs.open_routing", side_effect=no_http_routing
            ):
                for source, cap in ((None, .30), ("previous", .300001), ("previous", 0),
                                    ("previous", None), ("previous", float("inf")), ("previous", float("nan"))):
                    with self.subTest(source=source, cap=cap), self.assertRaisesRegex(ValueError, "cost cap"):
                        authorized_run(config, self.dataset, self.request, RATES, {}, run_id=run.name,
                                       reuse_probes_from=source, cost_usd=cap)
                self.assertFalse(run.exists())
                factory.assert_not_called()
                result = authorized_run(config, self.dataset, self.request, RATES, {}, run_id=run.name,
                                        reuse_probes_from="previous", cost_usd=.30)
                probes.assert_not_called()
            expected = asdict(Limits(**config["limits"]))
            self.assertEqual(expected, result["resources"]["limits"])
            preflight = json.loads((run / "preflight.json").read_text(encoding="utf-8"))
            self.assertEqual(config["limits"], preflight["limits"])
            for path in (run / "full/manifest.json", run / "full/summary.json"):
                artifact = json.loads(path.read_text(encoding="utf-8"))
                self.assertEqual(expected, artifact["limits"])

    def test_joint_dry_preflight_sees_the_cli_cap_before_checks(self):
        config = load_config(ROOT / "configs/helsinki.openrouter-joint.toml")
        argv = ["runner", "--run-id", "dry-joint", "--reuse-probes-from", "previous", "--cost-usd", "0.29"]
        with patch("sys.argv", argv), patch.object(runner, "load_config", return_value=config), patch.object(
            runner, "preflight", return_value=(self.dataset, self.request, RATES, {"mode": "fixture"})
        ) as preflight, patch.object(runner, "authorized_run") as authorized, patch("builtins.print"):
            self.assertEqual(0, runner.main())
        self.assertEqual(config["limits"] | {"cost_usd": .29}, preflight.call_args.args[0]["limits"])
        self.assertEqual(.30, config["limits"]["cost_usd"])
        authorized.assert_not_called()

