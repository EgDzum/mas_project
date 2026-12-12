"""Compiler and replay tests. The engineering control stays in the test harness."""

import json
import unittest
from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime
from pathlib import Path
from unittest.mock import patch

from src.architectures.candidate_workflow import complete_candidate
from src.architectures.decisions import (ActivityChoice, ActivitiesDecision, ItineraryDecision,
                                         ItineraryEvent, StageResult, StayDecision,
                                         TransportDecision, WorkflowState)
from src.architectures.plan_compiler import PlanCompiler, decision_binding
from src.batch import verify_run
from src.checks import validate_trip
from src.checks.snapshot_feasibility import assess_snapshot
from src.contracts import jsonable, read_json
from src.experiments import load_config, run_one
from src.helsinki_runs import load_pilot_case, persist_helsinki_run, replay_helsinki_run
from src.llm import Reply, ScriptedClient
from src.routing import RoutingDataset
from src.routing.evidence import RouteEvidence
from src.routing.models import ActualMode, RouteRequest, RouteStatus, RoutingMode
from src.routing.service import RoutingService, route_identity
from src.routing.store import RouteStore
from src.runtime import Limits, Runtime
from src.tools import ToolRegistry
from tests.helsinki_smoke import RecordedClient, city_requests, control_plan, key
from tests.routing_support import ROOT, scratch
from tests.test_routing import helsinki_available
from tests.test_workflow_decisions import response


PROFILE = {"weights": {"culture": 1.0}, "answers": {}}


def state_from_control(request, plan):
    activity_choices, events = [], []
    tickets = [item["reference_id"] for item in plan["items"] if item["type"] == "transport"]
    for item in plan["items"]:
        kind = item["type"]
        activity_index, route_id = None, None
        start, end = (datetime.fromisoformat(item[k]) for k in ("start_at", "end_at"))
        minutes = int((end - start).total_seconds() // 60)
        if kind in {"meal", "visit"}:
            activity_index = len(activity_choices)
            activity_choices.append(ActivityChoice(kind, item["reference_id"], start.date().isoformat(),
                                                    item.get("meal_type"), item.get("booking_id")))
        if kind == "transport":
            kind = "outbound" if not events else "return"
            start, minutes = None, None
        elif kind == "transfer":
            route_id, minutes = item["reference_id"], None
        events.append(ItineraryEvent(kind, activity_index, start, minutes, item.get("mode"), route_id))
    return WorkflowState(request, 1, stages={
        "transport": StageResult("transport", "completed", 1, TransportDecision(*tickets)),
        "stay": StageResult("stay", "completed", 1, StayDecision(plan["selected_stay"]["reference_id"],
                                                               plan["selected_stay"]["rooms"])),
        "activities": StageResult("activities", "completed", 1, ActivitiesDecision(tuple(activity_choices))),
        "itinerary": StageResult("itinerary", "completed", 1, ItineraryDecision(tuple(events))),
    })


def transcript(state):
    result = [Reply(text="done")]
    for stage in ("transport", "stay", "activities", "itinerary"):
        result.append(Reply(text="done"))
        result.append(response(jsonable(state.decision(stage))))
    return result


@unittest.skipUnless(helsinki_available(), "Helsinki timezone data required")
class PlanCompilerTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config(ROOT / "configs/helsinki.ollama.toml")
        cls.dataset, cls.request = load_pilot_case(cls.config, "helsinki_smoke_01")
        cls.directory = cls.enterClassContext(scratch())
        cls.store_path = cls.directory / "fixture.sqlite"
        service, evidence = cls.routing(cls.store_path)
        registry = ToolRegistry(cls.dataset.catalogs, cls.request, Runtime("fixture"),
                                routing=service, route_evidence=evidence)
        a_routes = [registry.execute("get_route", args) for args in city_requests("helsinki_a")]
        cls.control = control_plan("helsinki_a", cls.dataset, a_routes)
        cls.control["scenario_id"] = cls.request.id
        for item, meal in zip((i for i in cls.control["items"] if i["type"] == "meal"), ("snack", "breakfast"), strict=True):
            item["meal_type"] = meal
        cls.known_routes = [evidence.resolve(r["route_id"]) for r in a_routes]

    @classmethod
    def routing(cls, path, client=None):
        pinned = cls.dataset.manifest["routing"]
        graph = RoutingDataset(pinned["valhalla_version"], pinned["osm_sha256"], pinned["gtfs_sha256"],
                               frozenset(date(2026, 12, day) for day in range(10, 24)),
                               {"hsl_31M2": 1, "hsl_31M1": 1, "hsl_1019": 4})
        store = RouteStore(path)
        service = RoutingService(cls.dataset.locations, graph, store, client=client or RecordedClient(),
                                 tileset_last_modified=pinned["tileset_last_modified"])
        return service, RouteEvidence(store, cls.dataset.locations, cls.dataset.manifest, cls.dataset.fares)

    def setUp(self):
        self.runtime = Runtime("compiler-test")
        self.registry = self.make_registry(self.runtime)
        self.state = state_from_control(self.request, self.control)

    def make_registry(self, runtime, *, catalogs=None, request=None, service=None, evidence=None):
        evidence = evidence or RouteEvidence(RouteStore(self.store_path, read_only=True), self.dataset.locations,
                                             self.dataset.manifest, self.dataset.fares)
        return ToolRegistry(catalogs or self.dataset.catalogs, request or self.request, runtime,
                            routing=service, route_evidence=evidence, snapshot_policy="helsinki_snapshot_v1")

    def bind(self, state=None, registry=None):
        state = state or self.state
        state.itinerary_binding = decision_binding(state, (registry or self.registry).catalogs)
        return state

    def edit_event(self, index, **changes):
        stage = self.state.stages["itinerary"]
        items = list(stage.decision.events)
        items[index] = replace(items[index], **changes)
        self.state.stages["itinerary"] = replace(stage, decision=ItineraryDecision(tuple(items)))

    def test_control_equivalence_six_walks_and_exact_cost(self):
        compiler = PlanCompiler(self.registry)
        result = compiler.compile(self.bind(), 1)
        self.assertEqual([], result.issues)
        self.assertEqual(result.candidate_id, compiler.compile(self.state, 1).candidate_id)
        strict = validate_trip(self.dataset.catalogs, self.request, result.plan, route_evidence=self.registry.route_evidence).to_dict()
        snapshot = assess_snapshot(self.dataset.catalogs, self.request, result.plan, strict)
        self.assertEqual(("incomplete", [], "passed", 39360),
                         (strict["overall_status"], strict["violations"], snapshot["status"], snapshot["experimental_total_minor"]))
        self.assertIsNone(strict["cost"]["total_minor"])
        self.assertEqual([r.route_id for r in self.known_routes], result.route_ids)
        for actual, expected in zip(result.payload["items"], self.control["items"], strict=True):
            for field in ("type", "day", "reference_id", "quantity", "meal_type", "mode", "origin_id", "destination_id"):
                self.assertEqual(expected.get(field), actual.get(field), field)
            self.assertEqual(datetime.fromisoformat(expected["start_at"]), datetime.fromisoformat(actual["start_at"]))
            self.assertAlmostEqual(datetime.fromisoformat(expected["end_at"]).timestamp(),
                                   datetime.fromisoformat(actual["end_at"]).timestamp(), delta=0.000002)

    def test_preflight_invalid_ids_dates_capacity_and_binding(self):
        tests = [
            ("transport", None, "missing_decision"),
            ("transport", TransportDecision("absent", self.state.decision("transport").return_id), "unknown_id"),
            ("transport", TransportDecision(self.control["selected_stay"]["reference_id"],
                                            self.state.decision("transport").return_id), "wrong_catalog"),
            ("transport", TransportDecision(self.state.decision("transport").return_id,
                                            self.state.decision("transport").outbound_id), "transport_direction"),
            ("stay", replace(self.state.decision("stay"), rooms=2), "stay_rooms"),
        ]
        for stage, decision, code in tests:
            with self.subTest(code=code):
                state = deepcopy(self.state)
                state.stages[stage] = replace(state.stages[stage], decision=decision)
                result = PlanCompiler(self.registry).compile(self.bind(state), 1)
                self.assertIn(code, {i.code for i in result.issues})
        state = self.bind()
        choice = state.stages["activities"]
        state.stages["activities"] = replace(choice, version=2,
                                              decision=ActivitiesDecision(tuple(reversed(choice.decision.activities))))
        self.assertEqual("stale_itinerary_binding", PlanCompiler(self.registry).compile(state, 1).issues[0].code)
        state.request_version = 2
        self.assertEqual("stale_request", PlanCompiler(self.registry).compile(state, 1).issues[0].code)

    def test_route_errors_time_and_unavailable_service(self):
        first = self.state.decision("itinerary").events[1]
        for ref, expected in (("route_" + "0" * 64, "unknown_route"),
                              (self.known_routes[1].route_id, "route_endpoints"),
                              (None, "route_service_unavailable")):
            with self.subTest(ref=ref):
                self.edit_event(1, route_id=ref)
                result = PlanCompiler(self.registry).compile(self.bind(), 1)
                self.assertEqual(expected, result.issues[0].code)
                self.assertIsNone(result.plan)
        self.edit_event(1, route_id=first.route_id, start_at=first.start_at.replace(minute=1))
        self.assertEqual("route_request_mismatch", PlanCompiler(self.registry).compile(self.bind(), 1).issues[0].code)
        self.edit_event(1, route_id=first.route_id, start_at=first.start_at)
        self.edit_event(2, start_at=first.start_at.replace(minute=5))
        problem = PlanCompiler(self.registry).compile(self.bind(), 1).issues[0]
        self.assertEqual(("transfer_overlap", 1), (problem.code, problem.event_index))
        self.assertEqual(first.route_id, problem.route["route_id"])

    def test_constraints_preserved_by_compiler_and_validator(self):
        for index, duration, code in ((7, 300, "night_rest_missing"), (14, 5, "departure_buffer")):
            with self.subTest(code=code):
                original = self.state.stages["itinerary"]
                self.edit_event(index, duration_minutes=duration)
                self.assertIn(code, {i.code for i in PlanCompiler(self.registry).compile(self.bind(), 1).issues})
                self.state.stages["itinerary"] = original
        for status, code in (("unknown", "opening_hours_unknown"), ("closed", "activity_closed")):
            with self.subTest(code=code):
                choice = self.state.decision("activities").activities[0]
                catalogs = dict(self.dataset.catalogs)
                food = catalogs["food"]
                catalogs["food"] = replace(food, items=[
                    replace(item, opening_hours=[replace(h, status=status, intervals=[]) for h in item.opening_hours])
                    if item.id == choice.offer_id else item for item in food.items
                ])
                registry = self.make_registry(self.runtime, catalogs=catalogs)
                self.assertIn(code, {i.code for i in PlanCompiler(registry).compile(self.bind(registry=registry), 1).issues})
        stays = self.dataset.catalogs["stays"]
        catalogs = {**self.dataset.catalogs, "stays": replace(stays, items=[
            replace(i, room_capacity_adults=1) if i.id == self.state.decision("stay").offer_id else i for i in stays.items])}
        low_capacity = self.make_registry(self.runtime, catalogs=catalogs)
        self.assertIn("stay_capacity", {i.code for i in PlanCompiler(low_capacity).compile(self.bind(registry=low_capacity), 1).issues})

        for request, code in (
            (replace(self.request, budget_kopecks=39359), "SNAPSHOT_BUDGET_EXCEEDED"),
            (replace(self.request, constraints=replace(self.request.constraints, max_walking_minutes_per_day=1)), "WALKING_LIMIT"),
        ):
            with self.subTest(code=code):
                state = replace(self.state, request=request)
                registry = self.make_registry(self.runtime, request=request)
                result = PlanCompiler(registry).compile(self.bind(state, registry), 1)
                self.assertIsNotNone(result.plan, result.issues)
                strict = validate_trip(registry.catalogs, request, result.plan, route_evidence=registry.route_evidence).to_dict()
                snapshot = assess_snapshot(registry.catalogs, request, result.plan, strict)
                self.assertEqual("failed", snapshot["status"])
                self.assertIn(code, {i["code"] for i in snapshot["violations"]})

    def test_full_replay_seals_and_independently_rechecks(self):
        # No explicit route IDs in this replay. The actual captured Valhalla responses exercise the HTTP meter.
        for index, event in enumerate(self.state.decision("itinerary").events):
            if event.kind == "transfer":
                self.edit_event(index, route_id=None)
        client = ScriptedClient(transcript(self.state))
        path = self.directory / "full-run"

        def open_recorded(dataset, manifest, store_path, **kwargs):
            return self.routing(store_path)

        with patch("src.helsinki_runs.open_routing", side_effect=open_recorded):
            saved = persist_helsinki_run(path, self.config, "workflow", self.request.id, client, PROFILE)
        self.assertEqual("snapshot_feasible", saved["status"])
        self.assertEqual([], saved["plans"])
        self.assertEqual(1, len(saved["snapshot_plans"]))
        self.assertEqual((6, 18), (saved["resources"]["compiler_route_requests"], saved["resources"]["valhalla_http_attempts"]))
        self.assertEqual(0, saved["resources"]["tools"])
        self.assertEqual(9, len(client.requests))
        self.assertTrue(verify_run(path))
        self.assertEqual(read_json(path / "evaluation.json"), replay_helsinki_run(path, self.config, PROFILE))
        journal = [json.loads(line) for line in (path / "events.jsonl").read_text(encoding="utf-8").splitlines()]
        materialized = next(x for x in journal if x["kind"] == "candidate_materialized")
        checked = next(x for x in journal if x["kind"] == "candidate_validation")
        self.assertLess(materialized["seq"], checked["seq"])
        self.assertEqual(materialized["plan"], saved["snapshot_plans"][0])
        self.assertEqual(39360, checked["snapshot_feasibility"]["experimental_total_minor"])

    def test_local_repair_after_actual_transfer_duration(self):
        self.edit_event(1, route_id=None)
        original = self.state.decision("itinerary").events[2]
        self.edit_event(2, start_at=original.start_at.replace(minute=5))
        events = jsonable(self.state.decision("itinerary"))["events"]
        amended = {**events[2], "start_at": original.start_at.isoformat()}
        repair = Reply(text=json.dumps({"edits": {"fix_0": events[1], "fix_1": amended},
                                        "reconfirm_activity_indices": "unchanged"}))
        service, evidence = self.routing(self.directory / "repair.sqlite")
        for route in self.known_routes[1:]:
            evidence.store.save(route)
        registry = self.make_registry(self.runtime, service=service, evidence=evidence)
        client = ScriptedClient([*transcript(self.state), repair])
        result, details, _, _ = run_one("workflow", self.request, registry.catalogs, client, self.runtime, PROFILE,
                                        routing=service, route_evidence=evidence, workflow_contract="typed_decisions",
                                        snapshot_policy="helsinki_snapshot_v1")
        self.assertEqual("snapshot_feasible", result.status, result.unresolved)
        self.assertEqual(2, details["versions"][0]["workflow_state"]["stages"]["itinerary"]["version"])
        self.assertEqual(1, result.resources["compiler_route_reuses"])
        self.assertEqual(3, result.resources["valhalla_http_attempts"])
        self.assertTrue(any(event["kind"] == "candidate_compilation" and event["issues"][0]["code"] == "transfer_overlap"
                            for event in self.runtime.events if event.get("issues")))

    def test_442_and_two_malformed_repairs(self):
        self.edit_event(1, route_id=None)
        recorded = RecordedClient()
        failure = next(value for value in recorded.records.values() if value["body"].get("error_code") == 442)
        first = self.known_routes[0]
        payload = {"locations": [first.origin_coordinates.to_valhalla(), first.destination_coordinates.to_valhalla()],
                   "costing": first.requested_mode, "units": "kilometers",
                   "date_time": {"type": 1, "value": first.departure_at.strftime("%Y-%m-%dT%H:%M")}}
        recorded.records[key("route", payload)] = failure
        service, evidence = self.routing(self.directory / "442.sqlite", recorded)
        registry = self.make_registry(self.runtime, service=service, evidence=evidence)
        client = ScriptedClient([Reply(text="not JSON"), Reply(text="{}")])
        _, status, plans, reason, _ = complete_candidate(client, registry, self.state)
        self.assertEqual(("insufficient_data", [], "Candidate stopped: repair_limit"), (status, plans, reason))
        self.assertEqual(2, len(client.requests))
        problem = next(event["issues"][0] for event in self.runtime.events if event["kind"] == "candidate_compilation")
        self.assertEqual(("route_not_found", 442), (problem["code"], problem["route"]["error_code"]))
        self.assertFalse(any(event["kind"] == "candidate_materialized" for event in self.runtime.events))

    def test_resource_stop_keeps_failed_materialization_and_report(self):
        request = replace(self.request, budget_kopecks=39359)
        state = replace(self.state, request=request)
        runtime = Runtime("compiler-resource", self.directory / "budget-events.jsonl", Limits(llm_attempts=0))
        registry = self.make_registry(runtime, request=request)
        _, status, plans, _, _ = complete_candidate(ScriptedClient([]), registry, state)
        self.assertEqual(("budget_exhausted", []), (status, plans))
        events = [json.loads(line) for line in runtime.path.read_text(encoding="utf-8").splitlines()]
        self.assertTrue(any(event["kind"] == "candidate_materialized" for event in events))
        check = next(event for event in events if event["kind"] == "candidate_validation")
        self.assertEqual("failed", check["snapshot_feasibility"]["status"])
        self.assertEqual("resource_limit", events[-1]["reason"])

    def test_changed_activity_requires_new_route_request_and_unknown_hsl_blocks(self):
        # Synthetic route variants isolate accounting and cache identity from network availability.
        service, evidence = self.routing(self.directory / "changed.sqlite")
        for route in self.known_routes:
            evidence.store.save(route)
        templates = {route.departure_at: route for route in self.known_routes}
        requests = []

        def fixture_route(req):
            requests.append(req)
            template = templates[req.departure_at]
            origin = evidence.locations.resolve(req.origin_id).coordinates
            dest = evidence.locations.resolve(req.destination_id).coordinates
            return evidence.store.save(replace(template, origin_id=req.origin_id, destination_id=req.destination_id,
                                               origin_coordinates=origin, destination_coordinates=dest,
                                               requested_mode=req.mode,
                                               actual_mode=ActualMode.MULTIMODAL if req.mode == RoutingMode.MULTIMODAL
                                               else ActualMode.PEDESTRIAN,
                                               status=RouteStatus.OK,
                                               route_id=route_identity(req, origin, dest, template.provenance,
                                                                       "Helsinki", self.request.timezone)))

        registry = self.make_registry(self.runtime, service=service, evidence=evidence)
        compiler = PlanCompiler(registry)
        self.assertIsNotNone(compiler.compile(self.bind(registry=registry), 1).plan)
        stage = self.state.stages["activities"]
        selected = list(stage.decision.activities)
        selected[1] = replace(selected[1], offer_id="hel_place_002")
        self.state.stages["activities"] = replace(stage, version=2, decision=ActivitiesDecision(tuple(selected)))
        self.edit_event(3, route_id=None, mode="public_transport")
        self.edit_event(5, route_id=None)
        with patch.object(service, "get_route", side_effect=fixture_route):
            result = compiler.compile(self.bind(registry=registry), 2)
        self.assertIsNotNone(result.plan, result.issues)
        self.assertEqual(2, len(requests))
        self.assertEqual(("hel_place_002", "hel_place_002"), (requests[0].destination_id, requests[1].origin_id))
        self.assertNotEqual(self.known_routes[1].route_id, result.route_ids[1])
        strict = validate_trip(registry.catalogs, self.request, result.plan, route_evidence=evidence).to_dict()
        snapshot = assess_snapshot(registry.catalogs, self.request, result.plan, strict)
        self.assertIn("SNAPSHOT_CITY_PRICE_UNKNOWN", {i["code"] for i in snapshot["blockers"]})
        self.assertIsNone(snapshot["experimental_total_minor"])

    def test_activity_repair_reconfirms_indices_and_recomputes_two_edges(self):
        places = self.dataset.catalogs["places"]
        old = self.state.decision("activities").activities[1]
        catalogs = {**self.dataset.catalogs, "places": replace(places, items=[
            replace(item, opening_hours=[replace(h, status="closed", intervals=[]) for h in item.opening_hours])
            if item.id == old.offer_id else item for item in places.items
        ])}
        service, evidence = self.routing(self.directory / "activity-repair.sqlite")
        for route in self.known_routes:
            evidence.store.save(route)
        registry = self.make_registry(self.runtime, catalogs=catalogs, service=service, evidence=evidence)
        events = jsonable(self.state.decision("itinerary"))["events"]
        choice = {**jsonable(old), "offer_id": "hel_place_002"}
        requests = []

        def replies():
            fields = json.loads(client.requests[-1]["messages"][1]["content"])["repair_fields"]
            values = {}
            for name, (stage, _, index) in fields.items():
                values[name] = choice if stage == "activities" else {
                    **events[index], "route_id": None} if index in (3, 5) else events[index]
            yield Reply(text=json.dumps({"edits": values, "reconfirm_activity_indices": "confirmed"}))

        def fixture_route(req):
            requests.append(req)
            template = next(r for r in self.known_routes if r.departure_at == req.departure_at)
            origin = evidence.locations.resolve(req.origin_id).coordinates
            dest = evidence.locations.resolve(req.destination_id).coordinates
            return evidence.store.save(replace(template, origin_id=req.origin_id, destination_id=req.destination_id,
                                               origin_coordinates=origin, destination_coordinates=dest,
                                               route_id=route_identity(req, origin, dest, template.provenance,
                                                                       "Helsinki", self.request.timezone)))

        client = ScriptedClient(replies())
        with patch.object(service, "get_route", side_effect=fixture_route):
            state, status, plans, reason, issues = complete_candidate(client, registry, self.state)
        self.assertEqual("completed", status, (reason, issues))
        self.assertEqual(2, state.stages["activities"].version)
        self.assertEqual(("hel_place_002", "hel_place_002"), (requests[0].destination_id, requests[1].origin_id))
        self.assertEqual(2, len(requests))
        self.assertEqual("hel_place_002", plans[0]["items"][4]["reference_id"])

