import json
import unittest
from types import SimpleNamespace

from src import event_contract as flat
from src.architectures.decisions import ArgumentIssue, StayDecision
from src.planning_memory import checkout_risk
from tests import flat_control, test_single_agent_v4 as single
from tests.test_deepseek import profile
from tests import test_search_overview as overview


class FirstDraft(unittest.TestCase):
    def test_hotel_match_only(self):
        stay = StayDecision("rate", 1)
        for kind in flat.HOTEL:
            row = dict(kind=kind, offer_id="rate", meal_type=None, booking_id=None,
                       day="2026-12-19", minutes=30, mode="walk")
            value = flat.decode_stage(dict(stops=[row]), stay)
            self.assertNotIn("offer_id", value["stops"][0])
            self.assertEqual(row["offer_id"], "rate")
            for other in (None, StayDecision("another", 1)):
                with self.assertRaises(ArgumentIssue):
                    flat.decode(row, [], other)
            with self.assertRaises(ArgumentIssue):
                flat.decode(dict(row, booking_id="fake"), [], stay)

    def test_previous_conflict_on_local_clock(self):
        overview.SearchOverviewTests.setUp(self)
        cards = {}
        for kind, ref in [("stays", "hel_stay_030"), ("food", "hel_food_005")]:
            name = "search_"+kind
            page = overview.SearchOverviewTests.page(self, kind, id=ref)
            cards[kind] = {ref: self.reg.search_view(name, page)["items"][0]}
        check = checkout_risk(self.req, dict(cards, places={}), StayDecision("hel_stay_030", 1))
        self.assertIn("12:00", check["checkout_must_finish_by"])
        self.assertIn("hel_food_005", check["blocked_even_without_travel_or_checkout_minutes"]["food"])
        raw = dict(code="time_lower_bound", keys=["meal", "out", "return"],
                   required=dict(finish_by="2026-12-20T09:30:00+00:00"))
        issue = flat.local_conflict(raw, [SimpleNamespace(kind="meal", key="meal"),
                                          SimpleNamespace(kind="check_out", key="out")], self.req)
        self.assertEqual(issue["required"]["finish_by"], "2026-12-20T11:30:00+02:00")
        self.assertEqual(issue["events_at_positions"]["2"], "check_out")
        self.assertIn("09:30", raw["required"]["finish_by"])

    def test_actor_scoped_detail_and_no_repeated_index(self):
        overview.SearchOverviewTests.setUp(self)
        for actor in ("places", "verification"):
            def read():
                return self.reg.execute("get_item", dict(id="hel_food_005"), actor, model_page=True)
            self.assertIn("price", read())
            self.assertTrue(read()["unchanged"])
        self.reg.request_version += 1
        self.assertIn("price", read())
        self.assertIn("index", overview.SearchOverviewTests.page(self, "food"))
        self.assertNotIn("index", overview.SearchOverviewTests.page(self, "food"))

    def test_complete_submission_and_dynamic_visibility(self):
        single.IntentTests.setUp(self)
        self.cfg = profile("single-v4")
        script = flat_control.replies(single.granularity("C"))
        call = script[1].output[0]
        args = json.loads(call["arguments"])
        for stop in args["program"]["stops"]:
            if stop["kind"] in flat.HOTEL:
                stop["offer_id"] = args["stay"]["offer_id"]
        call["arguments"] = json.dumps(args)
        result, _, requests = single.IntentTests.simulate(self, script)
        self.assertEqual(result["resources"]["submitted_snapshot_feasible_count"], 1)
        for request in requests[:2]:
            self.assertNotIn("inspect_pool", {t["name"] for t in request["tools"]})
        self.assertIn("inspect_pool", {t["name"] for t in requests[-1]["tools"]})

