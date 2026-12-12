"""Replay the first OpenRouter decisions and exercise the fixed transport recovery branch offline."""

import json
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from src.architectures.decision_checks import DecisionChecks
from src.architectures.decisions import WorkflowState
from src.architectures.typed_workflow import _submit, run_typed_workflow
from src.contracts import digest, jsonable, read_json
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case, persist_helsinki_run
from src.llm import Reply, ScriptedClient
from src.routing.evidence import RouteEvidence
from src.routing.store import RouteStore
from src.runtime import Limits, Runtime
from src.tools import ToolRegistry
from tests.routing_support import ROOT, scratch
from tests.test_routing import helsinki_available
from tests.test_workflow_decisions import response, tool


FIXTURE = ROOT / "tests/routing_fixtures/task11_fixed_workflow.json"
INSUFFICIENT = Reply(text='{"status":"insufficient_data","decision":null,"unresolved":["Itinerary evidence not supplied by replay"]}')


def later_search(start="16:00"):
    filters = {"direction": "return", "service_date": "2026-12-20", "departure_time_from": start}
    return Reply(output=[tool("search_transport", {"filters_json": json.dumps(filters), "offset": 0, "limit": 3})])


def user_task(call):
    return json.loads(next(message["content"] for message in call["messages"] if message["role"] == "user"))


@unittest.skipUnless(helsinki_available(), "Helsinki timezone data required")
class Task12WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config(ROOT / "configs/helsinki.openrouter.toml")
        artifact = read_json(FIXTURE)
        cls.dataset, cls.request = load_pilot_case(cls.config, artifact["scenario"])
        if digest(cls.dataset.catalogs) != artifact["snapshot_hash"]:
            raise AssertionError("Replay snapshot differs from the original run")
        cls.original = [
            Reply(output=record["output"], text=next((item["content"] for item in record["output"]
                                                    if item.get("role") == "assistant"), ""))
            for record in artifact["responses"]
        ]
        cls.pair = json.loads(cls.original[3].text)["decision"]
        cls.stay = json.loads(cls.original[7].text)["decision"]
        cls.activities = json.loads(cls.original[11].text)["decision"]

    def registry(self, request=None, *, limits=None):
        runtime = Runtime("task12-replay", limits=limits or Limits(**self.config["limits"]),
                          pricing=read_json(ROOT / self.config["pricing"]))
        return ToolRegistry(self.dataset.catalogs, request or self.request, runtime,
                            route_evidence=RouteEvidence(SimpleNamespace(), self.dataset.locations, self.dataset.manifest),
                            snapshot_policy=self.config["snapshot_feasibility_policy"], workflow_contract="typed_decisions")

    def run_replay(self, replies, registry=None):
        registry = registry or self.registry()
        client = ScriptedClient(replies)
        result = run_typed_workflow(client, registry)
        return result, client.requests, registry.runtime.events

    @staticmethod
    def events(events, kind):
        return [event for event in events if event["kind"] == kind]

    def late_pair(self, return_id="hel_transport_073"):
        return {**self.pair, "return_id": return_id}

    def test_a_to_c_and_o_time_search_discovery_submission(self):
        result, calls, events = self.run_replay([
            *self.original[:2], later_search(), self.original[2], response(self.late_pair()),
            *self.original[4:12], INSUFFICIENT,
        ])
        pages = [e["result"] for e in self.events(events, "tool_result") if e["name"] == "search_transport"]
        self.assertEqual(["06:20", "07:00", "07:10"], [r["departure_at"][11:16] for r in pages[1]["items"]])
        instructions = user_task(calls[1])["transport_rules"]
        self.assertIn("required events fall on the return date", instructions)
        self.assertIn("departure_time_from", instructions)
        self.assertIn("departure_time_to", instructions)
        self.assertNotIn("16:00", instructions)
        self.assertNotIn("hel_transport_073", instructions)
        self.assertEqual(29, pages[2]["total"])
        self.assertEqual(["16:20", "16:30", "17:00"], [r["departure_at"][11:16] for r in pages[2]["items"]])
        self.assertEqual([r["id"] for r in pages[2]["items"]],
                         [r["id"] for r in user_task(calls[4])["evidence"][2]["items"]])
        self.assertEqual(instructions, user_task(calls[4])["transport_rules"])
        self.assertTrue(all(call["tools"] and call["schema"] is None or
                            not call["tools"] and call["schema"] is not None for call in calls))
        self.assertEqual("completed", result["workflow_state"]["stages"]["activities"]["status"])
        self.assertFalse(self.events(events, "transport_backtrack"))

    def test_d_to_g_and_q_real_replay_with_one_scripted_transport_revision(self):
        result, calls, events = self.run_replay([
            *self.original[:12], later_search(), Reply(text="done"), response(self.late_pair()), INSUFFICIENT,
        ])
        backtrack, = self.events(events, "transport_backtrack")
        self.assertEqual("2026-12-20", backtrack["diagnostics"][0]["actual"])
        diag = backtrack["diagnostics"][0]
        self.assertEqual("activity_window_too_short", diag["code"])
        self.assertFalse(diag["repairable"])
        details = diag["details"]
        self.assertEqual(("transport", ["return_id"]), (details["related_stage"], details["blocked_transport_fields"]))
        self.assertEqual(("hel_place_002", 90, [], 90, 20),
                         (details["offer_id"], details["minimum_minutes"], details["available_intersections"],
                          details["missing_minutes"], details["departure_buffer_minutes"]))
        self.assertEqual("2026-12-19T06:09:00+02:00", details["outbound_arrival"])
        self.assertEqual("2026-12-20T07:00:00+02:00", details["return_departure"])
        self.assertEqual("2026-12-20T06:40:00+02:00", details["return_cutoff"])
        self.assertEqual("2026-12-20T10:00:00+02:00", details["opening_hours"][0][0])
        self.assertEqual(self.pair, details["transport_decision"])
        self.assertEqual(self.activities, backtrack["state"]["stages"]["activities"]["partial"])
        revision = user_task(calls[12])["transport_revision"]
        self.assertEqual(self.pair, revision["previous_decision"])
        self.assertIn("hel_transport_073", json.dumps(user_task(calls[14])["evidence"]))
        self.assertEqual(self.late_pair(), result["workflow_state"]["stages"]["transport"]["decision"])
        self.assertEqual(self.stay, result["workflow_state"]["stages"]["stay"]["decision"])
        self.assertEqual(self.activities, result["workflow_state"]["stages"]["activities"]["decision"])
        self.assertEqual([("stay", True), ("activities", True)],
                         [(e["stage"], e["preserved"]) for e in self.events(events, "dependency_recheck")])
        self.assertEqual("insufficient_data", result["status"])
        self.assertEqual([], result["plans"])
        self.assertIn("route", user_task(calls[-1])["draft_rules"])

    def test_h_rechecks_and_repairs_only_incompatible_dependent_fields(self):
        request = replace(self.request, budget_kopecks=13000)
        original = jsonable(self.activities)
        amended = jsonable(original)
        amended["activities"][1]["meal_type"] = "dinner"
        result, calls, events = self.run_replay([
            *self.original[:11], response(amended), later_search(), Reply(text="done"),
            response(self.late_pair("hel_transport_075")), Reply(text='{"fix_0":"hel_stay_002"}'),
            Reply(text='{"fix_0":"snack"}'), INSUFFICIENT,
        ], self.registry(request))
        rechecks = self.events(events, "dependency_recheck")
        self.assertEqual([("stay", False, "quoted_budget_exceeded"), ("activities", False, "meal_type_unavailable")],
                         [(e["stage"], e["preserved"], e["diagnostics"][0]["code"]) for e in rechecks])
        self.assertEqual({"fix_0": ["offer_id"]}, user_task(calls[15])["repair_fields"])
        self.assertEqual({"fix_0": ["activities", 1, "meal_type"]}, user_task(calls[16])["repair_fields"])
        self.assertEqual([], calls[15]["tools"])
        self.assertEqual([], calls[16]["tools"])
        self.assertEqual(original, result["workflow_state"]["stages"]["activities"]["decision"])
        self.assertEqual({"offer_id": "hel_stay_002", "rooms": 1}, result["workflow_state"]["stages"]["stay"]["decision"])

    def test_i_same_conflicting_ticket_never_accepted_again(self):
        reply = Reply(text=json.dumps({"fix_0": self.pair["return_id"]}))
        result, calls, events = self.run_replay([
            *self.original[:12], later_search(), Reply(text="done"), response(self.pair), reply, reply,
        ])
        self.assertEqual(17, len(calls))
        self.assertEqual(1, len(self.events(events, "transport_backtrack")))
        self.assertIn("transport_conflict_unchanged", " ".join(result["unresolved"]))
        self.assertEqual(1, result["workflow_state"]["stages"]["transport"]["version"])
        self.assertEqual("invalid_decision", result["status"])

    def test_j_different_but_still_conflicting_ticket_cannot_start_second_transition(self):
        result, _, events = self.run_replay([
            *self.original[:12], later_search("07:10"), Reply(text="done"), response(self.late_pair("hel_transport_051")),
        ])
        self.assertEqual(1, len(self.events(events, "transport_backtrack")))
        self.assertEqual(1, len(self.events(events, "transport_backtrack_limit")))
        self.assertIn("transport_backtrack_limit", " ".join(result["unresolved"]))
        self.assertEqual("invalid_decision", result["status"])

    def test_k_global_budget_preserves_completed_and_partial_decisions(self):
        limits = Limits(**{**self.config["limits"], "llm_attempts": 12})
        result, calls, events = self.run_replay(self.original[:12], self.registry(limits=limits))
        state = result["workflow_state"]["stages"]
        self.assertEqual(12, len(calls))
        self.assertEqual("budget_exhausted", result["status"])
        self.assertEqual(self.pair, state["transport"]["decision"])
        self.assertEqual(self.stay, state["stay"]["decision"])
        self.assertEqual(self.activities, state["activities"]["partial"])
        self.assertEqual(1, len(self.events(events, "transport_backtrack")))

    def test_l_m_get_item_preserves_id_contract(self):
        registry = self.registry()
        failed = registry.execute("get_item", {"id": "hel_stay_loc_003"})
        self.assertEqual("location_id_requires_offer_id", failed["error"])
        self.assertGreater(failed["matching_offer_count"], 1)
        self.assertIn("offer_id from search_stays", failed["message"])
        self.assertNotIn("offer_id", failed)
        self.assertEqual("hel_stay_003", registry.execute("get_item", {"id": "hel_stay_003"})["id"])
        self.assertEqual("ValueError", registry.execute("get_item", {"id": "unknown"})["error"])

    def test_n_missing_coverage_appends_without_replacing_correct_days(self):
        registry = self.registry()
        state = WorkflowState(registry.request, 1)
        checks = DecisionChecks(state, registry)
        state.stages["transport"] = _submit(ScriptedClient([response(self.late_pair())]), registry, "transport", {}, checks)
        saturday, sunday = self.activities["activities"][:2], self.activities["activities"][2:]
        client = ScriptedClient([response({"activities": saturday}), Reply(text=json.dumps({"fix_0": sunday}))])
        result = _submit(client, registry, "activities", {}, checks)
        self.assertEqual({"fix_0": "append"}, user_task(client.requests[1])["repair_operations"])
        self.assertEqual("completed", result.status)
        self.assertEqual(self.activities, jsonable(result.decision))

    def test_p_early_return_available_when_second_day_coverage_is_optional(self):
        request = replace(self.request, constraints=replace(
            self.request.constraints, activities_on_both_dates=False, meals_on_both_dates=False))
        result, _, events = self.run_replay([
            *self.original[:11], response({"activities": self.activities["activities"][:2]}), INSUFFICIENT,
        ], self.registry(request))
        self.assertEqual(self.pair, result["workflow_state"]["stages"]["transport"]["decision"])
        self.assertEqual("completed", result["workflow_state"]["stages"]["activities"]["status"])
        self.assertFalse(self.events(events, "transport_backtrack"))

    def test_filter_distinction_preserves_exact_search(self):
        registry = self.registry()
        query = {"offset": 0, "limit": 3}
        exact = registry.execute("search_places", dict(query, filters_json='{"category":"museum"}'))
        tag = registry.execute("search_places", dict(query, filters_json='{"tag":"museum"}'))
        self.assertEqual([], exact["items"])
        self.assertEqual({"category": "museum"}, exact["filters"])
        self.assertIn("tag", exact["filter_guidance"])
        self.assertGreater(tag["total"], 0)

    def test_full_artifact_and_route_store_are_isolated_by_run_id(self):
        def offline_evidence(dataset, manifest, path, **kwargs):
            return None, RouteEvidence(RouteStore(path), dataset.locations, dataset.manifest)

        with scratch() as directory, patch("src.helsinki_runs.open_routing", side_effect=offline_evidence):
            for run_id in ("first", "second"):
                target = directory / run_id / "full"
                persist_helsinki_run(target, self.config, "workflow", self.request.id,
                                     ScriptedClient([*self.original[:3], INSUFFICIENT]),
                                     {"weights": {"culture": 1.0}, "answers": {}}, run_id=run_id)
                self.assertEqual(run_id, read_json(target / "manifest.json")["run_id"])
                self.assertEqual(run_id, read_json(target / "result.json")["run_id"])
                self.assertEqual((), RouteStore(target / "routes.sqlite", read_only=True).ids())
