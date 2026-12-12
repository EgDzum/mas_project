"""Offline scheduler regression tests. Successful routes are actual Valhalla recordings."""
import json
import unittest
from copy import deepcopy
from dataclasses import replace
from datetime import date, datetime, timedelta
from unittest.mock import patch
from zoneinfo import ZoneInfo

from src.checks import validate_trip
from src.checks.snapshot_feasibility import assess_snapshot
from src.contracts import digest, read_json
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case
from src.routing import RoutingDataset, RoutingService
from src.routing.evidence import RouteEvidence
from src.routing.exceptions import RouteNotFound, ServerUnavailable
from src.routing.hsl import calculate_fares
from src.routing.locations import LocationCatalog
from src.routing.store import RouteStore, _decode
from src.runtime import Runtime, Limits
from src.schedules import materialize_schedule
from src.temporal import TemporalScheduler, ceil_minute, preserves_intent
from src.tools import ToolRegistry
from tests.helsinki_smoke import RecordedClient
from tests.routing_support import FIXTURES, ROOT, scratch
from tests.temporal_control import remote, stages, sunday, witness
from tests.test_routing import helsinki_available


@unittest.skipUnless(helsinki_available(), "Helsinki timezone data required")
class TemporalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cfg = load_config(ROOT / "configs/helsinki.openrouter-joint.toml")
        cls.ds, cls.req = load_pilot_case(cfg, "helsinki_smoke_01")
        cls.loc = cls.ds.locations.with_additional(LocationCatalog.load(ROOT / cfg["routing_access"]))
        cls.policy = cfg["snapshot_feasibility_policy"]
        cls.records = [_decode(json.dumps(x)) for x in read_json(FIXTURES / "task16_routes.json")["routes"]]

    def setUp(self):
        store = RouteStore(self.enterContext(scratch()) / "routes.sqlite")
        for record in self.records:
            store.save(record)
        proof = RouteEvidence(store, self.loc, self.ds.manifest, self.ds.fares)
        pinned = self.ds.manifest["routing"]
        graph = RoutingDataset(pinned["valhalla_version"], pinned["osm_sha256"], pinned["gtfs_sha256"],
                               frozenset(date(2026, 12, day) for day in range(10, 24)), {})
        self.service = RoutingService(self.loc, graph, store, client=RecordedClient(),
                                      tileset_last_modified=pinned["tileset_last_modified"])
        self.runtime = Runtime(self.id())
        self.reg = ToolRegistry(dict(self.ds.catalogs), self.req, self.runtime, routing=self.service,
                                route_evidence=proof, snapshot_policy=self.policy)
        self.calc = TemporalScheduler(self.reg)
        self.a = witness()

    def full(self, **changes):
        return self.calc.schedule(replace(self.a, **changes), complete=True)

    def test_partial_to_full_projection_cost_and_replayable_evidence(self):
        inputs = stages()
        before = digest(inputs)
        states = [self.calc.schedule(a, complete=i == 3) for i, a in enumerate(inputs)]
        self.assertEqual([1, 2, 3, 4], [s.version for s in states])
        self.assertEqual([52240, 29840, 20640, 15100], [s.remaining_minor for s in states])
        for s in states[:-1]:
            self.assertEqual("partial_scheduled", s.status)
            self.assertIsNone(s.candidate)
        partial, final = states[-2:]
        self.assertEqual(["daily_meal_missing"] * 2, [i.code for i in partial.pending])
        self.assertEqual(20640-1760, partial.reserve(45, 1760)["remaining_minor"])
        self.assertEqual("scheduled", final.status)
        self.assertEqual(before, digest(inputs))
        self.assertEqual(6, len(final.route_ids))
        self.assertEqual(1, self.runtime.counts["compiler_route_reuses"])
        self.assertEqual(9, self.runtime.counts["route_cache_hits"])
        self.assertEqual(6, self.runtime.counts["compiler_saved_route_reads"])
        self.assertTrue(preserves_intent(self.a, final.candidate.payload))
        for index, field, value in [(1, "mode", "car"), (2, "reference_id", "other"),
                                    (2, "end_at", sunday("10:00").isoformat())]:
            changed = deepcopy(final.candidate.payload)
            changed["items"][index][field] = value
            self.assertFalse(preserves_intent(self.a, changed))
        strict = validate_trip(self.ds.catalogs, self.req, final.candidate.plan,
                               route_evidence=self.reg.route_evidence).to_dict()
        self.assertEqual(3, strict["exit_code"])
        self.assertEqual("passed", assess_snapshot(self.ds.catalogs, self.req, final.candidate.plan, strict)["status"])
        self.assertEqual(20, final.events[-2].duration_minutes)
        self.assertEqual(final.cutoff, final.events[-2].start_at)
        self.assertEqual(sunday("00:00"), final.events[8].start_at)
        self.assertEqual(sunday("10:50"), final.events[12].start_at)
        self.assertEqual(sunday("11:00"), ceil_minute(sunday("10:59:59.999")))

    def test_a_and_c_optimistic_limits_before_http(self):
        for ticket, code in [("050", "activity_window_too_short"), ("061", "time_lower_bound")]:
            failed = self.full(transport=replace(self.a.transport, return_id="hel_transport_" + ticket))
            self.assertEqual(("conflict", code), (failed.status, failed.diagnostic.code))
        self.assertEqual(35, failed.diagnostic.deficit_minutes)
        self.assertFalse(self.runtime.counts.get("valhalla_http_attempts"))

    def test_b_remote_with_and_without_fixed_breakfast(self):
        fixed, flexible = (self.calc.schedule(remote(f), complete=True) for f in (True, False))
        self.assertEqual(("conflict", "arrival_window"), (fixed.status, fixed.diagnostic.code))
        self.assertAlmostEqual(113*60+52.814, fixed.diagnostic.deficit_minutes*60)
        self.assertEqual(("unknown", "terminal_arrival"), (flexible.status, flexible.diagnostic.code))
        self.assertAlmostEqual(9.47, flexible.diagnostic.deficit_minutes*60)
        self.assertEqual(6, len(flexible.route_ids))
        self.assertIsNone(flexible.candidate)

    def test_d_e_f_and_minimum_rest(self):
        stops = self.a.stops
        self.assertEqual("daily_visit_missing", self.full(stops=stops[:-1]).diagnostic.code)
        rest = replace(stops[3], key="extra")
        for bad in [(rest, *stops), (*stops, replace(rest, day=self.req.end_date))]:
            self.assertEqual("rest_outside_stay", self.full(stops=bad).diagnostic.code)
        failed = self.full(transport=replace(self.a.transport, return_id="hel_transport_069"),
                           return_depart_at=sunday("15:00"))
        self.assertEqual(("return_deadline", 20), (failed.diagnostic.code, failed.diagnostic.deficit_minutes))
        short = (*stops[:3], replace(stops[3], minutes=359), *stops[4:])
        self.assertEqual("insufficient_rest", self.full(stops=short).diagnostic.code)
        self.assertEqual("stay_rooms", self.full(stay=replace(self.a.stay, rooms=2)).diagnostic.code)
        self.assertEqual("invalid_stop", self.full(stops=(replace(stops[0], mode="jet"),)).diagnostic.code)

    def test_calendar_exceptions_closed_unknown_multiple(self):
        zone = ZoneInfo(self.req.timezone)
        doc = self.reg.catalogs["food"]
        day = self.req.start_date
        for override, status in [([], "conflict"), (None, "unknown"),
                                 ([["07:00", "07:15"], ["09:00", "12:00"]], "scheduled")]:
            schedule = materialize_schedule({"weekly": {"sat": [], "sun": []},
                                             "exceptions": {str(day): override}}, day, day, zone)
            self.reg.catalogs["food"] = replace(doc, items=[replace(i, opening_hours=schedule)
                                                if i.id == "hel_food_002" else i for i in doc.items])
            result = self.full()
            self.assertEqual(status, result.status)
        self.assertEqual(9, result.events[2].start_at.hour)

    def test_missing_route_and_resource_limit_preserve_prefix(self):
        for error in (ServerUnavailable("offline"), RouteNotFound("No path", http_status=400, error_code=442)):
            with patch.object(self.service, "get_route", side_effect=error):
                state = self.full()
                self.assertEqual("unknown", state.status)
                self.assertEqual(error.code, state.diagnostic.code)
                if isinstance(error, RouteNotFound):
                    self.assertEqual(442, state.diagnostic.observed.route["error_code"])
        self.runtime.limits = Limits(valhalla_http_attempts=1)
        state = self.full()
        self.assertEqual("resource_limit", state.status)
        self.assertIsNone(state.candidate)
        self.assertEqual(1, len(state.route_ids))
        self.assertEqual("meal", state.events[-1].kind)

    def test_exact_key_invalidation(self):
        self.full()
        stops = self.a.stops
        for values in ({"mode": "public_transport"}, {"offer_id": "hel_food_003"},
                       {"depart_at": datetime.fromisoformat("2026-12-19T06:10+02:00")}):
            with patch.object(self.service, "get_route", side_effect=ServerUnavailable("offline")) as call:
                state = self.full(stops=(replace(stops[0], **values), *stops[1:]))
                self.assertEqual("unknown", state.status)
                call.assert_called_once()
                self.assertFalse(state.route_ids)

    def test_hard_input_and_walking_limits(self):
        stops = self.a.stops
        for field, code in [({"offer_id": "missing"}, "unknown_id"),
                            ({"minutes": 1}, "activity_duration"),
                            ({"booking_id": "missing"}, "booking_not_available"),
                            ({"earliest": sunday("12:00"), "latest": sunday("10:00")}, "hard_window")]:
            invalid = self.full(stops=(replace(stops[0], **field), *stops[1:]))
            self.assertEqual(code, invalid.diagnostic.code)
        self.reg.request = replace(self.req, budget_kopecks=44000)
        self.assertEqual(900, self.full().diagnostic.deficit_minor)
        self.assertFalse(self.runtime.counts.get("valhalla_http_attempts"))
        self.reg.request = replace(self.req, constraints=replace(self.req.constraints, max_walking_minutes_per_day=1))
        limited = self.full()
        self.assertEqual("walking_limit", limited.diagnostic.code)
        self.assertIsNone(limited.candidate)

    def test_incomplete_cost_cannot_be_zero(self):
        with patch("src.temporal.calculate_fares", return_value={"status": "unknown", "total_minor": None}):
            state = self.full()
        self.assertEqual(("unknown", "unknown_fare"), (state.status, state.diagnostic.code))
        self.assertIsNone(state.remaining_minor)
        self.assertIsNone(state.candidate)

    def test_real_transit_unknown_price_and_walk_only(self):
        ferry = next(x for x in self.records if x.transit_segments)
        walk = next(x for x in self.records if x.status == "walk_only")
        self.assertEqual("multimodal", walk.requested_mode)
        self.assertEqual("pedestrian", walk.actual_mode)
        self.assertEqual(0, calculate_fares([walk], None, 2)["total_minor"])
        self.assertEqual("hsl_1019", ferry.transit_segments[0].line_id)
        self.assertIsNone(calculate_fares([ferry], None, 2)["total_minor"])
        self.assertEqual(660, calculate_fares([ferry], self.ds.fares, 2)["total_minor"])
