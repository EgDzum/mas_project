"""Development only. All successful route responses are local Valhalla recordings."""
from copy import deepcopy
from dataclasses import replace
from datetime import timedelta
import json
import unittest
from unittest.mock import patch

from src.architectures.common import public_task
from src.contracts import jsonable, read_json
from src.evaluator_v2 import EvaluatorV2, distance, dominates, duplicate, Parameters
from src.helsinki_runs import persist_helsinki_run, replay_helsinki_run
from src.llm import ScriptedClient
from src.profiles_v2 import (AtomicSimulator, History, PrivateProfile, PublicProfile, Topic,
                             discrimination, parse_private, tokens)
from src.runtime import Runtime, LimitExceeded
from src.schemas import parse_plan
from src.temporal import ScheduleQuality
from src.tools import ToolRegistry
from src.utility_v2 import (ZERO, ONE, UNKNOWN, combine, score, saturation, pace_score, substantive_events)
from tests import test_sequential as support
from tests.routing_support import FIXTURES, ROOT
from tests.sequential_control import replies
from tests.temporal_control import witness


def target(**changes):
    return replace(PublicProfile(themes=("museum",), cuisines=("Finnish",), formats=("cafe",),
                                 lodging=("breakfast included",), pace=((0, 120),)*2, walking=(45, 90),
                                 comfortable_minor=45000, city_modes=("walk",)), **changes)


def profile(**changes):
    return PrivateProfile(PublicProfile(), target(**changes), (Topic.CUISINE, Topic.MODE))


class ProfileTests(unittest.TestCase):
    def test_denominators(self):
        from src.reporting import aggregate_v2
        ok = dict(version=profile().version, metrics={"SnapshotSuccess@10": True})
        refusal = dict(ok, rows=[], status="no_feasible_plan")
        report = aggregate_v2({"a": "feasible", "b": "feasible", "c": "conflict"},
                              {("a", 1): ok, ("c", 1): refusal}, verified_refusals={("c", 1)})
        first = report["first"]
        self.assertFalse(report["reaches_80"])
        self.assertEqual(.5, first["metrics"]["SnapshotSuccess@10"])
        self.assertEqual((1, 1/3, 2/3), (first["refusal_rate"], first["all_plan_success"], first["all_correct"]))
        self.assertEqual(7, report["all_repeats"]["missing"])

    def test_a_c_d_g_h(self):
        for v in (0, 1):
            values = dict.fromkeys("CFHPEGM", (v, v))
            self.assertEqual(v, combine(values, (1, 0, 0, 0, 0, 0, 0))["lower"])
        values["H"] = UNKNOWN
        u = combine(values, (.6, 0, .4, 0, 0, 0, 0))
        self.assertEqual((.6, 1., .4, .4), (u["lower"], u["upper"], u["width"], u["unknown_mass"]))
        self.assertEqual(ONE, saturation(30000, 45000, 60000))
        self.assertEqual(ONE, saturation(45000, 45000, 60000))
        self.assertEqual(ZERO, saturation(60000, 45000, 60000))
        self.assertEqual([0, .5, 1, 1, .5, 0], [pace_score(x, 60, 120)[0] for x in (0, 30, 60, 120, 180, 240)])
        self.assertEqual(ONE, pace_score(0, 0, 120))
        self.assertEqual(("cafe", "museum", "museum shop"), tokens(" Cafés ; museums|Museum   shop"))

    def test_j_consent_and_versions(self):
        h = History(False, ("topics", "visits"), ("secretPlace",), ("secretTheme",), ("secretPlace",))
        self.assertEqual(History(), h)
        self.assertNotIn("secret", json.dumps(jsonable(h)))
        self.assertEqual(profile(), parse_private(jsonable(profile())))
        with self.assertRaises(ValueError):
            parse_private(dict(weights={"pace": 1}))
        with self.assertRaises(ValueError):
            target(weights=(-1, 1, 1, 1, 1, 1, 1))

    def test_s_t_u_v(self):
        self.assertTrue(dominates(dict(cost=(-1, -1), content=(.6, .8)), dict(cost=(-2, -2), content=(.4, .6))))
        self.assertFalse(dominates(dict(content=(.4, .8)), dict(content=(.5, .6))))
        self.assertFalse(dominates(dict(content=(1, 1)), dict(content=(1, 1))))
        a = dict(signature=((), (), (), ((1, "lunch", "a"), (2, "lunch", "b")), ()),
                 objectives=dict(cost=(-40000, -40000), content=(.5, .5)), housing=ONE, cost=40000, walking=5)
        b = dict(a, signature=((), (), (), ((1, "lunch", "a"), (2, "lunch", "c")), ()))
        self.assertAlmostEqual(.1, distance(a["signature"], b["signature"]))
        self.assertTrue(duplicate(a, b, 60000, Parameters()))
        b.update(cost=45000, objectives=dict(cost=(-45000, -45000), content=(.8, .8)))
        self.assertFalse(duplicate(a, b, 60000, Parameters()))

    def test_discrimination(self):
        self.assertEqual(0, discrimination([[1, 1], [1, 1]]))
        self.assertEqual(.5, discrimination([[1, 0], [0, 1]]))


class FrozenTests(unittest.TestCase):
    setUpClass = classmethod(support.SequentialTests.setUpClass.__func__)
    setUp = support.SequentialTests.setUp
    scheduler = support.SequentialTests.scheduler

    def control(self):
        self.runtime.schedule_quality = ScheduleQuality()
        self.http.records.update(read_json(FIXTURES / "task21_http.json"))
        self.ev = EvaluatorV2(self.ds.catalogs, self.req, self.proof)
        self.calc = self.scheduler()
        return self.calc.schedule(witness(), complete=True).candidate.payload

    def test_b_c_d_e_f_i_j_k(self):
        plan = self.control()
        private = profile(lodging=("sauna",), weights=(7, 0, 3, 0, 0, 0, 0))
        report = self.ev.evaluate([plan], private)
        row = report["rows"][0]
        self.assertEqual(3, row["strict_check"]["exit_code"])
        self.assertEqual("snapshot_feasible", row["status"])
        self.assertFalse(report["metrics"]["StrictFeasible@10"])
        self.assertTrue(report["metrics"]["SnapshotSuccess@10"])
        self.assertEqual(.7, report["metrics"]["SnapshotUtility@10"])
        self.assertEqual(1., report["metrics"]["SnapshotUtilityUpper@10"])
        f = row["facts"]
        def parts(**kwargs):
            return score(f, self.req, target(**kwargs), 44900)["components"]
        self.assertEqual(ONE, parts()["C"])
        self.assertEqual(ZERO, parts(themes=("museum shop",))["C"])
        self.assertEqual(ONE, parts()["M"])
        self.assertEqual(ZERO, parts(city_modes=("auto",))["M"])
        self.assertEqual(ONE, parts()["F"])
        self.assertEqual((.5, .5), parts(cuisines=("Burgers",))["F"])
        self.assertEqual((.75, .75), parts(pace=((120, 180),)*2)["P"])
        self.assertEqual(ONE, parts(pace=((0, 90),)*2)["P"])
        h = History(True, ("visits", "topics"), ("hel_place_001",), ("museum",), ())
        self.assertEqual(ONE, parts(themes=(), history=h)["C"])
        self.assertEqual(ZERO, parts(history=replace(h, avoid_repeat=h.visited))["C"])
        self.assertEqual(ONE, parts(history=History(False, ("visits",), h.visited, (), h.visited))["C"])
        self.assertEqual((.5, .5), parts(themes=("architecture", "museum"))["C"])
        parsed = parse_plan(plan)
        i = next(i for i, e in enumerate(parsed.items) if e.type == "visit")
        visit = parsed.items[i]
        mid = visit.start_at+timedelta(minutes=30)
        split = replace(parsed, items=parsed.items[:i]+[replace(visit, end_at=mid),
                        replace(visit, start_at=mid, id="other")]+parsed.items[i+1:])
        self.assertEqual(parsed.items, substantive_events(split))

    def test_l_m_n_o_p_q(self):
        plan = self.control()
        p = profile()
        bad = deepcopy(plan)
        next(e for e in bad["items"] if e["type"] == "transfer")["reference_id"] = "route_"+"0"*64
        copy = dict(plan, id="other")
        other = self.scheduler()
        other.quality = None
        earlier = other.schedule(witness(), complete=True).candidate.payload
        self.assertNotEqual(plan["items"], earlier["items"])
        selection = self.ev.select([plan, copy, earlier], p.public, 10)
        self.assertEqual(1, len(selection["final"]))
        self.assertEqual(2, len(selection["rejected"]))
        self.assertEqual(1, self.ev.evaluate([plan, plan], p, limit=1)["overflow"])
        self.assertFalse(self.ev.evaluate([], p)["metrics"]["SnapshotFeasible@10"])
        self.assertFalse(self.ev.evaluate([plan], p, status="resource_limit")["metrics"]["SnapshotSuccess@10"])
        m = self.ev.evaluate([bad]*5+[plan, plan], p)["metrics"]
        self.assertFalse(m["SnapshotFeasible@1"])
        self.assertFalse(m["SnapshotFeasible@5"])
        self.assertTrue(m["SnapshotFeasible@10"])
        self.assertEqual(1, m["SnapshotDistinct@10"])
        self.assertEqual(.5, m["SnapshotDuplicateFraction@10"])
        self.assertIsNone(m["SnapshotDiversity@10"])

    def test_r_s_two_hotels(self):
        f6 = self.control()
        city = replace(witness(), stay=replace(witness().stay, offer_id="hel_stay_133"))
        citybox = self.calc.schedule(city, complete=True).candidate.payload
        for field, scores in [("breakfast_included", [1, 0]), ("free_cancellation", [0, 1])]:
            p = profile(lodging=(field,), weights=(0, 0, 1, 0, 0, 0, 0))
            report = self.ev.evaluate([f6, citybox], p)
            self.assertEqual(scores, [r["snapshot_utility"]["lower"] for r in report["rows"]])
            self.assertEqual(2, report["metrics"]["SnapshotDistinct@10"])
        self.assertEqual([1], self.ev.select([f6, citybox], PublicProfile())["selected"])
        self.assertEqual(2, len(self.ev.select([f6, citybox], PublicProfile(lodging=("breakfast included",)))["frontier"]))

    def test_w_x_y_z(self):
        a, b = profile(), profile(cuisines=("Burgers",))
        regs = [ToolRegistry(self.ds.catalogs, self.req, Runtime("same"), AtomicSimulator(p),
                             **self.options) for p in (a, b)]
        self.assertEqual(public_task(regs[0]), public_task(regs[1]))
        self.assertEqual(regs[0].definitions, regs[1].definitions)
        for reg, expected in zip(regs, ("finnish", "burgers")):
            def ask(topic):
                return reg.execute("ask_user", {"topic": topic})
            self.assertIn("error", reg.execute("ask_user", {"topic": "cuisine", "text": "Hotel?"}))
            self.assertEqual(expected, ask("cuisine")["answer"])
            self.assertTrue(ask("cuisine")["already_answered"])
            self.assertEqual("unknown", ask("pace")["status"])
            self.assertTrue(ask("pace")["already_answered"])
            ask("city_mode")
            with self.assertRaises(LimitExceeded):
                ask("format")
            self.assertEqual((3, 7), (reg.runtime.counts["questions"], reg.runtime.counts["question_attempts"]))
        self.assertEqual("finnish", a.target.cuisines[0])
        self.assertEqual("burgers", b.target.cuisines[0])

    def test_w_aa_sealed(self):
        results = []
        for i, private in enumerate((profile(), profile(cuisines=("Burgers",)))):
            root = self.home/str(i)
            client = ScriptedClient(replies())
            with patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph):
                result = persist_helsinki_run(root, self.cfg, "workflow", self.req.id, client, private,
                                               valhalla_client=self.http)
            self.assertEqual("snapshot_feasible", result["status"])
            replay = replay_helsinki_run(root, self.cfg, private)
            self.assertEqual(read_json(root/"evaluation.json"), replay)
            self.assertEqual(replay, replay_helsinki_run(root, self.cfg, jsonable(private)))
            details = read_json(root/"candidates.json")
            results.append((client.requests, details["selection_v2"], details["versions"][0]["workflow_state"],
                            read_json(root/"route_index.json"), replay["metrics"]["SnapshotUtility@10"]))
        self.assertEqual(results[0][:-1], results[1][:-1])
        self.assertNotEqual(results[0][-1], results[1][-1])

    def test_ab_archive(self):
        roots = sorted((ROOT/self.cfg["runs_dir"]).glob("*/full"))
        if not roots:
            self.skipTest("No local archives")
        for root in roots:
            if "evaluator_version" not in read_json(root/"manifest.json"):
                self.assertEqual(read_json(root/"evaluation.json"), replay_helsinki_run(root, self.cfg))
