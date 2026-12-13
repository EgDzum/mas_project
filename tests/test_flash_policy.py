from dataclasses import replace
import unittest

from src.checks import validate_trip
from src.checks.snapshot_feasibility import assess_snapshot, PILOT, POLICY
from src.evaluator_v2 import EvaluatorV2
from src.profiles_v2 import development_profile
from src.run_audit import denied_attempts
from src.transport_coverage import arrival_gaps
from tests import test_temporal as recorded


class FlashPolicyTests(unittest.TestCase):
    def setUp(self):
        recorded.TemporalTests.setUpClass.__func__(type(self))
        recorded.TemporalTests.setUp(self)
        self.reg.snapshot_policy = PILOT

    def test_shorter_visit_and_meal_with_exact_routes_and_user_limit(self):
        from datetime import timedelta
        from src.temporal import _Pass
        from src.contracts import jsonable
        from src.architectures.decisions import ItineraryDecision
        # Preserve the recorded departures. Only the time spent inside is shorter.
        self.calc.version = 1
        trial = _Pass(self.calc, self.a, True)
        state = trial.run()
        self.assertIsNotNone(state.candidate, state.diagnostic)
        events = tuple(replace(e, duration_minutes=e.duration_minutes-15)
                       if e.kind in ("visit", "meal") else e for e in state.events)
        _, issues = trial.checks.validate("itinerary", jsonable(ItineraryDecision(events)))
        self.assertFalse(issues)
        plan = state.candidate.plan
        items = [replace(e, end_at=e.end_at-timedelta(minutes=15))
                 if e.type in ("visit", "meal") else e for e in plan.items]
        plan = replace(plan, items=items)
        def check(req):
            strict = validate_trip(self.ds.catalogs, req, plan, route_evidence=self.reg.route_evidence).to_dict()
            return assess_snapshot(self.ds.catalogs, req, plan, strict, PILOT)
        self.assertEqual(check(self.req)["status"], "passed")
        hard = replace(self.req, constraints=replace(self.req.constraints, min_visit_minutes_per_day=90))
        self.assertEqual(check(hard)["status"], "failed")
        short = replace(self.a, stops=tuple(replace(x, minutes=x.minutes-15)
                        if x.kind in ("visit", "meal") else x for x in self.a.stops))
        trial = _Pass(self.calc, short, True)
        trial.prepare()
        self.assertTrue(trial.state.quality_notes)

    def test_sleep_duration_and_author_bounds(self):
        from datetime import timedelta
        from src.temporal import ScheduleQuality, _Pass, UTC
        from tests.temporal_control import sunday
        trial = _Pass(self.calc, self.a, True, ScheduleQuality())
        rest = next(x for x in self.a.stops if x.kind == "rest")
        lo = sunday("00:00").astimezone(UTC) - timedelta(hours=8)
        hi = lo + timedelta(hours=7)
        for hours in (8, 9, 10):
            start = trial.preferred(replace(rest, minutes=hours*60), lo, lo, hi)
            self.assertEqual(start+timedelta(hours=hours), sunday("07:00"))
        self.assertEqual(trial.preferred(rest, lo, lo, lo), lo)

    def test_quality_version_room_wait_leisure_and_labels(self):
        from src.utility_v2 import QUALITY_VERSION, quality
        from src.checks.dynamic_routes import resolve_routes
        from datetime import timedelta
        plan = self.calc.schedule(self.a, complete=True).candidate.plan
        ev = EvaluatorV2(self.ds.catalogs, self.req, self.reg.route_evidence, policy=PILOT)
        routes, issues = resolve_routes(self.ds.catalogs, self.req, plan, self.reg.route_evidence)
        self.assertFalse(issues)
        def q(items):
            return quality(replace(plan, items=items), self.req, routes, ev.params, ev.index, version=QUALITY_VERSION)
        baseline = q(plan.items)
        self.assertEqual(baseline, q([replace(i, label="free time", notes="leisure") for i in plan.items]))
        self.assertGreater(baseline["L"], 60)
        self.assertIn("room_time", {g["kind"] for g in baseline["gaps"]})
        visit = next(i for i in plan.items if i.type == "visit")
        length = ev.index[visit.reference_id].recommended_duration_minutes
        longer = replace(visit, end_at=visit.start_at + timedelta(minutes=length+15))
        value = q([longer if i is visit else i for i in plan.items])
        self.assertEqual(value["planned_leisure"][0]["extra_visit_seconds"], 900)
        self.assertEqual(value["L"], baseline["L"])

    def test_meals_and_hotel_geography_are_advisory(self):
        from src.event_contract import comfort_view
        state = self.calc.schedule(self.a, complete=True)
        view = comfort_view(state)
        self.assertIn("dinner", view["meals"]["2026-12-19"]["consider"])
        self.assertNotIn("dinner", view["meals"]["2026-12-20"]["consider"])
        card, = self.reg.search_view("search_stays", {"items":self.reg.rows["stays"][:1]})["items"]
        self.assertTrue(card["terminal_km_direct"])

    def test_return_uses_later_recorded_walk_only_if_flexible(self):
        from datetime import timedelta
        from src.temporal import ScheduleQuality, _Pass, UTC, ceil_minute
        walks = sorted((getattr(x, "route", x) for x in self.records), key=lambda x:x.departure_at)
        first, later = [x for x in walks if x.origin_id == "hel_place_001"
                        and x.destination_id == "station_helsinki_central"]
        for fixed, expected in ((None, later), (first.departure_at, first)):
            trial = _Pass(self.calc, self.a, True, ScheduleQuality())
            trial.state.cutoff = (ceil_minute(first.arrival_at) + (later.departure_at-first.departure_at)
                                  + timedelta(minutes=5))
            arrival = trial.transfer(first.origin_id, first.destination_id, first.departure_at.astimezone(UTC),
                                     "walk", fixed, "return")
            self.assertEqual(trial.state.route_ids, [expected.route_id])
            self.assertEqual(arrival, expected.arrival_at)
            self.assertLessEqual(arrival, trial.state.cutoff)

    def test_handoff_prose_does_not_discard_structured_evidence(self):
        from src.architectures.simple_mas import role_tools
        from types import SimpleNamespace
        roles = role_tools(SimpleNamespace(definitions=[], snapshot_policy=PILOT,
                                           planning=SimpleNamespace(flat=True)))
        for role, tools in roles.items():
            fields = tools[-1]["parameters"]["properties"]
            prose = "task" if role == "coordinator" else "summary"
            self.assertEqual(fields[prose], {"type": "string", "minLength": 1})
            self.assertIn("handoff_ids" if role == "coordinator" else "uncertainties", fields)

    def luggage_trip(self):
        stops = list(self.a.stops)
        i = next(i for i, stop in enumerate(stops) if stop.kind == "check_in")
        stops[i:i] = [replace(stops[i], kind=k, key=k, minutes=5)
                      for k in ("luggage_drop", "luggage_pickup")]
        return self.calc.schedule(replace(self.a, stops=tuple(stops)), complete=True)

    def test_optional_storage_separate_from_strict_and_budget(self):
        state = self.luggage_trip()
        self.assertTrue(state.candidate, state.diagnostic)
        plan = state.candidate.plan
        strict = validate_trip(self.ds.catalogs, self.req, plan, route_evidence=self.reg.route_evidence).to_dict()
        self.assertEqual(strict["exit_code"], 3)
        self.assertIsNone(strict["cost"]["estimate_minor"])
        def assess(req, policy=PILOT):
            return assess_snapshot(self.ds.catalogs, req, plan, strict, policy)
        value = assess(self.req)
        self.assertEqual(value["status"], "passed", value["blockers"])
        self.assertEqual(value["experimental_total_minor"], 44900)
        self.assertEqual(value["unpriced_extras"], ["optional_hotel_storage"])
        self.assertEqual(assess(self.req, POLICY)["status"], "incomplete")
        hard = replace(self.req, constraints=replace(self.req.constraints, luggage_required=True))
        self.assertEqual(assess(hard)["status"], "incomplete")
        self.assertEqual(assess(replace(self.req, budget_kopecks=44899))["status"], "failed")
        self.reg.request = hard
        self.assertEqual(self.luggage_trip().diagnostic.code, "storage")

    def test_arrival_and_selection(self):
        gaps = arrival_gaps(self.reg, self.reg.rows["transport"][:10])
        self.assertGreater(gaps["rows"]["hel_transport_001"][1], 360)
        plan = self.calc.schedule(self.a, complete=True).candidate.payload
        for policy in (PILOT, POLICY):
            evaluator = EvaluatorV2(self.ds.catalogs, self.req, self.reg.route_evidence, policy=policy)
            row = evaluator.review(plan, development_profile().public)
            self.assertEqual("cost" in row["objectives"], policy == POLICY)

    def test_limit_propagating_to_parent_is_not_a_second_denial(self):
        def event(seq, kind, parent=None, **extra):
            return dict(seq=seq, kind="tool_"+kind, actor="a", name="delegate", parent_id=parent, **extra)
        events = [event(1, "attempt"), event(2, "call", 1), event(3, "attempt"),
                  event(4, "attempt_limit", 3), event(5, "attempt_limit", 1)]
        self.assertEqual(denied_attempts(events), 1)
        events[4]["admitted"] = False
        with self.assertRaises(ValueError):
            denied_attempts(events)

    def test_short_opening_is_not_a_closed_window(self):
        from datetime import datetime
        from src.planning_memory import window_risk
        day = "2026-12-19"
        cards = {"museum": {"duration_minutes": 90, "opening_hours": {
            day: [[day+"T10:00:00+02:00", day+"T18:00:00+02:00"]]}}}
        risk = window_risk(cards, day, datetime.fromisoformat(day+"T11:15:00+02:00"))
        self.assertEqual(risk["shorter_possible"], ["museum"])
        self.assertFalse(risk["possible_conflict"])
        self.assertFalse(risk["no_open_time"])

    def test_estimate_counts_towards_budget_but_is_never_strict(self):
        from unittest.mock import patch
        plan = self.calc.schedule(self.a, complete=True).candidate.plan
        # Isolate the ledger from ticket selection (tested with the HSL catalog separately).
        fare = next(i for i in self.ds.fares.items if i.id == "hsl_abcde_single")
        price = fare.price.amount_minor
        estimate = dict(status="estimated", total_minor=2*price, tickets=[
            dict(fare_id=fare.id, adults=2, unit_minor=price, cost_minor=2*price, route_ids=[])])
        with patch("src.checks.trip.calculate_fares", return_value=estimate):
            strict = validate_trip(self.ds.catalogs, self.req, plan, route_evidence=self.reg.route_evidence).to_dict()
        self.assertIsNone(strict["cost"]["total_minor"])
        self.assertIn("ESTIMATED_HSL_FARE", [x["code"] for x in strict["incomplete_data"]])
        snapshot = assess_snapshot(self.ds.catalogs, self.req, plan, strict, PILOT)
        self.assertEqual(snapshot["status"], "passed")
        self.assertEqual(snapshot["lines"][-1]["snapshot_price_basis"], "estimated_HSL_ABCDE")
        self.assertEqual(snapshot["experimental_total_minor"], 44900+2*price)
        budget = replace(self.req, budget_kopecks=44900+2*price-1)
        self.assertEqual(assess_snapshot(self.ds.catalogs, budget, plan, strict, PILOT)["status"], "failed")
