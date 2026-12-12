"""Protocol controls with explicit authored replies and exact recorded city routes."""
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from src.architectures.single_agent_v2 import ALLOWED
from src.contracts import read_json
from src.experiment_contract import development_config
from src.experiments import load_config
from src.helsinki_runs import persist_helsinki_run, replay_helsinki_run
from src.llm import Reply, ScriptedClient, validate_strict_schema
from src.routing.exceptions import ServerUnavailable
from tests import test_sequential_pool as support
from tests.routing_support import ROOT
from tests.test_openrouter_helsinki import runner
from tests.test_planning_contract import controls, decisions, page, tool


def turns(steps, sizes):
    replies = []
    pos = 0
    for size in sizes:
        replies.append(Reply(output=[tool(n, a, i) for i, (n, a) in
                                     enumerate(steps[pos:pos+size], pos)]))
        pos += size
    assert pos == len(steps)
    return replies


def trace(label):
    normal = controls()
    if label == "A":
        return turns(normal, [2, 1, 2, 1, 1, 1, 2, 1, 1, 2, 1, 1, 1, 1])
    if label == "B":
        early = controls(True)
        early[4:8] = [early[5], early[6], ("set_transport", dict(parent="v1.1", transport=decisions()[0])),
                      ("set_stay", dict(parent="v1.2", stay=decisions()[1]))]
        return turns(early, [1, 1, 4, 1, 1, 2, 1, 1, 2, 1, 1, 1, 1])
    assert label == "C"
    steps = normal[:2]+[page("transport", 48),
                         ("set_transport", dict(parent="root", transport=dict(decisions()[0], return_id="hel_transport_049")))]
    steps += normal[3:9]+[("set_transport", dict(parent="v1.3", transport=decisions()[0])), page("food"),
                          ("set_program", dict(parent="v1.4", program=decisions()[3])),
                          ("schedule_state", dict(version="v1.5", scope="complete")),
                          ("inspect_pool", {}), ("finish_search", {})]
    return turns(steps, [3, 1, 2, 1, 1, 1, 1, 2, 1, 1, 1, 1])


FINISH = Reply(output=[tool("finish_search", {})])


class SingleV2Tests(unittest.TestCase):
    def setUp(self):
        support.PoolTests.setUp(self)
        self.cfg = development_config("single_agent")

    def simulate(self, answers, name="run", profile=None):
        path = self.home/name
        client = ScriptedClient(answers)
        profile = profile or self.profile
        with patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph):
            result = persist_helsinki_run(path, self.cfg, "single_agent", self.req.id, client, profile,
                                          valhalla_client=self.http)
        manifest = read_json(path/"manifest.json")
        self.assertEqual("single_agent_v2", manifest["implementation_version"])
        self.assertEqual("planning_v1", manifest["experiment_contract"])
        self.assertEqual(read_json(path/"evaluation.json"), replay_helsinki_run(path, self.cfg, profile))
        events = [json.loads(line) for line in (path/"events.jsonl").read_text(encoding="utf-8").splitlines()]
        return result, read_json(path/"candidates.json"), events, client.requests

    def test_orders_and_pool(self):
        for label in "AB":
            result, data, events, requests = self.simulate(trace(label), label)
            self.assertEqual("snapshot_feasible", result["status"], result["unresolved"])
            self.assertEqual(0, result["resources"]["errors"])
            self.assertEqual(18, result["resources"]["tool_attempts"])
            self.assertEqual(18, result["resources"]["tools"])
            self.assertEqual(len(trace(label)), len(requests))
            self.assertEqual(2, result["resources"]["submitted_snapshot_only_count"])
            self.assertEqual([1], data["selection_v2"]["selected"])
            self.assertEqual(2, len(data["submitted_plans"]))
            self.assertEqual({"single_agent"}, {z["actor"] for z in events if z["kind"] == "llm_response"})
            changes = [z["operation"] for z in events if z["kind"] == "state_published"]
            self.assertEqual("set_transport" if label == "A" else "set_program", changes[0])
            self.assertEqual(ALLOWED, {z["name"] for z in requests[0]["tools"]})
            self.assertNotIn("snapshot_utility", json.dumps(requests))
            self.assertNotIn('"target"', json.dumps(requests))
            self.assertIn("breakfast", json.loads(requests[-1]["messages"][1]["content"])["answers"])
            self.assertLessEqual(max(len(req["messages"]) for req in requests), 10)
        self.assertEqual(read_json(self.home/"A/candidates.json")["selection_v2"], data["selection_v2"])

    def test_conflict_repair(self):
        result, data, events, requests = self.simulate(trace("C"))
        self.assertEqual(1, result["resources"]["submitted_snapshot_only_count"])
        self.assertEqual(["conflict", "scheduled"], [z["state"]["status"] for z in events
                                                     if z["kind"] == "state_calculated"])
        self.assertEqual(["hel_transport_049", "hel_transport_076"],
                         [z["content"]["transport"]["return_id"] for z in events
                          if z["kind"] == "state_published" and z["operation"] == "set_transport"])
        self.assertIn("activity_window_too_short", json.dumps(requests))

    def test_partial_reorder_unseen_bad_json_and_finish(self):
        visits = decisions()[2]
        visits["stops"][:2] = reversed(visits["stops"][:2])
        bad = dict(tool("set_program", {}), arguments="{")
        actions = [("set_stay", dict(parent="root", stay=decisions()[1])),
                   ("read_state", dict(version="v1.404")), page("places"),
                   ("set_program", dict(parent="root", program=visits)),
                   ("finish_search", {}), page("food")]
        replies = turns(actions, [3, 1, 2])
        replies[0].output.insert(0, bad)
        result, data, events, requests = self.simulate(replies)
        self.assertEqual(3, result["resources"]["invalid_tool_attempts"])
        self.assertEqual(0, result["resources"]["submitted_count"])
        self.assertIn("invalid_json", json.dumps(requests))
        self.assertIn("unknown_version", json.dumps(requests))
        self.assertIn("unseen_stays", json.dumps(requests))
        self.assertFalse(any(z.get("name") == "search_food" for z in events))
        self.assertEqual("check_in", next(z for z in events if z["kind"] == "state_published")
                         ["content"]["stops"][0]["kind"])

    def test_protocol_and_no_hidden_input(self):
        text = Reply(text="Done. Here is my trip.")
        result, _, _, requests = self.simulate([text, FINISH])
        self.assertEqual(2, len(requests))
        self.assertFalse(result["snapshot_plans"])
        changed = replace(self.profile, target=replace(self.profile.target, comfortable_minor=40000))
        _, _, _, other = self.simulate([text, FINISH], "other", changed)
        for group in (requests, other):
            for req in group:
                msg = req["messages"][1]
                parsed = json.loads(msg["content"])
                parsed["remaining"].pop("seconds")
                msg["content"] = json.dumps(parsed)
        self.assertEqual(requests, other)
        failed = self.simulate([text, text], "silent")[0]
        self.assertEqual(["missing_tool_call"], failed["unresolved"])
        self.assertEqual("error", failed["status"])
        repeated = self.simulate(turns([page("food")]*3, [1, 1, 1]), "loop")[0]
        self.assertEqual(["repeated_batch"], repeated["unresolved"])

    def test_global_limits_and_preserved_evidence(self):
        answers = trace("A")[:-1]
        answers += turns([("read_state", {"version": "v1.4"})]*30, [30])
        result, data, _, _ = self.simulate(answers)
        self.assertEqual("resource_limit", result["status"])
        self.assertEqual(45, result["resources"]["tool_attempts"])
        self.assertEqual(2, len(data["submitted_plans"]))
        steps = [("ask_user", {"topic": t}) for t in ("intercity", "intercity", "breakfast", "walking", "pace")]
        result = self.simulate(turns(steps, [5]), "questions")[0]
        self.assertEqual(3, result["resources"]["questions"])
        self.assertEqual("resource_limit", result["status"])

    def test_duplicate_and_missing_route(self):
        steps = controls()[:14]+[("set_program", dict(parent="v1.3", program=decisions()[3])),
                                ("schedule_state", dict(version="v1.5", scope="complete")), ("finish_search", {})]
        result, data, _, _ = self.simulate(turns(steps, [14, 1, 1, 1]))
        self.assertEqual(2, result["resources"]["submitted_count"])
        self.assertEqual(1, len(result["snapshot_plans"]))
        self.assertEqual("duplicate", data["rejected"][0]["reason"])
        with patch.object(self.http, "request", side_effect=ServerUnavailable("unavailable")):
            failed, _, events, _ = self.simulate(trace("A"), "unknown")
        self.assertFalse(failed["snapshot_plans"])
        self.assertTrue(any(z["kind"] == "schedule" and z["status"] == "unknown" for z in events))

    def test_runner_and_schemas(self):
        cfg = load_config(ROOT/"configs/helsinki.openrouter-single-v2.toml")
        self.assertEqual(self.cfg, cfg)
        runner.check_profile(cfg)
        self.assertEqual(cfg, runner._apply_cost_cap(cfg, "unique", "earlier", .30))
        with self.assertRaises(ValueError):
            runner._apply_cost_cap(cfg, "unique", None, .30)
        with self.assertRaises(ValueError):
            runner.check_profile(dict(cfg, architecture="workflow"))
        for definition in self.simulate([FINISH])[3][0]["tools"]:
            validate_strict_schema(definition["parameters"])

    def test_missing_fare_evidence_and_unknown_answer_are_retained(self):
        steps = [("ask_user", {"topic": "intercity"}),
                 ("calculate_transport_fare", {"route_ids": ["route_"+"0"*64]}),
                 ("inspect_pool", {}), ("finish_search", {})]
        result, _, events, requests = self.simulate(turns(steps, [2, 1, 1]))
        self.assertFalse(result["snapshot_plans"])
        fare = next(z["result"] for z in events if z["kind"] == "tool_result"
                    and z["name"] == "calculate_transport_fare")
        self.assertIn("error", fare)
        self.assertEqual("unknown", json.loads(requests[-1]["messages"][1]["content"])["answers"]["intercity"])
        self.assertEqual(0, result["resources"]["valhalla_http_attempts"])
