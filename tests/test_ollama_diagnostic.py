import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from src.architectures.common import SUMMARY_SCHEMA, session
from src.checks.snapshot_feasibility import assess_snapshot
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case
from src.llm import APIUnavailable, Reply, ScriptedClient
from src.ollama import LOCAL_ENDPOINT, LOCAL_PRICING, OllamaClient
from src.runtime import Limits, Runtime
from src.tools import ToolRegistry
from tests.fixtures import make_dataset
from tests.full_fixtures import parsed
from tests.routing_support import ROOT
from tests.test_routing import helsinki_available


class OllamaTests(unittest.TestCase):
    config = {"provider": "ollama", "base_url": LOCAL_ENDPOINT, "model": "qwen2.5:7b"}

    def test_only_local_installed_model(self):
        with self.assertRaises(APIUnavailable):
            OllamaClient({**self.config, "base_url": "https://example.com"})
        with patch.object(OllamaClient, "request_json", return_value={"models": []}):
            with self.assertRaisesRegex(APIUnavailable, "not installed"):
                OllamaClient(self.config)

    def test_native_tool_history_schema_and_usage(self):
        result = {"done": True, "done_reason": "stop", "model": "qwen2.5:7b", "prompt_eval_count": 14,
                  "eval_count": 2, "message": {"role": "assistant", "thinking": "scratch", "content": "{}"}}
        with patch.object(OllamaClient, "request_json", side_effect=[{"models": [
                {"name": "qwen2.5:7b", "size": 1, "digest": "test"}]}, result]) as call:
            client = OllamaClient(self.config)
            runtime = Runtime("local-test", limits=Limits(max_output_tokens=32), pricing=LOCAL_PRICING)
            history = [{"role": "user", "content": "query"}, {"type": "function_call", "name": "get_item",
                       "arguments": '{"id":"a"}', "call_id": "id"},
                       {"type": "function_call_output", "call_id": "id", "output": "{}"}]
            schema = {"type": "object"}
            reply = client.generate(history, [], runtime, "test", schema)
            payload = call.call_args.args[1]
            self.assertEqual(schema, payload["format"])
            self.assertEqual("get_item", payload["messages"][-1]["tool_name"])
            self.assertEqual({"id": "a"}, payload["messages"][-2]["tool_calls"][0]["function"]["arguments"])
            self.assertEqual("{}", reply.text)
            self.assertEqual(0, runtime.summary()["cost_usd"])
            self.assertEqual(14, runtime.counts["input_tokens"])

    def test_native_object_is_encoded_for_declared_json_string_argument(self):
        tool = {"type": "function", "name": "search_transport", "description": "Search offers",
                "parameters": {"type": "object", "properties": {"filters_json": {"type": "string"}}}}
        arguments = {"filters_json": {"direction": "outbound"}, "limit": 2}
        result = {"done": True, "done_reason": "stop", "prompt_eval_count": 14, "eval_count": 2,
                  "message": {"tool_calls": [{"function": {"name": tool["name"], "arguments": arguments}}]}}
        installed = {"models": [{"name": "qwen2.5:7b", "size": 1, "digest": "test"}]}
        with patch.object(OllamaClient, "request_json", side_effect=[installed, result]) as call:
            runtime = Runtime("local-test", limits=Limits(max_output_tokens=32), pricing=LOCAL_PRICING)
            reply = OllamaClient(self.config).generate([{"role": "user", "content": "query"}], [tool], runtime, "test",
                                                       {"type": "object"})
        payload = call.call_args.args[1]
        self.assertNotIn("format", payload)
        self.assertEqual(["system", "user"], [m["role"] for m in payload["messages"]])
        wire = json.loads(reply.output[0]["arguments"])
        self.assertEqual({"direction": "outbound"}, json.loads(wire["filters_json"]))
        self.assertEqual(2, wire["limit"])
        self.assertIsInstance(arguments["filters_json"], dict)


@unittest.skipUnless(helsinki_available(), "Helsinki timezone data required")
class SnapshotPolicyTests(unittest.TestCase):
    def test_repeated_search_keeps_full_log_and_compact_model_history(self):
        dataset, request = load_pilot_case(load_config(ROOT / "configs/helsinki.ollama.toml"), "helsinki_smoke_01")
        runtime = Runtime("repeat-search")
        registry = ToolRegistry(dataset.catalogs, request, runtime)
        calls = [Reply(output=[{"type": "function_call", "name": "search_transport", "call_id": call_id,
                                "arguments": json.dumps({"filters_json": filters, "offset": 0, "limit": 2})}])
                 for call_id, filters in (("first", '{"direction":"outbound"}'), ("second", '{ "direction": "outbound" }'))]
        client = ScriptedClient([*calls, Reply(text='{"summary":"done"}')])
        session(client, registry, "workflow", {}, schema=SUMMARY_SCHEMA, allowed=["search_transport"])
        shown = [json.loads(m["output"]) for m in client.requests[-1]["messages"] if m.get("type") == "function_call_output"]
        self.assertEqual("page_already_shown", shown[-1]["status"])
        self.assertEqual("first", shown[-1]["previous_call_id"])
        self.assertEqual(2, len(shown[0]["items"]))
        self.assertEqual(2, runtime.counts["tools"])
        logged = [event["result"] for event in runtime.events if event["kind"] == "tool_result"]
        self.assertEqual(logged[0], logged[1])
        self.assertEqual(registry.search_view("search_transport", logged[0]), shown[0])
        self.assertEqual(1830, logged[0]["items"][0]["price"]["amount_minor"])
        self.assertEqual("18.30 EUR/adult", shown[0]["items"][0]["price"]["amount"])
        self.assertEqual("36.60 EUR/group (2 adults)", shown[0]["items"][0]["price"]["group"])

    def test_pilot_filters_preserve_unverified_requirements(self):
        dataset, request = load_pilot_case(load_config(ROOT / "configs/helsinki.ollama.toml"), "helsinki_smoke_01")
        registry = ToolRegistry(dataset.catalogs, request, Runtime("helsinki-search"), snapshot_policy="helsinki_snapshot_v1")

        def search(kind, filters):
            return registry.execute(f"search_{kind}", {"filters_json": json.dumps(filters), "offset": 0, "limit": 2})

        for kind, requested in (
            ("transport", {"seat_class": "standard", "available_seats": 2, "refundable": True, "baggage_included": True}),
            ("stays", {"available_rooms": 1, "genius": False, "availability_status": "available"}),
            ("food", {"reservation_required": False, "price_basis": "per person"}),
        ):
            with self.subTest(kind=kind):
                result = search(kind, requested)
                self.assertEqual("unsupported_snapshot_filters", result["error"])
                self.assertEqual(requested, result["unsupported_filters"])
                self.assertNotIn("items", result)
                self.assertTrue(set(requested).isdisjoint(result["supported_filters"]))
        self.assertEqual(62, search("transport", {"direction": "outbound"})["total"])
        self.assertEqual(60, search("transport", {"direction": "return"})["total"])
        late = search("transport", {"direction": "return", "departure_time_from": "15:00", "departure_time_to": "20:00"})
        self.assertGreater(late["total"], 0)
        self.assertTrue(all("15:00" <= item["departure_at"][11:16] <= "20:00" for item in late["items"]))
        for bounds in ({"departure_time_from": "9:00"}, {"departure_time_from": "18:00", "departure_time_to": "10:00"}):
            self.assertEqual("ValueError", search("transport", bounds)["error"])
        self.assertGreater(search("stays", {"room_capacity_adults": 2})["total"], 0)
        self.assertIn("diagnostic", search("transport", {"direction": "outbound", "service_date": "2026-12-20"}))
        transport = next(d for d in registry.definitions if d["name"] == "search_transport")
        self.assertIn("Supported filters: direction, service_date, mode, id, departure_time_from, departure_time_to.",
                      transport["description"])
        self.assertEqual({"filters_json", "offset", "limit"}, set(transport["parameters"]["required"]))

    def test_snapshot_budget_residual_route_issue_and_capacity(self):
        dataset, request = load_pilot_case(load_config(ROOT / "configs/helsinki.ollama.toml"), "helsinki_smoke_01")
        raw = make_dataset()["plan"]
        raw.update(snapshot_id=request.snapshot_id, scenario_id=request.id, timezone=request.timezone,
                   selected_stay={"reference_id": "hel_stay_003", "rooms": 1, "nights": 1}, items=[{
                       "id": "meal", "day": 1, "type": "meal", "reference_id": "hel_food_003", "label": "snack",
                       "meal_type": "snack", "quantity": 2, "start_at": "2026-12-19T13:00+02:00", "end_at": "2026-12-19T13:45+02:00"}])
        strict = {"exit_code": 3, "full_trip_feasibility_evaluated": True, "input_errors": [], "violations": [],
                  "incomplete_data": [{"code": "BOOKING_UNCONFIRMED", "object_id": "meal"},
                                      {"code": "UNKNOWN_FULL_PRICE", "object_id": "hel_stay_003"}],
                  "cost": {"estimate_minor": 24160, "lines": [{"reference_id": "hel_stay_003", "cost_minor": 22400, "label": "stay"},
                                                              {"reference_id": "hel_food_003", "cost_minor": 1760, "label": "meal"}]}}
        report = assess_snapshot(dataset.catalogs, request, raw, strict)
        self.assertEqual(("passed", 24160, 3), (report["status"], report["experimental_total_minor"], strict["exit_code"]))
        self.assertIn("cafes_modelled_as_walk_in", {a["rule"] for a in report["assumptions"]})
        self.assertEqual("failed", assess_snapshot(dataset.catalogs, replace(request, budget_kopecks=100), raw, strict)["status"])
        self.assertEqual("incomplete", assess_snapshot(dataset.catalogs, request, raw, {**strict,
                         "incomplete_data": [{"code": "ROUTE_UNCONFIRMED", "object_id": "meal"}]})["status"])
        stays = dataset.catalogs["stays"]
        altered = [replace(s, source=replace(s.source, original_fields={**s.source.original_fields, "reported_available_rooms": 0}))
                   if s.id == "hel_stay_003" else s for s in stays.items]
        blocked = assess_snapshot({**dataset.catalogs, "stays": replace(stays, items=altered)}, request, raw, strict)
        self.assertEqual("failed", blocked["status"])
        self.assertEqual("SNAPSHOT_INSUFFICIENT_INVENTORY", blocked["violations"][0]["code"])


class LegacySearchTests(unittest.TestCase):
    def test_filter_by_seat_class_remains_available(self):
        catalogs, request, _ = parsed()
        registry = ToolRegistry(catalogs, request, Runtime("legacy-search"))
        value = next(row["seat_class"] for row in registry.rows["transport"] if row["seat_class"])
        result = registry.execute("search_transport", {"filters_json": json.dumps({"seat_class": value}), "offset": 0, "limit": 2})
        self.assertGreater(result["total"], 0)
        self.assertTrue(all(row["seat_class"] == value for row in result["items"]))
