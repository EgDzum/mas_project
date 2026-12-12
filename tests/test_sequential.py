"""Sequential Fixed Workflow with recorded HTTP from the live TASK_17 control."""
from dataclasses import replace
from datetime import date, timedelta
import json
import unittest
from unittest.mock import patch

from src.architectures.sequential import SCHEMAS, apply_choice, reserve_issue
from src.batch import verify_run
from src.contracts import read_json
from src.experiments import load_config, run_one
from src.helsinki_runs import load_pilot_case, persist_helsinki_run, replay_helsinki_run
from src.llm import OpenAIClient, Reply, ScriptedClient, validate_strict_schema
from src.routing import RoutingDataset, RoutingService
from src.routing.evidence import RouteEvidence
from src.routing.exceptions import ServerUnavailable
from src.routing.locations import LocationCatalog
from src.routing.store import RouteStore
from src.runtime import Limits, Runtime
from src.temporal import ScheduleQuality, TemporalScheduler, preserves_intent
from src.checks import validate_trip
from src.checks.snapshot_feasibility import assess_snapshot
from tests.meal_control import meal_intent
from src.tools import ToolRegistry
from tests.helsinki_smoke import RecordedClient
from tests.routing_support import FIXTURES, ROOT, scratch
from tests.sequential_control import replies
from tests.temporal_control import sunday, witness
from tests.test_openrouter_helsinki import runner
from tests.test_routing import helsinki_available
from tests.test_workflow_decisions import PROFILE, response


@unittest.skipUnless(helsinki_available(), "Helsinki timezone data required")
class SequentialTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.cfg = load_config(ROOT / "configs/helsinki.openrouter-sequential.toml")
        cls.ds, cls.req = load_pilot_case(cls.cfg, cls.cfg["scenario"])
        pin = cls.ds.manifest["routing"]
        cls.graph = RoutingDataset(pin["valhalla_version"], pin["osm_sha256"], pin["gtfs_sha256"],
                                   frozenset(date(2026, 12, day) for day in range(10, 24)), {})
        cls.loc = cls.ds.locations.with_additional(LocationCatalog.load(ROOT / cls.cfg["routing_access"]))

    def setUp(self):
        self.home = self.enterContext(scratch())
        self.http = RecordedClient()
        self.http.records = {k: v for k, v in self.http.records.items() if k.startswith("status:")}
        self.http.records.update(read_json(FIXTURES / "task17_http.json"))
        self.http.records.update(read_json(FIXTURES / "task19_http.json"))
        store = RouteStore(self.home / "routes.sqlite")
        self.proof = RouteEvidence(store, self.loc, self.ds.manifest, self.ds.fares)
        self.service = RoutingService(self.loc, self.graph, store, client=self.http,
                                      tileset_last_modified=self.ds.manifest["routing"]["tileset_last_modified"])
        self.runtime = Runtime(self.id(), limits=Limits(**self.cfg["limits"]), pricing=read_json(ROOT / self.cfg["pricing"]))
        self.options = dict(route_evidence=self.proof, routing=self.service, alternative_limit=1,
                            workflow_contract=self.cfg["workflow_contract"], snapshot_policy=self.cfg["snapshot_feasibility_policy"])

    def workflow(self, script):
        self.client = ScriptedClient(script)
        result, details, _, _ = run_one("workflow", self.req, self.ds.catalogs, self.client, self.runtime,
                                        PROFILE, **self.options)
        self.assertNotEqual("error", result.status, self.runtime.events[-1])
        return result, details["versions"][0]["workflow_state"]

    def scheduler(self):
        return TemporalScheduler(ToolRegistry(self.ds.catalogs, self.req, self.runtime, **self.options),
                                 shift_checkout=True)

    def test_a_to_j_p_stage_inputs_and_projection(self):
        result, flow = self.workflow(replies())
        self.assertEqual("snapshot_feasible", result.status)
        self.assertEqual((1, 0), (result.resources["submitted_count"], len(result.plans)))
        states = flow["states"]
        self.assertEqual("hel_transport_063", states["transport"]["intent"]["transport"]["return_id"])
        self.assertEqual("hel_stay_loc_003", states["accommodation"]["stay_location"])
        self.assertEqual("partial_scheduled", states["activities"]["status"])
        self.assertIsNone(states["activities"]["candidate"])
        requests = self.client.requests
        task = lambda i: json.loads(requests[i]["messages"][1]["content"])
        self.assertEqual(52240, task(5)["state"]["remaining_minor"])
        self.assertEqual(3, len(task(5)["estimates"][0]["cells"][0]))
        self.assertGreater(task(2)["searches"][0]["total"], 3)
        self.assertEqual(3, task(2)["searches"][0]["next_offset"])
        self.assertEqual(30, task(8)["optimistic_meal_reserves_excluding_travel"]["2026-12-20/any"]["minutes"])
        food = task(-1)["state"]
        self.assertEqual(["daily_meal_missing"] * 2, [item[0] for item in food["obligations"]])
        self.assertTrue(food["potential_gaps"])
        self.assertEqual("hel_place_001", food["ordered_stops"][0]["location_id"])
        self.assertNotIn("route_ids", food)
        self.assertNotIn("PRIVATE_VALUE", json.dumps(requests))
        self.assertNotIn("hel_food_003", json.dumps(requests[:9]))
        plan, = result.snapshot_plans
        self.assertTrue(preserves_intent(witness(), plan))
        self.assertEqual(15100, states["food"]["remaining_minor"])
        waits = [e for e in self.runtime.events if e["kind"] == "checkout_wait"]
        self.assertEqual(["shifted", "shifted"], [e["outcome"] for e in waits])
        self.assertNotEqual(waits[-1]["old_route"], waits[-1]["new_route"])
        self.assertEqual(sunday("09:55"), self.proof.resolve(waits[-1]["new_route"]).departure_at)
        self.assertAlmostEqual(28.055, waits[-1]["new_wait_seconds"])
        self.assertEqual(sunday("00:00").isoformat(), plan["items"][7]["end_at"])
        self.assertEqual(sunday("12:40").isoformat(), plan["items"][-2]["start_at"])
        self.assertEqual(["activities", "food"], [e["stage"] for e in self.runtime.events
                                                if e["kind"] == "waiting_review"])

    def test_i_j_fixed_bound_and_optional_route_failure_keep_original(self):
        a = witness()
        locked = replace(a, stops=tuple(replace(x, latest=sunday("00:00")) if x.kind == "check_out"
                                         else x for x in a.stops))
        calc = self.scheduler()
        first = calc.schedule(locked, complete=True)
        self.assertEqual("scheduled", first.status)
        with patch.object(self.service, "get_route", side_effect=ServerUnavailable("offline")):
            second = calc.schedule(a, complete=True)
        self.assertEqual(first.route_ids, second.route_ids)
        self.assertEqual("scheduled", second.status)
        self.assertEqual("retained", self.runtime.events[-1]["outcome"])

    def test_k_l_early_return_replaces_only_ticket_and_rechecks(self):
        script = replies()
        correct = script[2]
        script[2] = response({"outbound_id": "hel_transport_002", "return_id": "hel_transport_050"})
        script[9:9] = [Reply(text=""), correct]
        result, flow = self.workflow(script)
        self.assertEqual("snapshot_feasible", result.status)
        self.assertEqual(1, flow["revisions"])
        self.assertEqual(["accommodation", "activities"], [e["stage"] for e in self.runtime.events
                         if e["kind"] == "recheck_dependency"])
        revision = next(e for e in self.runtime.events if e["kind"] == "revision")
        self.assertEqual("transport", revision["stage"])
        self.assertEqual("activity_window_too_short", revision["feedback"]["diagnostic"]["code"])
        self.assertEqual("hel_transport_063", result.snapshot_plans[0]["items"][-1]["reference_id"])

    def test_two_revisions_and_unseen_offer(self):
        script = replies()[:2]
        for i in range(3):
            if i:
                script.append(Reply(text=""))
            script.append(response({"outbound_id": "hel_transport_002", "return_id": f"unseen{i}"}))
        result, flow = self.workflow(script)
        self.assertEqual((2, "invalid_decision"), (flow["revisions"], result.status))
        self.assertEqual(0, result.resources["submitted_count"])

    def test_m_unavailable_and_unknown_fares(self):
        with patch.object(self.service, "get_route", side_effect=ServerUnavailable("offline")):
            result, _ = self.workflow(replies())
            self.assertEqual("insufficient_data", result.status)
            self.assertFalse(result.snapshot_plans)
        with patch("src.temporal.calculate_fares", return_value={"total_minor": None}):
            state = self.scheduler().schedule(witness(), complete=True)
            self.assertEqual("unknown_fare", state.diagnostic.code)
            self.assertIsNone(state.candidate)

    def test_n_o_limit_preserves_partial(self):
        self.runtime.limits = replace(self.runtime.limits, llm_attempts=9)
        result, flow = self.workflow(replies())
        self.assertEqual("budget_exhausted", result.status)
        self.assertEqual(0, result.resources["submitted_count"])
        self.assertEqual("partial_scheduled", flow["states"]["activities"]["status"])

    def test_q_config_and_request_format(self):
        runner.check_profile(self.cfg)
        old = load_config(ROOT / "configs/helsinki.openrouter-joint.toml")
        self.assertEqual(old["limits"], self.cfg["limits"])
        self.assertEqual(old["llm"], self.cfg["llm"])
        for cap in (.300001, None, 0):
            with self.assertRaises(ValueError):
                runner._apply_cost_cap(self.cfg, "next", "previous", cap)
        with self.assertRaises(ValueError):
            runner._apply_cost_cap(self.cfg, "next", None, .30)
        client = object.__new__(OpenAIClient)
        client.config = self.cfg["llm"]
        client.transport = client.config["transport"]
        for schema in SCHEMAS.values():
            validate_strict_schema(schema)
            payload = client.payload([], [], schema, 3000)
            self.assertTrue(payload["response_format"]["json_schema"]["strict"])
            self.assertNotIn("tools", payload)

    def test_r_sealed_replay(self):
        directory = self.home / "sealed"
        with patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph):
            result = persist_helsinki_run(directory, self.cfg, "workflow", self.req.id, ScriptedClient(replies()),
                                            PROFILE, valhalla_client=self.http)
        self.assertEqual("snapshot_feasible", result["status"])
        self.assertTrue(verify_run(directory))
        report = replay_helsinki_run(directory, self.cfg, PROFILE)
        self.assertEqual(read_json(directory / "evaluation.json"), report)
        self.assertEqual(1, report["snapshot_feasibility"]["passed_count"])
        self.assertEqual(44900, report["snapshot_feasibility"]["plans"][0]["experimental_total_minor"])
        self.assertEqual(3, report["snapshot_feasibility"]["plans"][0]["strict_exit_code"])

    def test_insertion_keys_and_reserves(self):
        sched = self.scheduler()
        intent = witness()
        base = replace(intent, stops=tuple(x for x in intent.stops if x.kind != "meal"))
        state = sched.schedule(base)
        issue = reserve_issue(state, {"2026-12-20/any": {"minutes": 1000, "group_minor": 0}}, self.req.timezone)
        self.assertEqual("meal_time_reserve", issue["code"])
        meal = json.loads(replies()[-1].text)["decision"]["meals"][0]
        with self.assertRaisesRegex(ValueError, "Unknown insertion"):
            apply_choice(base, "food", {"meals": [dict(meal, before_key="missing")]}, {})

    def test_quality_a_d_f_g_h_o(self):
        self.runtime.schedule_quality = ScheduleQuality()
        result, flow = self.workflow(replies())
        plan, = result.snapshot_plans
        self.assertTrue(preserves_intent(witness(), plan))
        food = json.loads(self.client.requests[-1]["messages"][1]["content"])
        self.assertEqual(dict(included=True, hours=None, source="stays.breakfast_included",
                              hours_source="stays.breakfast_hours",
                              offer_id="hel_stay_003"), food["state"]["hotel_breakfast"])
        self.assertTrue(next(o for o in food["offers"] if o["id"] == "hel_food_003")["price_basis"])
        state = flow["states"]["food"]
        self.assertEqual([300]*4, [w["reserve_seconds"] for w in state["waits"] if w["reserve_seconds"]])
        self.assertTrue(all(w["seconds"] >= w["reserve_seconds"] + w["rounding_seconds"]
                            for w in state["waits"]))
        self.assertEqual(2, sum(w["kind"] == "occupied_room" for w in state["waits"]))
        self.assertEqual("2026-12-19T23:00:00+02:00", plan["items"][7]["start_at"])
        self.assertEqual(sunday("05:00").isoformat(), plan["items"][7]["end_at"])
        self.assertEqual(sunday("12:40").isoformat(), plan["items"][-2]["start_at"])
        self.assertEqual(20, state["buffer_minutes"])
        self.assertTrue(any(g["kind"] == "before_opening" and g["access"] == "indoor_access_unknown"
                            for g in food["state"]["gap_details"]))

    def test_quality_b_c_e_preferences_yield_to_hard_bounds(self):
        for preferred, latest, hour in [("22:00", None, 22), ("23:00", 18, 18)]:
            with self.subTest(hour=hour):
                self.runtime.schedule_quality = ScheduleQuality(user_night_start=preferred)
                stops = []
                for x in witness().stops:
                    if x.kind == "check_out":
                        x = replace(x, earliest=sunday("05:00"))
                    if x.kind == "rest" and latest:
                        x = replace(x, latest=sunday("00:00")-timedelta(hours=6))
                    if x.key == "visit-19":
                        x = replace(x, latest=sunday("10:00")-timedelta(days=1))
                    stops.append(x)
                state = self.scheduler().schedule(replace(witness(), stops=tuple(stops)), complete=True)
                self.assertEqual("scheduled", state.status, state.diagnostic)
                self.assertEqual(hour, next(e.start_at.hour for e in state.events if e.kind == "rest"))
                self.assertEqual(bool(latest), any("night window" in n for n in state.quality_notes))
                self.assertTrue(any("insufficient slack" in n for n in state.quality_notes))

    def test_quality_i_j_six_meals(self):
        cfg = dict(self.cfg, cases="data/helsinki/development_meals.json")
        _, request = load_pilot_case(cfg, "helsinki_meals_dev_01")
        self.runtime.schedule_quality = ScheduleQuality()
        calc = TemporalScheduler(ToolRegistry(self.ds.catalogs, request, self.runtime, **self.options),
                                 shift_checkout=True)
        intent = meal_intent()
        partial = replace(intent, stops=tuple(x for x in intent.stops if x.kind != "meal"))
        pending = calc.schedule(replace(partial, stops=()))
        self.assertEqual(6, sum(i.code == "required_meal_missing" for i in pending.pending))
        missing = replace(intent, stops=tuple(x for x in intent.stops if x.key != "dinner-20"))
        self.assertEqual("required_meal_missing", calc.schedule(missing, complete=True).diagnostic.code)
        state = calc.schedule(intent, complete=True)
        self.assertEqual("scheduled", state.status, state.diagnostic)
        strict = validate_trip(self.ds.catalogs, request, state.candidate.plan, route_evidence=self.proof).to_dict()
        self.assertEqual("passed", assess_snapshot(self.ds.catalogs, request, state.candidate.payload, strict)["status"])

    def test_quality_k_graph_change_between_legs(self):
        original = self.http.request
        calls = []

        def request(action, payload):
            calls.append(action)
            body = original(action, payload)
            if action == "status" and calls.count("route") == 2:
                body = dict(body, tileset_last_modified=body["tileset_last_modified"] + 1)
            return body

        with patch.object(self.http, "request", side_effect=request):
            state = self.scheduler().schedule(witness(), complete=True)
        self.assertEqual(["status", "route", "status", "route", "status"], calls)
        self.assertEqual("dataset_mismatch", state.diagnostic.code)
        self.assertEqual(1, len(self.service.store.ids()))
        self.assertIsNone(state.candidate)

    def test_quality_l_m_p_exact_reuse_and_limit(self):
        self.runtime.schedule_quality = ScheduleQuality()
        calc = self.scheduler()
        first = calc.schedule(witness(), complete=True)
        used = self.runtime.counts["valhalla_http_attempts"]
        self.assertEqual(7, self.runtime.counts["valhalla_http_route"])
        self.assertEqual(8, self.runtime.counts["valhalla_http_status"])
        self.assertEqual(first.route_ids, calc.schedule(witness(), complete=True).route_ids)
        self.assertEqual(used, self.runtime.counts["valhalla_http_attempts"])
        self.runtime.limits = replace(self.runtime.limits, valhalla_http_attempts=used)
        changed = replace(witness(), stops=tuple(replace(x, minutes=46) if x.key == "meal-19" else x
                                                 for x in witness().stops))
        state = calc.schedule(changed, complete=True)
        self.assertEqual("resource_limit", state.status)
        self.assertIsNone(state.candidate)

    def test_quality_q_archived_replay_when_present(self):
        source = ROOT / self.cfg["runs_dir"] / "helsinki_smoke_01-task17-sequential-06/full"
        if not source.exists():
            self.skipTest("Local diagnostic archive unavailable")
        self.assertTrue(verify_run(source))
        self.assertEqual(read_json(source / "evaluation.json"), replay_helsinki_run(source, self.cfg))
