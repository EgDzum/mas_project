"""Use the second real run's evidence offline. Future choices and test HTTP are explicit doubles."""

import base64
import hashlib
import json
import unittest
from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime, timedelta
from unittest.mock import patch

from src.architectures.candidate_workflow import _repair_targets, complete_candidate
from src.architectures.decision_checks import DecisionChecks
from src.architectures.decisions import StageResult, WorkflowState
from src.architectures.plan_compiler import PlanCompiler, decision_binding
from src.architectures.typed_workflow import _run_stage
from src.contracts import digest, jsonable, read_json
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case
from src.llm import Reply, ScriptedClient, validate_strict_schema
from src.routing import RoutingDataset
from src.routing.evidence import RouteEvidence
from src.routing.exceptions import RouteNotFound
from src.routing.service import RoutingService, route_identity
from src.routing.store import RouteStore, _decode
from src.runtime import Limits, Runtime
from src.tools import ToolRegistry
from tests.helsinki_smoke import RecordedClient, key
from tests.routing_support import FIXTURES, ROOT, scratch
from tests.test_routing import helsinki_available
from tests.test_workflow_decisions import response, tool


FIXTURE = FIXTURES / "task12_compiler.json"


def task(request):
    return json.loads(next(m["content"] for m in request["messages"] if m["role"] == "user"))


@unittest.skipUnless(helsinki_available(), "Helsinki timezone data required")
class Task13WorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = read_json(FIXTURE)
        config = load_config(ROOT / "configs/helsinki.openrouter.toml")
        cls.dataset, cls.request = load_pilot_case(config, cls.fixture["scenario_id"])
        if cls.fixture["snapshot_hash"] != digest(cls.dataset.catalogs):
            raise AssertionError("Fixture is bound to the second run's snapshot")

    def setUp(self):
        self.path = self.enterContext(scratch())
        self.store = RouteStore(self.path / "routes.sqlite")
        self.routes = []
        for saved in self.fixture["routes"].values():
            payload = json.dumps(saved["record"], ensure_ascii=False, sort_keys=True, allow_nan=False)
            self.assertEqual(saved["checksum"], hashlib.sha256(payload.encode("utf-8")).hexdigest())
            self.routes.append(self.store.save(_decode(payload)))
        self.evidence = RouteEvidence(self.store, self.dataset.locations, self.dataset.manifest, self.dataset.fares)
        self.runtime = Runtime("task13-replay", self.path / "events.jsonl")
        self.http = RecordedClient()
        # Pin the recorded request to the same graph as the stored responses.
        pinned = self.dataset.manifest["routing"]
        graph = RoutingDataset(pinned["valhalla_version"], pinned["osm_sha256"], pinned["gtfs_sha256"],
                               frozenset(date(2026, 12, day) for day in range(10, 24)), {})
        self.service = RoutingService(self.dataset.locations, graph, self.store, client=self.http,
                                      tileset_last_modified=pinned["tileset_last_modified"])
        self.registry = ToolRegistry(self.dataset.catalogs, self.request, self.runtime, routing=self.service,
                                     route_evidence=self.evidence, snapshot_policy="helsinki_snapshot_v1",
                                     workflow_contract="typed_decisions")
        self.state = WorkflowState(self.request, 1)
        self.checks = DecisionChecks(self.state, self.registry)
        for stage in ("transport", "stay", "activities", "itinerary"):
            record = self.fixture["stages"][stage]
            decision, issues = self.checks.validate(stage, record["decision"])
            self.assertFalse(issues)
            self.state.stages[stage] = StageResult(stage, "completed", record["version"], decision)
        self.state.itinerary_binding = decision_binding(self.state, self.dataset.catalogs)
        self.original = self.state.decision("itinerary")

    def events(self, kind):
        return [event for event in self.runtime.events if event["kind"] == kind]

    def test_a_to_e_route_discovery_preserves_llm_choices_and_evidence_types(self):
        terminal = "station_helsinki_central"
        locations = ["hel_stay_loc_001", "hel_stay_loc_003"]
        matrix = {"origin_ids": [terminal], "destination_ids": locations, "mode": "walk"}
        matrix_payload = {"sources": [self.dataset.locations.resolve(terminal).coordinates.to_valhalla()],
                          "targets": [self.dataset.locations.resolve(id_).coordinates.to_valhalla() for id_ in locations],
                          "costing": "pedestrian", "units": "kilometers", "verbose": True}
        matrix_response = {"units": "kilometers", "sources_to_targets": [[
            {"from_index": 0, "to_index": 0, "distance": 10.1, "time": 7200},
            {"from_index": 0, "to_index": 1, "distance": None, "time": None},
        ]]}
        self.http.records[key("sources_to_targets", matrix_payload)] = {"status": 200, "body": matrix_response}
        old = self.routes[-1]
        timed = {"origin_id": old.origin_id, "destination_id": old.destination_id, "mode": "walk",
                 "departure_datetime": old.departure_at.isoformat(), "options": None}
        stay_choice = self.fixture["stages"]["stay"]["decision"]
        itinerary = self.fixture["stages"]["itinerary"]["decision"]
        client = ScriptedClient([
            Reply(output=[tool("get_route_matrix", matrix)]), Reply(text="done"), response(stay_choice),
            Reply(output=[tool("get_route", timed)]), Reply(text="done"), response(itinerary),
        ])
        for stage in ("stay", "itinerary"):
            stage_result, _ = _run_stage(client, self.registry, self.state, self.checks, stage)
            self.assertEqual("completed", stage_result.status)
            self.assertEqual(self.state.decision(stage), stage_result.decision)
        stay_context = task(client.requests[2])
        self.assertIn("upper bound", stay_context["stay_rules"])
        preselection, = stay_context["evidence"]
        self.assertTrue(preselection["preselection_only"])
        self.assertEqual(7200, preselection["cells"][0][0]["duration_seconds"])
        self.assertIsNone(preselection["cells"][0][1]["duration_seconds"])
        self.assertNotIn("route_id", preselection)
        self.assertIn("not zero duration", stay_context["routing_guidance"])
        itinerary_context = task(client.requests[5])
        self.assertEqual(old.route_id, itinerary_context["evidence"][0]["route_id"])
        self.assertNotIn("preselection_only", itinerary_context["evidence"][0])
        self.assertEqual("hel_food_003", itinerary_context["resolved_facts"]["activities"][2]["location_id"])
        self.assertIn("do not assume a five-minute walk", itinerary_context["draft_rules"])
        self.assertEqual([], client.requests[2]["tools"])
        self.assertEqual([], client.requests[5]["tools"])
        self.assertIsNone(client.requests[0]["schema"])
        self.assertIsNone(client.requests[3]["schema"])
        self.assertEqual(1, self.runtime.counts["routing_get_route_matrix_calls"])
        self.assertEqual(1, self.runtime.counts["routing_get_route_calls"])
        self.assertEqual(1, self.runtime.counts["route_cache_hits"])
        raw, = self.events("valhalla_http_response")
        body = base64.b64decode(raw["response_b64"])
        self.assertEqual(matrix_response, json.loads(body))
        self.assertEqual(hashlib.sha256(body).hexdigest(), raw["response_sha256"])

    def test_f_g_compile_reports_actual_conflict_and_preceding_boundary(self):
        compiled = PlanCompiler(self.registry).compile(self.state, 1)
        self.assertIsNone(compiled.plan)
        issue, = compiled.issues
        original = self.fixture["compilation_issue"]
        self.assertEqual(original, {key: jsonable(issue)[key] for key in original})
        details = jsonable(issue.details)
        self.assertEqual("2026-12-20T10:10:00+02:00", details["departure_at"])
        self.assertEqual("2026-12-20T11:00:00+02:00", details["following_boundary"]["start_at"])
        self.assertEqual(45, details["next_event"]["scheduled_minutes"])
        self.assertEqual("2026-12-20T10:00:00+02:00", details["next_event"]["opening_hours"][0][0])
        self.assertEqual(6832.814, details["fixed_window_deficit_seconds"])
        self.assertEqual(20, details["required_departure_buffer_minutes"])
        self.assertEqual(("hel_stay_loc_001", "hel_food_003"), (details["origin_id"], details["destination_id"]))
        from src.architectures.typed_workflow import _patch_targets
        targets = {path for _, path, _ in _repair_targets(self.state, [issue], _patch_targets).values()}
        self.assertEqual({("events", 8, "start_at"), ("events", 9), ("events", 10)}, targets)

    def test_h_to_j_old_attempts_still_rejected_and_fresh_feedback_is_sent(self):
        def historical_scope(state, issues, patch_targets, feedback=None):
            return _repair_targets(state, [replace(issue, details=None) for issue in issues], patch_targets)

        client = ScriptedClient([Reply(text=repair["answer"]) for repair in self.fixture["repairs"]])
        with patch("src.architectures.candidate_workflow._repair_targets", side_effect=historical_scope):
            returned, status, plans, _, _ = complete_candidate(client, self.registry, self.state)
        self.assertEqual(("insufficient_data", []), (status, plans))
        self.assertEqual(self.original, returned.decision("itinerary"))
        self.assertEqual(1, self.runtime.counts["compiler_attempts"])
        rejections = self.events("candidate_repair")
        for logged, original in zip(rejections, self.fixture["repairs"], strict=True):
            self.assertEqual(("invalid_repair", original["diagnostics"], original["answer"]),
                             (logged["status"], logged["diagnostics"], logged["answer"]))
            self.assertEqual(self.state.itinerary_binding, logged["accepted_state_binding"])
        self.assertEqual(self.fixture["repairs"][0]["diagnostics"],
                         task(client.requests[1])["previous_rejection"]["diagnostics"])

    def test_k_to_m_scripted_correction_recompiles_and_requires_new_exact_route(self):
        requests = []
        events = self.fixture["stages"]["itinerary"]["decision"]["events"]
        baseline = self.routes[-1]

        def scripted():
            fields = task(client.requests[-1])["repair_fields"]
            rejected = json.loads(self.fixture["repairs"][0]["answer"])
            rejected["edits"]["fix_2"] = None
            self.assertEqual(["itinerary", "events", 8, "start_at"], fields["fix_2"])
            yield Reply(text=json.dumps(rejected))
            second = task(client.requests[-1])
            self.assertEqual("event_order", second["previous_rejection"]["diagnostics"][0]["code"])
            self.assertIn(["itinerary", "events", 11, "start_at"], second["repair_fields"].values())
            replacements = {key_: None for key_ in second["repair_fields"]}
            for key_, (_, _, index, *path) in second["repair_fields"].items():
                if index == 8:
                    replacements[key_] = "2026-12-20T08:04:00+02:00"
                elif index == 9:
                    replacements[key_] = {**events[9], "start_at": "2026-12-20T08:14:00+02:00"}
                elif path and path[0] == "start_at":
                    replacements[key_] = events[index]["start_at"]
            yield Reply(text=json.dumps({"edits": replacements, "reconfirm_activity_indices": "unchanged"}))

        def routing(request):
            requests.append(request)
            for saved in self.routes:
                if (saved.departure_at, saved.origin_id, saved.destination_id) == (
                    request.departure_at, request.origin_id, request.destination_id
                ):
                    return saved
            if request.origin_id != baseline.origin_id or request.destination_id != baseline.destination_id:
                raise RouteNotFound("No saved response for this test-only edge", http_status=400, error_code=442)
            # Test double only: no route at the revised time was recorded by the real run.
            identity = route_identity(request, baseline.origin_coordinates, baseline.destination_coordinates,
                                      baseline.provenance, "Helsinki", self.request.timezone)
            return self.store.save(replace(baseline, route_id=identity, departure_at=request.departure_at,
                                           arrival_at=request.departure_at + timedelta(seconds=baseline.duration_seconds)))

        client = ScriptedClient(scripted())
        with patch.object(self.service, "get_route", side_effect=routing):
            state, status, plans, _, _ = complete_candidate(client, self.registry, self.state)
        for request in client.requests:
            validate_strict_schema(request["schema"])
        self.assertEqual(("insufficient_data", []), (status, plans))
        self.assertEqual(2, self.runtime.counts["compiler_attempts"])
        self.assertEqual(3, self.runtime.counts["compiler_route_reuses"])
        first, second = self.events("candidate_compilation")
        self.assertEqual("route_not_found", second["issues"][0]["code"])
        self.assertEqual(first["route_ids"][:3], second["route_ids"][:3])
        self.assertNotEqual(first["route_ids"][3], second["route_ids"][3])
        changed = state.decision("itinerary").events[9]
        self.assertEqual(datetime.fromisoformat("2026-12-20T08:14:00+02:00"), requests[4].departure_at)
        self.assertEqual("route_request_mismatch", PlanCompiler(self.registry)._route(
            replace(changed, route_id=baseline.route_id), 9, baseline.origin_id, baseline.destination_id)[1].code)

    def test_o_required_buffer_and_p_resource_failure_stay_visible(self):
        raw = deepcopy(self.fixture["stages"]["itinerary"]["decision"])
        raw["events"][-2]["duration_minutes"] = 19
        self.assertIn("departure_buffer", {issue.code for issue in self.checks.validate("itinerary", raw)[1]})
        self.runtime.limits = Limits(llm_attempts=0)
        state, status, plans, _, _ = complete_candidate(ScriptedClient([]), self.registry, self.state)
        self.assertEqual(("budget_exhausted", []), (status, plans))
        self.assertEqual(self.original, state.decision("itinerary"))
        self.assertEqual(1, len(self.events("candidate_draft")))
        self.assertEqual("resource_limit", self.events("candidate_repair")[0]["status"])
        self.assertEqual("transfer_overlap", self.events("candidate_compilation")[0]["issues"][0]["code"])
