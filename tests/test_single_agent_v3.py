"""Protocol controls with public searches and previously recorded exact route evidence."""
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from src.contracts import read_json
from src.experiment_contract import development_config
from src.experiments import load_config
from src.helsinki_runs import persist_helsinki_run, replay_helsinki_run
from src.llm import ScriptedClient
from tests import test_sequential_pool as support
from tests.routing_support import ROOT
from tests.test_openrouter_helsinki import runner
from tests.test_planning_contract import page
from tests.test_single_agent_v2 import FINISH, trace, turns


def memory(request):
    return json.loads(request["messages"][1]["content"])


def search(kind, **filters):
    return "search_"+kind, dict(offset=0, limit=6, filters_json=json.dumps(filters))


class ProgressTests(unittest.TestCase):
    def setUp(self):
        support.PoolTests.setUp(self)
        self.cfg = development_config("single_agent", "single_agent_v3")

    def simulate(self, answers, name="run", profile=None):
        path = self.home/name
        client = ScriptedClient(answers)
        profile = profile or self.profile
        with patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph):
            result = persist_helsinki_run(path, self.cfg, "single_agent", self.req.id, client, profile,
                                          valhalla_client=self.http)
        self.assertEqual(read_json(path/"evaluation.json"), replay_helsinki_run(path, self.cfg, profile))
        self.assertEqual("single_agent_v3", read_json(path/"manifest.json")["implementation_version"])
        self.assertEqual(0, result["resources"]["errors"], result["unresolved"])
        return result, client.requests

    def test_persistent_public_facts_and_windows(self):
        steps = [search("transport", direction=d) for d in ("outbound", "return")]
        steps += [page("stays"), page("food"), search("places", tag="museum"),
                  search("places", tag="architecture"), search("places", category="museum; art; painting"),
                  ("inspect_pool", {})]
        _, requests = self.simulate(turns(steps, [4, 3, 1])+[FINISH])
        data = memory(requests[-1])
        tables = data["facts"]
        self.assertEqual(37, sum(len(t["rows"]) for t in tables.values()))
        for kind, table in tables.items():
            for ref, row in table["rows"].items():
                card = dict(zip(table["columns"], row, strict=True))
                card.update(table["shared"].get(card.get("direction", "all"), {}))
                self.assertTrue(card["seq"] and card["price"])
                if kind in {"places", "food"}:
                    self.assertEqual(ref, card["location_id"])
                    self.assertEqual(2, len(card["opening_hours"]))
                    self.assertGreater(card["duration_minutes"], 0)
                elif kind == "transport":
                    self.assertTrue(all(card[k] for k in ("departure_at", "arrival_at", "from_id", "to_id")))
                else:
                    self.assertTrue(card["location_id"] and card["room_capacity_adults"])
                    self.assertIn("breakfast_included", card)
        cover = data["coverage"]
        self.assertEqual(6, cover["return"]["count"])
        self.assertTrue(cover["observed_only"]["food"]["possible_conflict"])
        self.assertTrue(cover["unread_next_by_seq"])
        self.assertEqual(6, data["searches"]["rows"][0][8])
        self.assertFalse(data["versions"])

    def test_search_diagnostics_and_intentional_detail(self):
        empty = search("places", category="museum")
        steps = [page("food"), empty, ("get_item", dict(id="hel_food_001")),
                 search("food", city="Helsinki"), page("food"), empty]
        result, requests = self.simulate(turns(steps, [2, 1, 1, 2])+[FINISH])
        self.assertIn("detail", json.loads(requests[2]["messages"][-1]["output"]))
        rows = memory(requests[-1])["searches"]["rows"]
        self.assertEqual(rows[0][0], rows[2][-1]["same_ids_as"])
        self.assertTrue(rows[2][-1]["no_new_ids"])
        self.assertEqual(rows[0][0], rows[3][-1]["repeat_of"])
        self.assertEqual(rows[1][0], rows[4][-1]["repeat_of"])
        self.assertTrue(rows[4][-1]["empty"])
        self.assertEqual(2, result["resources"]["page_hits"])

    def test_independent_roots_and_inheritance(self):
        ticket = dict(outbound_id="hel_transport_004", return_id="hel_transport_050")
        stay = dict(offer_id="hel_stay_002", rooms=1)
        steps = [page("transport"), page("transport", 48), page("stays"),
                 ("set_transport", dict(parent="root", transport=ticket)),
                 ("set_stay", dict(parent="root", stay=stay)),
                 ("set_transport", dict(parent="v1.2", transport=ticket))]
        _, req = self.simulate(turns(steps, [3, 2, 1])+[FINISH])
        data = memory(req[-1])
        self.assertEqual(["v1.1", "v1.2"], data["independent_root_children_not_merged"])
        versions = data["versions"]
        self.assertFalse(versions["v1.2"]["transport"])
        self.assertFalse(versions["v1.1"]["stay"])
        self.assertTrue(versions["v1.3"]["transport"] and versions["v1.3"]["stay"])
        self.assertIn("program", versions["v1.3"]["missing"])

    def test_batch_refusal_and_last_slot(self):
        read = ("inspect_pool", {})
        step = ("get_item", {"id": "hel_place_001"})
        replies = turns([read]*38+[step]*10+[read]*5, [38, 10, 5])
        result, req = self.simulate(replies+[FINISH])
        messages = req[2]["messages"]
        self.assertEqual([x["call_id"] for x in messages[2:12]], [x["call_id"] for x in messages[12:]])
        for msg in messages[12:]:
            response = json.loads(msg["output"])
            self.assertEqual(0, response["executed"])
            self.assertEqual(6, response["tools_left"])
        self.assertFalse(memory(req[2])["facts"])
        self.assertEqual(1, memory(req[-1])["remaining"]["tools"])
        self.assertEqual(45, result["resources"]["tool_attempts"])
        self.assertEqual(44, result["resources"]["tools"])
        self.assertEqual(10, result["resources"]["batch_rejected_calls"])
        self.assertEqual("finish_search", result["explanation"])

    def test_nested_budget(self):
        steps = [("inspect_pool", {})]*43+[("extend_transport", {})]
        result, req = self.simulate(turns(steps, [43, 1])+[FINISH])
        self.assertEqual(3, json.loads(req[-1]["messages"][-1]["output"])["maximum_attempts"])
        self.assertFalse(memory(req[-1])["searches"]["rows"])
        self.assertEqual(45, result["resources"]["tool_attempts"])

    def test_explicit_extension_records_nested_searches(self):
        steps = [("extend_transport", {})]
        result, req = self.simulate(turns(steps, [1])+[FINISH])
        rows = memory(req[-1])["searches"]["rows"]
        self.assertTrue(rows)
        self.assertTrue(all(row[1] == "search_transport" for row in rows))
        self.assertEqual(len(rows)+2, result["resources"]["tool_attempts"])

    def test_candidate_retained_at_limit(self):
        replies = trace("A")[:-1]+turns([("read_state", dict(version="v1.4"))]*28, [28])
        result, _ = self.simulate(replies)
        self.assertEqual("resource_limit", result["status"])
        self.assertEqual(2, result["resources"]["submitted_snapshot_only_count"])

    def test_three_routes_through_public_loop(self):
        for label in "ABC":
            result, req = self.simulate(trace(label), label)
            self.assertEqual("snapshot_feasible", result["status"])
            self.assertEqual(1 if label == "C" else 2, result["resources"]["submitted_count"])
            self.assertEqual(20, len(req[0]["tools"]))
            data = memory(req[-1])
            versions = data["versions"]
            self.assertEqual(label == "B", versions["v1.1"]["program"])
            self.assertEqual(2, len(versions["v1.5"]["meal_days"]))
            if label == "C":
                self.assertEqual("activity_window_too_short", versions["v1.3"]["issue"])
            else:
                details = json.loads(req[-1]["messages"][-1]["output"])
                legs = [t["route_id"] for t in details["schedule"]["events"] if t["kind"] == "transfer"]
                self.assertTrue(legs and all(legs))

    def test_profile_and_private_boundary(self):
        runner.check_profile(self.cfg)
        self.assertEqual(self.cfg, load_config(ROOT/"configs/helsinki.openrouter-single-v3.toml"))
        with self.assertRaises(ValueError):
            development_config("workflow", "single_agent_v3")
        changed = replace(self.profile, target=replace(self.profile.target, comfortable_minor=40000))
        answers = turns([page("food")], [1])+[FINISH]
        a = self.simulate(answers)[1]
        b = self.simulate(answers, "changed", changed)[1]
        for x, y in zip(a, b, strict=True):
            left, right = memory(x), memory(y)
            for view in (left, right):
                view["remaining"].pop("seconds")
                self.assertNotIn("target", view)
            self.assertEqual(left, right)
