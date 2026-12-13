import io
import json
import unittest
from dataclasses import replace
from datetime import datetime, timedelta
from urllib.error import HTTPError, URLError
from unittest.mock import patch

from src.catalog import load_configured_dataset
from src.checks import validate_trip
from src.checks.dynamic_routes import validate_city_fragment
from src.evaluator import Evaluator
from src.routing import RouteStore, RoutingDataset, RoutingService, ValhallaClient
from src.routing.evidence import RouteEvidence
from src.routing.hsl import calculate_fares
from src.routing.models import ActualMode, RouteStatus, RoutingMode, TransitSegment, TransitStop
from src.runtime import LimitExceeded, Limits, Runtime
from src.schemas import parse_plan
from src.tools import ToolRegistry
from tests.fixtures import make_dataset
from tests.integration_route_tools import pilot_request, stamp, transfer
from tests.routing_support import ROOT, catalog, scratch, smoke
from tests.test_routing import fixture_dataset, helsinki_available


@unittest.skipUnless(helsinki_available(), "Helsinki timezone data required")
class RouteToolTests(unittest.TestCase):
    def setUp(self):
        self.path = self.enterContext(scratch())
        self.pilot = load_configured_dataset(ROOT / "configs/helsinki.toml")
        self.request = pilot_request(self.pilot)
        self.engine = RoutingDataset.load(fixture_dataset(self.path))
        self.fixture = smoke()
        status = self.fixture["status"]["response"]
        manifest = self.pilot.manifest | {"routing": self.pilot.manifest["routing"] | {
            "tileset_last_modified": status["tileset_last_modified"], "osm_sha256": self.engine.osm_sha256,
            "gtfs_sha256": self.engine.gtfs_sha256}}
        store = RouteStore(self.path / "saved.sqlite")
        self.client = ValhallaClient(retries=1, retry_delay=0)
        self.service = RoutingService(catalog(), self.engine, store, client=self.client)
        self.evidence = RouteEvidence(store, self.service.locations, manifest, self.pilot.fares)
        self.runtime = Runtime("routing-test", path=self.path / "events.jsonl")
        self.registry = self.make_registry(self.runtime)
        self.args = {"origin_id": "central", "destination_id": "senate", "mode": "walk",
                     "departure_datetime": stamp(19, "23:55"), "options": None}

    def make_registry(self, runtime):
        return ToolRegistry(self.pilot.catalogs, self.request, runtime, routing=self.service,
                            route_evidence=self.evidence)

    def http(self, req, timeout):
        action = req.full_url.rsplit("/", 1)[-1]
        args = json.loads(req.data)
        key = {"status": "status", "sources_to_targets": "matrix_auto"}.get(action)
        if action == "route":
            key = {"auto": "route_auto", "multimodal": "route_pedestrian", "pedestrian": "route_pedestrian"}[args["costing"]]
        return io.BytesIO(json.dumps(self.fixture[key]["response"]).encode())

    def saved(self):
        with patch.object(self.client._opener, "open", side_effect=self.http):
            return self.registry.execute("get_route", self.args)

    def test_strict_arguments_have_no_http_side_effect(self):
        with patch.object(self.client._opener, "open", side_effect=AssertionError("unexpected HTTP")):
            for args in ([], self.args | {"junk": True}, self.args | {"options": {}},
                         self.args | {"departure_datetime": "2026-12-19T23:55"},
                         self.args | {"departure_datetime": "2026-12-21T23:55+02:00"},
                         self.args | {"origin_id": "inexistent"}, self.args | {"destination_id": "central"},
                         self.args | {"options": {"use_bus": float("nan")}}):
                self.assertIn("error", self.registry.execute("get_route", args))
            for args in ({"origin_ids": ["central"] * 9, "destination_ids": ["senate"], "mode": "walk"},
                         {"origin_ids": ["central"], "destination_ids": ["senate"], "mode": "public_transport"}):
                self.assertIn("error", self.registry.execute("get_route_matrix", args))
            self.assertEqual("unknown_route", self.registry.execute("get_route_details", {"route_id": "route_" + "a" * 64})["error"])
        log = [json.loads(line) for line in self.runtime.path.read_text().splitlines()]
        self.assertTrue(any(event.get("arguments") == {"invalid_json_arguments": True} for event in log))

    def test_cache_attempts_replay_and_walk_only(self):
        with patch.object(self.client._opener, "open", side_effect=self.http) as opened:
            first = self.registry.execute("get_route", self.args)
            second = self.registry.execute("get_route", self.args | {"departure_datetime": "2026-12-19T21:55Z"})
            self.assertEqual(first, second)
            self.assertEqual(4, opened.call_count)  # status + route + status, then status + cache
            independent = replace(self.evidence, store=RouteStore(self.evidence.store.path))
            saved = independent.resolve(first["route_id"])
            self.assertTrue(saved.geometry)
            self.assertNotIn("geometry", first)
            self.assertEqual(first, self.registry.execute("get_route_details", {"route_id": saved.route_id}))
            self.assertEqual((3, 4, 1), tuple(self.runtime.counts[k] for k in ("tools", "valhalla_http_attempts", "route_cache_hits")))
            self.assertEqual(20, saved.arrival_at.day)
            self.assertEqual(11, first["duration_minutes"])
            walking = self.registry.execute("get_route", self.args | {"mode": "public_transport"})
            self.assertEqual(("walk_only", "walk"), (walking["status"], walking["actual_mode"]))
            self.assertNotEqual(first["route_id"], walking["route_id"])
            self.assertEqual(0, self.registry.execute("calculate_transport_fare", {"route_ids": [saved.route_id]})["total_minor"])
        self.assertEqual(saved, self.evidence.store.save(replace(saved, distance_m=1)))

    def test_batch_and_retry_cannot_bypass_runtime_limit(self):
        runtime = Runtime("limit", limits=Limits(valhalla_http_attempts=3))
        registry = self.make_registry(runtime)
        with patch.object(self.client._opener, "open", side_effect=self.http) as opened:
            pair = {k: v for k, v in self.args.items() if k != "mode"}
            with self.assertRaisesRegex(LimitExceeded, "valhalla_http_attempts"):
                registry.execute("compare_routes", pair | {"modes": ["walk", "public_transport"]})
            self.assertEqual(3, opened.call_count)
            self.assertEqual(1, runtime.counts["tools"])
        runtime = Runtime("retry-limit", limits=Limits(valhalla_http_attempts=1))
        with patch.object(self.client._opener, "open", side_effect=URLError("offline")) as opened:
            with self.assertRaises(LimitExceeded):
                self.make_registry(runtime).execute("get_route", self.args)
            self.assertEqual(1, opened.call_count)

    def test_no_route_and_unavailable_have_typed_errors(self):
        payload = io.BytesIO(b'{"error_code":442,"error":"No path could be found"}')
        failure = HTTPError("http://127.0.0.1:8002/route", 400, "bad", {}, payload)
        with patch.object(self.client._opener, "open", side_effect=[self.http_status(), failure]):
            result = self.registry.execute("get_route", self.args)
        self.assertEqual(("route_not_found", 442), (result["error"], result["error_code"]))
        with patch.object(self.client._opener, "open", side_effect=URLError("offline")) as opened:
            self.assertEqual("server_unavailable", self.registry.execute("get_route", self.args)["error"])
            self.assertEqual(2, opened.call_count)

    def http_status(self):
        return io.BytesIO(json.dumps(self.fixture["status"]["response"]).encode())

    def test_validator_and_evaluator_reject_forged_or_changed_transfer(self):
        result = self.saved()
        event = transfer(result, 1, 19)
        catalog_docs = self.pilot.catalogs
        cases = [(event | {"reference_id": "route_" + "a" * 64}, "UNKNOWN_ROUTE"),
                 (event | {"origin_id": "senate", "destination_id": "central"}, "ROUTE_ENDPOINTS"),
                 (event | {"mode": "car"}, "ROUTE_MODE"),
                 (event | {"start_at": stamp(19, "23:56")}, "ROUTE_DEPARTURE"),
                 (event | {"end_at": stamp(20, "00:00")}, "ROUTE_TOO_SHORT")]
        for bad, code in cases:
            with self.subTest(code=code):
                fragment = validate_city_fragment(catalog_docs, self.request, self.evidence, "central", [bad])
                self.assertEqual("failed", fragment["status"])
                self.assertIn(code, {v["code"] for v in fragment["violations"]})
        request = pilot_request(self.pilot, walking=5)
        low = validate_city_fragment(catalog_docs, request, self.evidence, "central", [event])
        self.assertIn("WALKING_LIMIT", {v["code"] for v in low["violations"]})
        legacy_plan = make_dataset()["plan"]
        raw = legacy_plan | {"snapshot_id": self.request.snapshot_id, "scenario_id": self.request.id,
                             "timezone": self.request.timezone, "items": [cases[0][0]],
                             "selected_stay": {"reference_id": "hel_stay_001", "rooms": 1, "nights": 1}}
        evaluated = Evaluator().evaluate(catalog_docs, self.request,
            {"run_id": "independent", "architecture": "workflow", "mode": "test", "plans": [raw]},
            {"weights": {"economy": 1}}, route_evidence=self.evidence)
        self.assertFalse(evaluated["plans"][0]["valid"])
        self.assertIn("UNKNOWN_ROUTE", json.dumps(evaluated["plans"][0]["report"]))
        trip = validate_trip(catalog_docs, self.request, parse_plan(raw | {"items": [event]}), route_evidence=self.evidence)
        self.assertNotIn("EVENT_REFERENCE_NOT_FOUND", json.dumps(trip.to_dict()))

    def ferry(self, at, number):
        # Ticket-window unit case. Live ferry responses are checked separately.
        foot = self.evidence.resolve(self.saved()["route_id"])
        now = datetime.fromisoformat(at)
        ids = ("hsl_1030701_transit_station", "hsl_1520702_transit_station")
        segment = TransitSegment("hsl_1019", "19", "ferry", "ferry", 4,
                                  TransitStop(ids[0], None, None, now + timedelta(minutes=10), False),
                                  TransitStop(ids[1], None, now + timedelta(minutes=25), None, False), False, ids)
        return replace(foot, route_id=f"ticket-test-{number}", departure_at=now, arrival_at=now + timedelta(minutes=30),
                       requested_mode=RoutingMode.MULTIMODAL, actual_mode=ActualMode.MULTIMODAL,
                       transit_segments=(segment,), has_ferry=True, status=RouteStatus.OK)

    def test_fare_reuse_day_pass_and_unknown_zone(self):
        fares = self.pilot.fares
        routes = [self.ferry(stamp(19, at), i) for i, at in enumerate(("08:00", "09:00", "11:00", "14:00", "17:00"))]
        shared = calculate_fares(routes[:2], fares, 2)
        self.assertEqual((660, 1), (shared["total_minor"], len(shared["tickets"])))
        self.assertEqual(2, len(shared["tickets"][0]["route_ids"]))
        day = calculate_fares(routes, fares, 2)
        self.assertEqual((2120, "hsl_ab_day_1"), (day["total_minor"], day["tickets"][0]["fare_id"]))
        tomorrow = [replace(self.ferry(stamp(20, at), i+10), route_id=f"tomorrow-{i}")
                    for i, at in enumerate(("11:00", "14:00", "17:00", "20:00"))]
        multi = calculate_fares(routes + tomorrow, fares, 2)
        self.assertEqual((3180, "hsl_ab_day_2"), (multi["total_minor"], multi["tickets"][0]["fare_id"]))
        self.assertIsNone(calculate_fares([routes[0], routes[0]], fares, 2)["total_minor"])
        segment = routes[0].transit_segments[0]
        unknown = replace(routes[0], transit_segments=(replace(segment, stop_ids=(segment.stop_ids[0], "unknown")),))
        self.assertIsNone(calculate_fares([unknown], fares, 2)["total_minor"])

    def test_estimate_only_for_confirmed_hsl_schedule(self):
        fares = self.pilot.fares
        def trip(at, number):
            route = self.ferry(stamp(19, at), number)
            segment = replace(route.transit_segments[0], operator_id="hsl_HSL",
                              line_id="hsl_test", transport_type="bus")
            return replace(route, transit_segments=(segment,), has_ferry=False)
        first, second = trip("08:00", 1), trip("09:00", 2)
        quote = calculate_fares([first, second], fares, 2)
        self.assertEqual(("estimated", 1220), (quote["status"], quote["total_minor"]))
        self.assertEqual([x["fare_id"] for x in quote["tickets"]], ["hsl_abcde_single"])
        self.assertEqual(quote["estimated_route_ids"], [first.route_id, second.route_id])
        segment, = first.transit_segments
        for invalid in (replace(segment, operator_id="other"),
                        replace(segment, boarding=replace(segment.boarding, assumed_schedule=True)),
                        replace(segment, alighting=replace(segment.alighting, arrival_at=None))):
            bad = replace(first, transit_segments=(invalid,))
            self.assertIsNone(calculate_fares([bad], fares, 2)["total_minor"])
        self.assertIsNone(calculate_fares([replace(first, status=RouteStatus.SCHEDULE_UNVERIFIED)],
                                         fares, 2)["total_minor"])
