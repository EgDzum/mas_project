"""Versioned pool recovery. No provider, real recorded routing only."""
from dataclasses import replace
import gzip
import json
import unittest

from src.architectures.sequential import Evidence, apply_choice, meal_bounds
from src.contracts import read_json
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case, replay_helsinki_run
from src.intent_adapter import bind, project
from src.runtime import Runtime
from src.tools import ToolRegistry
from src.transport_coverage import check_return, cover
from tests import test_sequential_pool as support
from tests.pool_control import script
from tests.recovery_control import archive, batch, repair_script
from tests.routing_support import FIXTURES, ROOT
from tests.temporal_control import witness
from tests.test_openrouter_helsinki import runner


def ten():
    answers = script(10)
    visits, meals = [json.loads(answers[i].text)["branches"] for i in (8, 11)]
    mappings = {}
    for branch in visits:
        scope = "v1.0.activities."+branch["id"]
        old = branch["decision"]
        branch["decision"] = project(old)
        new = bind(branch["decision"], scope)
        mappings[scope] = {a["key"]: b["key"] for a, b in zip(old["stops"], new["stops"], strict=True)}
    for branch in meals:
        branch["decision"] = project(branch["decision"])
        for meal in branch["decision"]["meals"]:
            if meal["before_key"] != "return":
                meal["before_key"] = mappings[branch["parent_id"]][meal["before_key"]]
    return [answers[i] for i in (0, 1, 2, 3, 5, 6)] + [batch(*visits), answers[9], batch(*meals)]


class RecoveryTests(unittest.TestCase):
    simulate = support.PoolTests.simulate

    def setUp(self):
        support.PoolTests.setUp(self)
        self.legacy = self.config
        self.config = load_config(ROOT / "configs/helsinki.openrouter-pool-v2.toml")
        self.http.records.update(json.loads(gzip.decompress((FIXTURES/"task24_http.json.gz").read_bytes())))

    def test_instances_anchors_projection_and_versions(self):
        answers = ten()
        value = json.loads(answers[6].text)["branches"][0]["decision"]
        visits = [x for x in value["stops"] if x["kind"] == "visit"]
        visits[1]["offer_id"] = visits[0]["offer_id"]
        bound = bind(value, "v1")
        self.assertEqual(value, project(bound))
        self.assertEqual(bound, bind(value, "v1"))
        offers = {x["offer_id"]: {} for x in visits}
        parent = apply_choice(witness(), "activities", bound, offers)
        keys = [x.key for x in parent.stops]
        self.assertEqual(len(keys), len(set(keys)-{"return"}))
        food = json.loads(answers[-1].text)["branches"][0]["decision"]
        for row, anchor in zip(food["meals"], [x for x in parent.stops if x.kind == "visit"], strict=True):
            row.update(offer_id="hel_food_002", before_key=anchor.key)
        meals = bind(food, "v1.food", parent)
        self.assertEqual(food, project(meals))
        intent = apply_choice(parent, "food", meals, {"hel_food_002": {}})
        self.assertEqual(len(intent.stops), len({x.key for x in intent.stops}))
        self.assertEqual(keys, [x.key for x in intent.stops if x.kind != "meal"])
        for i, stop in enumerate(intent.stops):
            if stop.kind == "meal":
                self.assertEqual("visit", intent.stops[i+1].kind)
        other = apply_choice(witness(), "activities", bind(value, "v2"), offers)
        with self.assertRaisesRegex(ValueError, "stale"):
            bind(food, "v2.food", other)
        with self.assertRaisesRegex(ValueError, "ambiguous"):
            bind(food, "v1.food", replace(parent, stops=parent.stops*2))

    def test_coverage_deadline_missing_late_departures_unknown_hours(self):
        ds, req = load_pilot_case(self.config, self.config["scenario"])
        registry = ToolRegistry(ds.catalogs, req, Runtime("r"))
        registry.rows["transport"] = registry.rows["transport"][48:54]
        evidence = Evidence(registry)
        registry.execute("search_transport", dict(filters_json='{"direction":"return"}', limit=6, offset=0))
        evidence.collect(registry.runtime.events)
        info = cover(registry, evidence, meal_bounds(registry))
        self.assertEqual(1, info["unknown_hours"])
        self.assertFalse(info["target_window_seen"])
        self.assertEqual("observed", info["status"])
        self.assertEqual(6, len(evidence.offers["transport"]))
        early = cover(registry, evidence, meal_bounds(registry), "05:00")
        self.assertEqual("insufficient_evidence", early["status"])
        self.assertTrue(all(x["filters"]["departure_time_to"] == "05:00" for x in early["searches"]))
        tickets = ds.catalogs["transport"].items
        check_return(req, tickets[49], "09:00")
        with self.assertRaisesRegex(ValueError, "deadline"):
            check_return(req, tickets[53], "09:00")

    def test_legacy_reproduction(self):
        self.config = self.legacy
        result, flow, selection, requests = self.simulate(archive())
        self.assertEqual(9, len(requests))
        self.assertEqual(17, result["resources"]["internal_candidates"])
        self.assertEqual(0, result["resources"].get("valhalla_http_attempts", 0))
        self.assertEqual(6, sum(x.get("diagnostic", {}).get("code") == "invalid_stop"
                                for x in flow["branches"]))
        self.assertFalse(result["snapshot_plans"])

    def test_partial_pool_repeated_rejection_rollback_replay(self):
        runner.check_profile(self.config)
        result, flow, selection, requests = self.simulate(repair_script())
        self.assertEqual("snapshot_feasible", result["status"])
        self.assertEqual(1, len(selection["pool"]))
        self.assertEqual(["activities", "transport"], [x["restart"] for x in flow["repairs"]])
        self.assertEqual(["v1.0.activities.B1a", "v1.0r2.activities.day"], flow["stages"][-1]["parents"])
        self.assertEqual(1, result["resources"]["transport_returns"])
        self.assertEqual(0, result["resources"].get("question_attempts", 0))
        self.assertEqual("repeated_rejection", flow["repairs"][1]["rejected"][0]["outcome"])
        original = [row for row in flow["branches"] if row["key"].startswith("v1.0.activities.")]
        self.assertEqual(6, len(original))
        self.assertEqual(5, sum(x.get("diagnostic", {}).get("code") == "activity_window_too_short"
                                for x in original))
        for row in flow["branches"]:
            if row["outcome"] != "heuristic_width":
                self.assertEqual(row["proposal"]["decision"], project(row["converted"]))
        offers = json.loads(requests[2]["messages"][-1]["content"])["offers"]
        ids = {x["id"] for x in offers}
        self.assertTrue({"hel_transport_049", "hel_transport_078"} <= ids)
        root = self.home/"case"
        self.assertEqual(read_json(root/"evaluation.json"), replay_helsinki_run(root, self.config, self.profile))
        other = self.simulate(repair_script(), "other", replace(self.profile, allowed=()))
        self.assertEqual(requests, other[-1])

    def test_empty_pool(self):
        replies = repair_script()
        replies[6] = batch(*(x for x in json.loads(replies[6].text)["branches"] if x["id"] != "B1a"))
        replies[7] = batch()
        result, flow, _, _ = self.simulate(replies)
        self.assertFalse(flow["repairs"][0]["preserve"])
        self.assertEqual(["v1.0r2.activities.day"], flow["stages"][-1]["parents"])
        self.assertEqual("snapshot_feasible", result["status"])

    def test_resource_stop(self):
        self.config["branching"]["internal_candidates"] = 17
        result, flow, _, calls = self.simulate(repair_script())
        self.assertEqual(17, result["resources"]["internal_candidates"])
        self.assertEqual(8, len(calls))
        self.assertFalse(result["snapshot_plans"])
        self.assertEqual(1, len(flow["repairs"]))

    def test_failed_review_removes_only_that_child(self):
        from unittest.mock import patch
        from src.evaluator_v2 import EvaluatorV2
        review = EvaluatorV2.review

        def reject(self, *args, **kwargs):
            return dict(review(self, *args, **kwargs), snapshot=False, status="invalid")

        with patch.object(EvaluatorV2, "review", reject):
            result, flow, _, _ = self.simulate(repair_script())
        self.assertEqual("validation_failed", flow["branches"][-1]["outcome"])
        self.assertEqual([], flow["stages"][-1]["retained"])
        self.assertFalse(result["snapshot_plans"])

    def test_ten_preserved(self):
        result, flow, selection, requests = self.simulate(ten())
        self.assertEqual(9, len(requests))
        self.assertFalse(flow["repairs"])
        self.assertEqual(10, len(selection["pool"]))
        self.assertEqual([8, 4], selection["selected"])
        self.assertTrue(all(x["snapshot"] and not x["strict"] for x in selection["checks"]))
        self.config = self.legacy
        previous = self.simulate(script(10), "previous")
        self.assertEqual(previous[2]["pool"], selection["pool"])
