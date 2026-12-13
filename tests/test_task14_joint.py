"""Joint engineering witness. Choices are test data; all six route legs are real recordings."""

import base64
import hashlib
import json
import unittest
from copy import deepcopy
from datetime import date
from unittest.mock import patch

from src.architectures.decisions import joint_submission_schema, schema_issues
from src.checks import validate_trip
from src.batch import verify_run
from src.contracts import digest, read_json
from src.experiments import load_config, run_one
from src.helsinki_runs import load_pilot_case, persist_helsinki_run, replay_helsinki_run
from src.llm import Reply, ScriptedClient, validate_strict_schema
from src.routing import RoutingDataset, RoutingService
from src.routing.evidence import RouteEvidence
from src.routing.locations import LocationCatalog
from src.routing.store import RouteStore, _decode
from src.runtime import Limits, Runtime
from tests.helsinki_smoke import RecordedClient, key
from tests.routing_support import FIXTURES, ROOT, scratch
from tests.test_routing import helsinki_available
from tests.test_workflow_decisions import response, tool


PROFILE = {"weights": {"culture": 1.0}, "answers": {"pace": "PRIVATE_TASK14_PREF"}}
CONFIG = ROOT / "configs/helsinki.openrouter-joint.toml"
DONE = Reply(text="done")


def json_bytes(value):
    return len(json.dumps(value, ensure_ascii=False, separators=(",", ":")).encode())


def search(name, index, **filters):
    return tool(name, {"filters_json": json.dumps(filters), "offset": 0, "limit": 3}, index)


def compact_events(events):
    return [{key: value for key, value in row.items() if value is not None
             or row["kind"] == "transfer" and key == "route_id"} for row in events]


def matrix(row, index, origins, destinations):
    request = row["request"]
    assert len(request["sources"]) == len(origins) and len(request["targets"]) == len(destinations)
    return tool("get_route_matrix", {"origin_ids": origins, "destination_ids": destinations, "mode": "walk"}, index)


@unittest.skipUnless(helsinki_available(), "Helsinki timezone data required")
class JointWorkflowTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.config = load_config(CONFIG)
        cls.dataset, cls.request = load_pilot_case(cls.config, "helsinki_smoke_01")
        cls.choices = read_json(FIXTURES / "task14_witness_decisions.json")
        cls.routing_fixture = read_json(FIXTURES / "task14_routes.json")
        if digest(cls.dataset.catalogs) != cls.choices["snapshot_hash"]:
            raise AssertionError("Witness snapshot differs from the original run")

    def setUp(self):
        self.path = self.enterContext(scratch())
        self.routes = [entry["route"]["route_id"] for entry in self.routing_fixture["routes"]]

    def open_routing(self, path, *, omit=None):
        http = RecordedClient()
        http.records = {k: v for k, v in http.records.items() if k.startswith("status:")}
        rows = [*self.routing_fixture["responses"], *self.choices["matrix_responses"]]
        for row in rows:
            raw = base64.b64decode(row["response_b64"])
            self.assertEqual(row["response_sha256"], hashlib.sha256(raw).hexdigest())
            body = json.loads(raw)
            if row["request"].get("date_time", {}).get("value") == omit and omit is not None:
                body = {"error_code": 442, "error": "Test-only missing route"}
            http.records[key(row["action"], row["request"])] = {"status": 400 if "error" in body else 200, "body": body}
        store = RouteStore(path)
        for entry in self.routing_fixture["routes"]:
            if entry["origin"] == "real_run_2":
                store.save(_decode(json.dumps(entry["route"], ensure_ascii=False)))
        locations = self.dataset.locations.with_additional(LocationCatalog.load(ROOT / self.config["routing_access"]))
        pinned = self.dataset.manifest["routing"]
        graph = RoutingDataset(pinned["valhalla_version"], pinned["osm_sha256"], pinned["gtfs_sha256"],
                               frozenset(date(2026, 12, day) for day in range(10, 24)), {})
        return (RoutingService(locations, graph, store, client=http, tileset_last_modified=pinned["tileset_last_modified"]),
                RouteEvidence(store, locations, self.dataset.manifest, self.dataset.fares))

    def decisions(self, label="witness"):
        return deepcopy(self.choices[label])

    def scripts(self, *, contract="joint_decision", decisions=None, repair=None, show_route=False):
        d = decisions or self.decisions()
        rows = self.choices["matrix_responses"]
        terminal = "station_helsinki_central"
        points = [terminal, "hel_stay_loc_003", "hel_food_002", "hel_food_003", "hel_place_001"]
        calls = [
            [Reply(output=[
                search("search_transport", 1, direction="outbound", service_date="2026-12-19"),
                search("search_transport", 2, direction="return", service_date="2026-12-20"),
                search("search_transport", 3, direction="return", service_date="2026-12-20", departure_time_from="12:00"),
            ])],
            [Reply(output=[search("search_stays", 1, city="Helsinki", min_capacity=2)]),
             Reply(output=[matrix(rows[0], 2, [terminal], ["hel_stay_loc_001", "hel_stay_loc_002", "hel_stay_loc_003"])])],
            [Reply(output=[search("search_places", 1, city="Helsinki"), search("search_food", 2, city="Helsinki")])],
            [Reply(output=[matrix(rows[1], 1, points, points)])],
        ]
        if show_route:
            calls[-1][0].output.append(tool("get_route", {"origin_id": terminal, "destination_id": "hel_food_002",
                "mode": "walk", "departure_datetime": "2026-12-19T06:09:00+02:00", "options": None}, 2))
        if contract == "typed_decisions":
            replies = [DONE, *(entry for stage, discovery in zip(d, calls, strict=True)
                              for entry in (*discovery, DONE, response(d[stage])))]
            if repair is not None:
                replies.extend([Reply(text="{}"), Reply(text="{}")])
            return replies
        replies = [entry for discovery in calls for entry in (*discovery, *([DONE] if len(discovery) == 1 else []))]
        for decision in (d,) if repair is None else (d, repair):
            wire = {**decision, "itinerary": {"events": compact_events(decision["itinerary"]["events"])}}
            replies.append(response(wire))
        return replies

    def run_case(self, name, *, decisions=None, repair=None, limits=None, omit=None, contract="joint_decision", show_route=False):
        runtime = Runtime(name, self.path / (name + ".jsonl"), limits)
        service, evidence = self.open_routing(self.path / (name + ".sqlite"), omit=omit)
        client = ScriptedClient(self.scripts(contract=contract, decisions=decisions, repair=repair, show_route=show_route))
        result, details, _, _ = run_one("workflow", self.request, self.dataset.catalogs, client, runtime, PROFILE,
                                       routing=service, route_evidence=evidence, alternative_limit=1,
                                       snapshot_policy=self.config["snapshot_feasibility_policy"], workflow_contract=contract)
        return result, details, runtime, client

    def test_a_and_c_schedule_conflict_uses_submitted_durations_without_estimated_routes(self):
        for returned, code in (("hel_transport_050", "activity_window_too_short"),
                               ("hel_transport_061", "joint_day_too_short")):
            with self.subTest(returned=returned):
                d = self.decisions("third_partial")
                d["transport"]["return_id"] = returned
                result, _, runtime, _ = self.run_case(returned, decisions=d, repair=d)
                self.assertEqual("invalid_decision", result.status)
                self.assertNotIn("compiler_attempts", result.resources)
                issues = next(e["diagnostics"] for e in runtime.events if e["kind"] == "joint_attempt")
                problem = next(issue for issue in issues if issue["code"] == code)
                if code == "joint_day_too_short":
                    self.assertEqual((155, 120), (problem["details"]["minimum_minutes"],
                                                  problem["details"]["minutes_until_return"]))

    def test_d_to_i_joint_repair_changes_ticket_and_stay_and_inserts_transfer(self):
        original = self.decisions("third_partial")
        original["stay"]["offer_id"] = "hel_stay_001"
        result, details, runtime, client = self.run_case("repair", decisions=original, repair=self.decisions())
        self.assertEqual("snapshot_feasible", result.status, result.unresolved)
        attempts = [e for e in runtime.events if e["kind"] == "joint_attempt"]
        self.assertEqual(["invalid_decision", "accepted"], [e["status"] for e in attempts])
        context = json.loads(client.requests[-1]["messages"][1]["content"])
        self.assertEqual(attempts[0]["diagnostics"], context["previous_attempt"]["diagnostics"])
        self.assertEqual(attempts[0]["answer"], context["previous_attempt"]["answer"])
        state = details["versions"][0]["workflow_state"]["stages"]
        self.assertEqual("hel_transport_063", state["transport"]["decision"]["return_id"])
        self.assertEqual("hel_stay_003", state["stay"]["decision"]["offer_id"])
        events = state["itinerary"]["decision"]["events"]
        self.assertEqual(original["itinerary"]["events"][:6], events[:6])
        self.assertEqual("transfer", events[9]["kind"])
        self.assertEqual(1, result.resources["compiler_attempts"])

    def test_j_k_and_l_route_key_buffer_and_missing_route(self):
        d = self.decisions()
        d["itinerary"]["events"][-2]["duration_minutes"] = 30
        result, _, runtime, _ = self.run_case("buffer", decisions=d, repair=d)
        self.assertEqual("invalid_decision", result.status)
        self.assertIn("departure_buffer", " ".join(result.unresolved))
        self.assertNotIn("compiler_attempts", result.resources)
        d = self.decisions()
        d["itinerary"]["events"][1].update(start_at="2026-12-19T06:10:00+02:00", route_id=self.routes[0])
        result, _, _, _ = self.run_case("stale", decisions=d, repair=d, show_route=True)
        self.assertEqual("invalid_decision", result.status)
        self.assertIn("route_mismatch", " ".join(result.unresolved))
        d = self.decisions()
        result, _, _, _ = self.run_case("missing", omit="2026-12-20T12:20", repair=d)
        self.assertEqual([], result.snapshot_plans)
        self.assertEqual(2, result.resources["compiler_attempts"])
        self.assertIn("route_not_found", " ".join(result.unresolved))

    def test_m_n_full_witness_and_network_free_independent_replay(self):
        def recorded(dataset, manifest, path, **kwargs):
            return self.open_routing(path)

        run = self.path / "joint-witness"
        with patch("src.helsinki_runs.open_routing", side_effect=recorded):
            saved = persist_helsinki_run(run, self.config, "workflow", self.request.id,
                                         ScriptedClient(self.scripts()), PROFILE)
        self.assertEqual(("snapshot_feasible", 1), (saved["status"], len(saved["snapshot_plans"])))
        self.assertTrue(verify_run(run))
        self.assertEqual(read_json(run / "evaluation.json"), replay_helsinki_run(run, self.config, PROFILE))
        self.assertEqual(sorted(self.routes), read_json(run / "route_index.json")["final_route_ids"])
        rows = [json.loads(line) for line in (run / "events.jsonl").read_text(encoding="utf-8").splitlines()]
        checked = next(e for e in rows if e["kind"] == "candidate_validation")
        self.assertEqual(("incomplete", [], "passed", 44900),
                         (checked["strict"]["overall_status"], checked["strict"]["violations"],
                          checked["snapshot_feasibility"]["status"], checked["snapshot_feasibility"]["experimental_total_minor"]))
        self.assertEqual(6, saved["resources"]["compiler_route_requests"])
        _, evidence = self.open_routing(self.path / "buffer-check.sqlite")
        # Reuse the already materialized route records for this independent negative check.
        sealed = RouteStore(run / "routes.sqlite", read_only=True)
        for route_id in self.routes:
            evidence.store.save(sealed.get(route_id))
        plan = deepcopy(saved["snapshot_plans"][0])
        plan["items"][-2]["end_at"] = "2026-12-20T12:55:00+02:00"
        strict = validate_trip(self.dataset.catalogs, self.request, plan, route_evidence=evidence).to_dict()
        self.assertIn("DEPARTURE_BUFFER", {issue["code"] for issue in strict["violations"]})

    def test_o_p_and_schema_resource_elision_and_no_hidden_preferences(self):
        result, _, runtime, client = self.run_case("limited", limits=Limits(llm_attempts=4))
        self.assertEqual("budget_exhausted", result.status)
        self.assertNotIn("PRIVATE_TASK14_PREF", json.dumps(client.requests))
        self.assertEqual(0, result.resources["questions"])
        evidence = next(e for e in runtime.events if e["kind"] == "joint_evidence")
        self.assertTrue(evidence["evidence"]["offers"]["transport"])
        schema = joint_submission_schema()
        validate_strict_schema(schema)
        raw = self.decisions()
        raw["itinerary"]["events"] = compact_events(raw["itinerary"]["events"])
        raw["itinerary"]["events"][0]["start_at"] = None
        self.assertIn("unexpected_fields", {issue.code for issue in schema_issues(
            "joint", {"status": "completed", "decision": raw, "unresolved": []}, schema)})

    def test_rejects_unshown_id_and_an_invalid_compiler_repair_keeps_state(self):
        d = self.decisions()
        d["transport"]["return_id"] = "hel_transport_069"
        result, _, _, _ = self.run_case("unshown", decisions=d, repair=d)
        self.assertEqual("invalid_decision", result.status)
        self.assertIn("unshown_offer", " ".join(result.unresolved))
        result, details, runtime, _ = self.run_case("rejected_repair", omit="2026-12-20T12:20", repair=d)
        self.assertEqual("insufficient_data", result.status)
        self.assertEqual(1, result.resources["compiler_attempts"])
        state = details["versions"][0]["workflow_state"]["stages"]
        self.assertEqual("hel_transport_063", state["transport"]["decision"]["return_id"])
        review = next(e for e in runtime.events if e["kind"] == "candidate_repair")
        self.assertEqual("invalid_repair", review["status"])

    def test_q_same_witness_passes_typed_and_joint_with_fewer_joint_submissions(self):
        for contract, expected in (("typed_decisions", 4), ("joint_decision", 1)):
            result, _, _, client = self.run_case(contract, contract=contract)
            self.assertEqual("snapshot_feasible", result.status, result.unresolved)
            self.assertEqual(expected, sum(q["schema"] is not None for q in client.requests))
