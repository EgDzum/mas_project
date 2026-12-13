from dataclasses import replace
import unittest

from src.checks.snapshot_feasibility import PILOT
from src.evaluator_v2 import EvaluatorV2, PARETO, dominates, duplicate
from src.event_contract import preference_tools
from src.profiles_v2 import development_profile
from tests import test_temporal as recorded


class ParetoTripsTests(unittest.TestCase):
    def setUp(self):
        recorded.TemporalTests.setUpClass.__func__(type(self))
        recorded.TemporalTests.setUp(self)
        self.reg.snapshot_policy = PILOT
        self.raw = self.calc.schedule(self.a, complete=True).candidate.payload
        self.ev = EvaluatorV2(self.ds.catalogs, self.req, self.reg.route_evidence, policy=PILOT)
        self.public = development_profile().public

    def test_distinct_axes_and_disclosed_comfort(self):
        row = self.ev.review(self.raw, self.public)
        axes = row["objectives"]
        self.assertIn("quality", axes)
        self.assertIn("walk", axes)
        self.assertIn("C", axes)
        self.assertEqual(axes["expense"][0], -row["cost"])
        changed = replace(self.public, comfortable_minor=row["cost"] + 1)
        self.assertEqual(self.ev.public_view(row, changed)["objectives"]["expense"], (0, 0))
        self.assertFalse(dominates(dict(walk=(-15, -15), food=(0, 1)),
                                   dict(walk=(-20, -20), food=(1, 1))))

    def test_replay_and_substantive_pace(self):
        result = self.ev.select([self.raw, self.raw], self.public)
        self.assertEqual(result["pareto_version"], PARETO)
        self.assertEqual(len(result["selected"]), 1)
        row = result["checks"][0]
        sig = row["signature"]
        for delta in (5, 59, 60):
            tempo = tuple(v+delta for v in sig[-1])
            other = dict(row, signature=(*sig[:5], tempo))
            self.assertEqual(duplicate(row, other, self.req.budget_minor, self.ev.params), delta < 60)
        old = EvaluatorV2(self.ds.catalogs, self.req, self.reg.route_evidence, policy=PILOT,
                          pareto_version=None).select([self.raw], self.public)
        self.assertNotIn("pareto_version", old)
        self.assertEqual(len(old["checks"][0]["signature"]), 5)

    def test_questions_only_when_discriminating(self):
        tools = [dict(name="ask_user", parameters=dict(properties=dict(topic=dict(enum=["pace", "walking"]))))]
        self.assertEqual(preference_tools(tools, dict(trips={}, question_pairs={})), [])
        offered = preference_tools(tools, dict(trips={}, question_pairs={"pace": ["a", "b"]}))
        self.assertEqual(offered[0]["parameters"]["properties"]["topic"]["enum"], ["pace"])
        self.assertEqual(len(tools[0]["parameters"]["properties"]["topic"]["enum"]), 2)

    def test_first_measured_trip_can_trigger_adaptation(self):
        from src.architectures.sequential_pool import sensitive_choices
        from src.profiles_v2 import Topic
        row = self.ev.review(self.raw, self.public)
        risks = sensitive_choices(self.ev, [row], self.public, set())
        self.assertIn(Topic.PACE, risks)
        self.assertFalse(sensitive_choices(self.ev, [row], self.public, set(risks)))
        self.assertFalse(sensitive_choices(self.ev, [dict(snapshot=False)], self.public, set()))
        known = replace(self.public, walking=(30, 80), pace=((60, 120),)*2)
        self.assertNotIn(Topic.PACE, sensitive_choices(self.ev, [row], known, set()))

    def test_preserve_edit_and_verification_capacity(self):
        from types import SimpleNamespace
        from src.event_contract import adaptation_window
        rt = SimpleNamespace(limits=SimpleNamespace(llm_attempts=40, tools=70, questions=3),
                             counts=dict(llm_attempts=28, tool_attempts=53, questions=1))
        self.assertTrue(adaptation_window(rt, team=True))
        rt.counts["llm_attempts"] += 1
        self.assertFalse(adaptation_window(rt, team=True))
        self.assertTrue(adaptation_window(rt))
        rt.counts["tool_attempts"] = 68
        self.assertFalse(adaptation_window(rt))

    def test_other_verified_not_part_of_final(self):
        from src.helsinki_runs import other_verified
        result = self.ev.select([self.raw, self.raw, {}], self.public)
        self.assertFalse(other_verified(result))
        result["rejected"][0] = dict(index=1, reason="dominated", dominator=0)
        shelf = other_verified(result)
        self.assertEqual([x["index"] for x in shelf], [1])
        self.assertEqual(shelf[0]["plan"], self.raw)
        self.assertEqual(result["selected"], [0])

    def test_room_choices_are_nominated_and_confirmed(self):
        from src.architectures.simple_mas import room_choices
        rates = dict(a=dict(breakfast_included=False), b=dict(breakfast_included=None))
        stay = dict(role="stay", offers=rates)
        other = dict(role="places", offers=dict(c=dict(breakfast_included=True)))
        self.assertEqual(room_choices([stay, other], self.public), {})
        rates["b"]["breakfast_included"] = True
        self.assertEqual(room_choices([stay], self.public), {"breakfast": ["a", "b"]})
        known = replace(self.public, lodging=("breakfast included",))
        self.assertEqual(room_choices([stay], known), {})

    def test_only_disclosed_overages(self):
        from src.planning import comfort_gaps
        row = dict(facts=dict(visit_minutes=[120, 45]), walking=None, cost=30000)
        self.assertEqual(comfort_gaps(row, self.public), {})
        prefs = replace(self.public, walking=(30, 60), pace=((60, 90), (10, 70)),
                        comfortable_minor=25000)
        self.assertEqual(comfort_gaps(row, prefs), dict(visit_minutes_by_day=[30, 0], cost_minor=5000))
        self.assertEqual(comfort_gaps(dict(row, walking=41), prefs)["walking_minutes"], 11)

    def test_draft_pace_without_claiming_feasibility(self):
        from types import SimpleNamespace
        from src.architectures.single_agent_v4 import Progress
        session = SimpleNamespace(versions={"draft": self.a}, pool={},
                                  portfolio=lambda _: dict(question_pairs={}, trips={}))
        reg = SimpleNamespace(planning=session, public_profile=self.public,
                              runtime=SimpleNamespace(counts=dict(questions=0)))
        options = Progress.options(reg)
        self.assertEqual(options["question_pairs"], {"pace": ["draft"]})
        self.assertFalse(options["trips"])
        reg.runtime.counts["questions"] = 1
        self.assertFalse(Progress.options(reg)["question_pairs"])
        reg.public_profile = replace(self.public, pace=((0, 60),)*2)
        adapted = Progress.options(reg)
        self.assertEqual(adapted["draft_pace_targets"], reg.public_profile.pace)
        self.assertEqual(options["draft_visit_minutes"], adapted["draft_visit_minutes"])

    def test_rate_evidence_only_for_disclosed_features(self):
        from src.architectures.simple_mas import requested_rates
        posts = [dict(role="stay", offers=dict(a=dict(breakfast_included=False), b={}, c=dict(breakfast_included=True)))]
        self.assertEqual(requested_rates(posts, self.public), {})
        profile = replace(self.public, lodging=("breakfast included",))
        self.assertEqual([x["breakfast_included"] for x in requested_rates(posts, profile).values()],
                         [False, None, True])
        self.assertFalse(requested_rates([], profile))
