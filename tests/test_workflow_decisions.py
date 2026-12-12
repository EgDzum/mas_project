import json
import unittest
from dataclasses import replace
from types import SimpleNamespace
from unittest.mock import patch

from src.architectures.decision_checks import DecisionChecks
from src.architectures.decisions import WorkflowState
from src.architectures.typed_workflow import _submit
from src.experiments import load_config, run_one
from src.batch import verify_run
from src.contracts import read_json
from src.helsinki_runs import load_pilot_case, persist_helsinki_run, replay_helsinki_run
from src.llm import APIUnavailable, Reply, ScriptedClient
from src.routing.evidence import RouteEvidence
from src.routing.store import RouteStore
from src.runtime import Limits, Runtime
from src.simulator import UserSimulator
from src.tools import ToolRegistry
from tests.routing_support import ROOT, scratch
from tests.test_routing import helsinki_available


PAIR = {"outbound_id": "hel_transport_016", "return_id": "hel_transport_081"}
STAY = {"offer_id": "hel_stay_004", "rooms": 1}
ACTIVITIES = {"activities": [
    {"kind": "visit", "offer_id": "hel_place_002", "date": "2026-12-19", "meal_type": None, "booking_id": None},
    {"kind": "meal", "offer_id": "hel_food_005", "date": "2026-12-19", "meal_type": "lunch", "booking_id": None},
    {"kind": "visit", "offer_id": "hel_place_004", "date": "2026-12-20", "meal_type": None, "booking_id": None},
    {"kind": "meal", "offer_id": "hel_food_009", "date": "2026-12-20", "meal_type": "lunch", "booking_id": None},
]}
PROFILE = {"weights": {"culture": 1.0}, "answers": {"pace": "relaxed", "economy": "PRIVATE_VALUE"}}


def event(kind, day=None, time=None, duration=None, activity_index=None, mode=None):
    return {"kind": kind, "activity_index": activity_index,
            "start_at": f"2026-12-{day}T{time}:00+02:00" if day else None,
            "duration_minutes": duration, "mode": mode, "route_id": None}


ITINERARY = {"events": [
    event("outbound"),
    event("transfer", 19, "11:00", mode="walk"),
    event("visit", 19, "11:35", 90, 0),
    event("transfer", 19, "13:10", mode="walk"),
    event("meal", 19, "13:35", 30, 1),
    event("transfer", 19, "14:10", mode="walk"),
    event("check_in", 19, "15:00"),
    event("rest", 19, "22:00", 540),
    event("check_out", 20, "10:00"),
    event("transfer", 20, "10:10", mode="walk"),
    event("visit", 20, "11:15", 75, 2),
    event("transfer", 20, "12:45", mode="walk"),
    event("meal", 20, "13:20", 60, 3),
    event("transfer", 20, "15:00", mode="walk"),
    event("buffer", 20, "18:30", 25),
    event("return"),
]}


def response(decision):
    return Reply(text=json.dumps({"status": "completed", "decision": decision, "unresolved": []}))


def tool(name, args, index=1):
    return {"type": "function_call", "name": name, "arguments": json.dumps(args), "call_id": f"call-{index}"}


@unittest.skipUnless(helsinki_available(), "Helsinki timezone data required")
class WorkflowDecisionTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        config = load_config(ROOT / "configs/helsinki.ollama.toml")
        cls.dataset, cls.request = load_pilot_case(config, "helsinki_smoke_01")
        cls.evidence = RouteEvidence(SimpleNamespace(get=lambda id_: None), cls.dataset.locations, cls.dataset.manifest)

    def setUp(self):
        self.runtime = Runtime("decisions")
        self.registry = ToolRegistry(self.dataset.catalogs, self.request, self.runtime, UserSimulator(PROFILE),
                                     route_evidence=self.evidence, snapshot_policy="helsinki_snapshot_v1",
                                     workflow_contract="typed_decisions")
        self.state = WorkflowState(self.request, 1)
        self.checks = DecisionChecks(self.state, self.registry)

    def submit(self, stage, *replies):
        client = ScriptedClient(replies)
        result = _submit(client, self.registry, stage, {}, self.checks)
        return result, client

    def prepare(self):
        for stage, decision in (("transport", PAIR), ("stay", STAY), ("activities", ACTIVITIES)):
            result, _ = self.submit(stage, response(decision))
            self.assertEqual("completed", result.status, result.diagnostics)
            self.state.stages[stage] = result

    def test_transport_semantics(self):
        result, _ = self.submit("transport", response(PAIR))
        self.assertEqual(("completed", PAIR["return_id"]), (result.status, result.decision.return_id))
        for ref, code in ((PAIR["outbound_id"], "transport_direction"), ("missing", "unknown_id"),
                          (STAY["offer_id"], "wrong_catalog")):
            with self.subTest(ref=ref):
                _, issues = self.checks.validate("transport", {**PAIR, "return_id": ref})
                self.assertIn(code, {i.code for i in issues})
        original = self.checks.catalogs["transport"][PAIR["return_id"]]
        self.checks.catalogs["transport"][original.id] = replace(original, service_date=self.request.start_date)
        _, issues = self.checks.validate("transport", PAIR)
        self.assertIn("transport_date", {i.code for i in issues})

    def test_missing_return_repairs_only_missing_field(self):
        result, client = self.submit("transport", response({"outbound_id": PAIR["outbound_id"]}),
                                     Reply(text=json.dumps({"fix_0": PAIR["return_id"]})))
        self.assertEqual("completed", result.status)
        self.assertEqual(PAIR["outbound_id"], result.decision.outbound_id)
        self.assertEqual(["fix_0"], client.requests[-1]["schema"]["required"])
        self.assertIn('["return_id"]', client.requests[-1]["messages"][1]["content"])

    def test_stay_capacity_and_physical_id(self):
        self.prepare()
        original = self.checks.catalogs["stays"][STAY["offer_id"]]
        for capacity, accepted in ((1, False), (3, True)):
            self.checks.catalogs["stays"][original.id] = replace(original, room_capacity_adults=capacity)
            decision, issues = self.checks.validate("stay", STAY)
            self.assertEqual(accepted, bool(decision))
            self.assertEqual(accepted, not issues)
        _, issues = self.checks.validate("stay", {**STAY, "offer_id": original.location_id})
        self.assertEqual("unknown_id", issues[0].code)

    def test_array_repair_preserves_siblings_and_distinguishes_hours(self):
        bad = {"activities": [*ACTIVITIES["activities"]]}
        good = bad["activities"][1]
        bad["activities"][1] = {**good, "meal_type": "invalid"}
        result, client = self.submit("activities", response(bad), Reply(text='{"fix_0":"lunch"}'))
        self.assertEqual("completed", result.status, result.diagnostics)
        self.assertEqual(ACTIVITIES["activities"][0]["offer_id"], result.decision.activities[0].offer_id)
        self.assertIn('["activities", 1, "meal_type"]', client.requests[-1]["messages"][1]["content"])
        visit = self.checks.catalogs["places"][ACTIVITIES["activities"][0]["offer_id"]]
        for status, expected in (("unknown", "opening_hours_unknown"), ("closed", "activity_closed")):
            self.checks.catalogs["places"][visit.id] = replace(visit, opening_hours=[
                replace(visit.opening_hours[0], status=status, intervals=[])])
            _, issues = self.checks.validate("activities", ACTIVITIES)
            self.assertEqual(expected, issues[0].code)

    def test_itinerary_postconditions_and_unknown_route(self):
        self.prepare()
        result, _ = self.submit("itinerary", response(ITINERARY))
        self.assertEqual("completed", result.status, result.diagnostics)
        self.assertIsNone(result.decision.events[0].start_at)
        bad = {"events": [*ITINERARY["events"]]}
        bad["events"][1] = {**bad["events"][1], "route_id": "route_" + "0" * 64}
        _, issues = self.checks.validate("itinerary", bad)
        self.assertIn("unknown_route", {i.code for i in issues})

    def test_empty_markdown_and_truncated_submissions_are_bounded(self):
        result, client = self.submit("transport", Reply(text="**Done**"), Reply(text='{"status":'),
                                     response(None))
        self.assertEqual(("invalid_decision", 3, "empty_decision"),
                         (result.status, len(client.requests), result.diagnostics[0].code))
        empty = response({"activities": []})
        result, _ = self.submit("activities", empty, Reply(text='{"fix_0":[]}'), Reply(text='{"fix_0":[]}'))
        self.assertEqual("empty_activities", result.diagnostics[0].code)

    def test_replay_discovers_separately_and_persists_draft_only(self):
        ask = {"topic": "pace", "text": "Pace?", "options": []}
        repeated = Reply(output=[tool("ask_user", ask), tool("ask_user", {**ask, "text": "Preferred pace?"}, 2)])
        search = Reply(output=[tool("search_transport", {"filters_json": "{}", "limit": 1, "offset": 0})])
        client = ScriptedClient([repeated, Reply(text="done"), search, Reply(text="done"), response(PAIR),
                                 Reply(text="done"), response(STAY), Reply(text="done"), response(ACTIVITIES),
                                 response(ITINERARY)])
        with patch("src.architectures.candidate_workflow.complete_candidate",
                   side_effect=lambda c, r, state: (state, "draft_ready", [], "Decision stage test", [])):
            result, details, _, _ = run_one("workflow", self.request, self.dataset.catalogs, client, self.runtime,
                                        PROFILE, route_evidence=self.evidence, workflow_contract="typed_decisions",
                                        snapshot_policy="helsinki_snapshot_v1", alternative_limit=1)
        self.assertEqual(("draft_ready", [], 1), (result.status, result.plans, result.resources["questions"]))
        state = details["versions"][0]["workflow_state"]
        self.assertEqual({"pace": "relaxed"}, state["revealed_preferences"])
        self.assertTrue(state["stages"]["transport"]["tool_refs"])
        self.assertEqual(["clarification", "transport", "stay", "activities", "itinerary"], list(state["stages"]))
        itinerary = client.requests[-1]
        self.assertEqual([], itinerary["tools"])
        self.assertEqual("array", itinerary["schema"]["properties"]["decision"]["anyOf"][0]["properties"]["events"]["type"])
        context = itinerary["messages"][-1]["content"]
        self.assertIn("outbound_arrival", context)
        self.assertNotIn("price", context)
        self.assertNotIn("original_fields", context)
        self.assertNotIn("PRIVATE_VALUE", json.dumps(client.requests))
        self.assertNotIn("plans_json", json.dumps(client.requests))
        self.assertIsNone(client.requests[2]["schema"])

    def test_stage_budget_and_provider_error(self):
        client = ScriptedClient([Reply(text="done"), *[Reply(output=[tool(
            "search_transport", {"filters_json": "{}", "limit": 1, "offset": 0})]) for _ in range(3)],
            Reply(text='{"status":"insufficient_data","decision":null,"unresolved":["No suitable return"]}')])
        result, details, _, _ = run_one("workflow", self.request, self.dataset.catalogs, client, self.runtime,
                                       PROFILE, route_evidence=self.evidence, workflow_contract="typed_decisions")
        self.assertEqual("insufficient_data", result.status)
        self.assertEqual(5, len(client.requests))
        self.assertNotIn("stay", details["versions"][0]["workflow_state"]["stages"])
        self.runtime.limits = Limits(llm_attempts=0)
        limited, _ = self.submit("transport", response(PAIR))
        self.assertEqual("resource_limit", limited.status)

        class BrokenClient:
            def generate(self, *args):
                raise APIUnavailable("provider stopped")

        failure = _submit(BrokenClient(), self.registry, "transport", {}, self.checks)
        self.assertEqual("provider_error", failure.status)

    def test_configured_run_seals_draft_and_replays_evaluation(self):
        config = load_config(ROOT / "configs/helsinki.ollama.toml")
        client = ScriptedClient([Reply(text="done"), Reply(text="done"), response(PAIR),
                                 Reply(text="done"), response(STAY), Reply(text="done"), response(ACTIVITIES),
                                 response(ITINERARY)])

        def offline_evidence(dataset, manifest, path, **kwargs):
            return None, RouteEvidence(RouteStore(path), dataset.locations, dataset.manifest)

        with (scratch() as directory, patch("src.helsinki_runs.open_routing", side_effect=offline_evidence),
              patch("src.architectures.candidate_workflow.complete_candidate",
                    side_effect=lambda c, r, state: (state, "draft_ready", [], "Decision stage test", []))):
            target = directory / "typed"
            saved = persist_helsinki_run(target, config, "workflow", self.request.id, client, PROFILE)
            self.assertEqual("draft_ready", saved["status"])
            self.assertTrue(verify_run(target))
            self.assertEqual("typed_decisions", read_json(target / "manifest.json")["workflow_contract"])
            self.assertFalse(read_json(target / "route_index.json")["route_ids"])
            state = read_json(target / "candidates.json")["versions"][0]["workflow_state"]
            self.assertEqual("completed", state["stages"]["itinerary"]["status"])
            self.assertEqual(read_json(target / "evaluation.json"), replay_helsinki_run(target, config, PROFILE))

