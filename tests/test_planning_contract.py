"""Explicit decisions only, with the original TASK_22 local Valhalla recordings."""
from copy import deepcopy
from dataclasses import replace
import json
import unittest
from unittest.mock import patch

from src.contracts import read_json
from src.experiment_contract import development_config
from src.helsinki_runs import persist_helsinki_run, replay_helsinki_run
from src.intent_adapter import project
from src.llm import Reply, ScriptedClient, validate_strict_schema
from src.planning import TOOLS
from tests import test_sequential_pool as support
from tests.pool_control import script
from tests.test_recovery_pool import ten
from tests.test_workflow_decisions import tool


def page(kind, offset=0):
    return "search_"+kind, dict(offset=offset, limit=6, filters_json="{}")


def decisions():
    answers = script(10)

    def decision(turn, index=0):
        return json.loads(answers[turn].text)["branches"][index]["decision"]

    def program(index):
        visits = decision(8)
        meals = decision(11, index)["meals"]
        ordered = []
        for stop in visits["stops"]:
            for meal in meals:
                if meal["before_key"] == stop["key"]:
                    meal = dict(meal, kind="meal")
                    del meal["before_key"], meal["onward_mode"]
                    ordered.append(meal)
            ordered.append(stop)
        return project(dict(stops=ordered, return_mode="walk"))

    return decision(2), decision(5), project(decision(8)), program(0), program(6)


def controls(reverse=False):
    tickets, stay, visits, first, second = decisions()
    searches = [page("transport", 6), page("transport", 75)]
    if reverse:
        steps = [page("places"), ("set_program", dict(parent="root", program=visits)),
                 ("ask_user", dict(topic="breakfast")), page("stays"),
                 ("set_stay", dict(parent="v1.1", stay=stay)), *searches,
                 ("set_transport", dict(parent="v1.2", transport=tickets))]
    else:
        steps = [*searches, ("set_transport", dict(parent="root", transport=tickets)),
                 ("ask_user", dict(topic="breakfast")), page("stays"),
                 ("set_stay", dict(parent="v1.1", stay=stay)), page("places"),
                 ("set_program", dict(parent="v1.2", program=visits))]
    return steps + [
        ("schedule_state", dict(version="v1.3", scope="partial")), page("food"),
        ("set_program", dict(parent="v1.3", program=first)),
        ("schedule_state", dict(version="v1.4", scope="complete")),
        ("review_candidate", dict(version="v1.4")), ("inspect_pool", {}),
        ("set_program", dict(parent="v1.3", program=second)),
        ("schedule_state", dict(version="v1.5", scope="complete")),
        ("read_state", dict(version="v1.4")), ("finish_search", {})]


def scripted(steps):
    return ScriptedClient([Reply(output=[tool(name, args, i)]) for i, (name, args) in enumerate(steps)])


class ContractTests(unittest.TestCase):
    def setUp(self):
        support.PoolTests.setUp(self)
        self.cfg = development_config("contract_control")

    def control(self, steps, name="run", profile=None):
        client = scripted(steps)
        path = self.home/name
        profile = profile or self.profile
        with patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph):
            result = persist_helsinki_run(path, self.cfg, "contract_control", self.req.id, client, profile,
                                          valhalla_client=self.http)
        self.assertNotEqual("error", result["status"], result["unresolved"])
        self.assertEqual(read_json(path/"evaluation.json"), replay_helsinki_run(path, self.cfg, profile))
        events = [json.loads(line) for line in (path/"events.jsonl").read_text(encoding="utf-8").splitlines()]
        return result, read_json(path/"candidates.json"), events, client.requests

    def test_orders_publication_selection_and_replay(self):
        for _, schema in TOOLS.values():
            validate_strict_schema(schema)
        normal = self.control(controls())
        other = self.control(controls(True), "early")
        for result, data, events, requests in (normal, other):
            counts = result["resources"]
            self.assertEqual("snapshot_feasible", result["status"], result["unresolved"])
            self.assertEqual(0, counts["errors"])
            self.assertEqual(5, counts["internal_candidates"])
            self.assertEqual(5, counts["state_publications"])
            self.assertEqual(2, counts["candidate_publications"])
            self.assertEqual(2, counts["submitted_count"])
            self.assertEqual(0, counts["submitted_strict_valid_count"])
            self.assertEqual(2, counts["submitted_snapshot_only_count"])
            self.assertEqual(2, counts["submitted_snapshot_feasible_count"])
            self.assertEqual(0, counts["final_strict_valid_count"])
            self.assertEqual(len(result["snapshot_plans"]), counts["final_snapshot_only_count"])
            self.assertEqual(counts["final_snapshot_only_count"], counts["final_snapshot_feasible_count"])
            self.assertEqual(1, counts["questions"])
            self.assertEqual(len(controls()), counts["tool_attempts"])
            self.assertGreater(counts["compiler_route_reuses"], 0)
            self.assertEqual(data["submitted_plans"], data["selection_v2"]["pool"])
            self.assertEqual(2, sum(z["kind"] == "tool_call" and z["name"] == "search_transport" for z in events))
            self.assertNotIn("snapshot_utility", json.dumps(requests))
            self.assertNotIn('"target"', json.dumps(requests))
        self.assertEqual(normal[1]["selection_v2"], other[1]["selection_v2"])
        self.assertEqual(read_json(self.home/"run/evaluation.json")["metrics"],
                         read_json(self.home/"early/evaluation.json")["metrics"])

    def test_conflict_reordering_and_ticket_revision(self):
        visits = decisions()[2]
        changed = deepcopy(visits)
        changed["stops"][:2] = reversed(changed["stops"][:2])
        changed["stops"][0]["mode"] = "car"
        steps = controls()[:9]+[page("transport", 48),
            ("set_transport", dict(parent="v1.3", transport=dict(decisions()[0], return_id="hel_transport_049"))),
            ("read_state", dict(version="v1.4")), ("schedule_state", dict(version="v1.4", scope="partial")),
            ("set_program", dict(parent="v1.4", program=changed)), ("read_state", dict(version="v1.5")),
            ("read_state", dict(version="v1.3")), ("finish_search", {})]
        result, _, events, _ = self.control(steps)
        reads = [z["result"] for z in events if z["kind"] == "tool_result" and z["name"] == "read_state"]
        self.assertIsNone(reads[0]["schedule"])
        self.assertIsNone(reads[1]["schedule"])
        self.assertEqual("car", reads[1]["content"]["stops"][0]["mode"])
        self.assertEqual("check_in", reads[1]["content"]["stops"][0]["kind"])
        self.assertEqual("visit", reads[2]["content"]["stops"][0]["kind"])
        self.assertEqual("partial_scheduled", reads[2]["schedule"]["status"])
        self.assertTrue(any(z["kind"] == "schedule" and z["status"] == "conflict" for z in events))
        self.assertEqual(0, result["resources"]["submitted_count"])

    def test_unknown_reference_versions_and_no_leakage(self):
        steps = [("set_stay", dict(parent="root", stay=decisions()[1])),
                 ("read_state", dict(version="v1.1")), ("read_state", dict(version="v2.1")),
                 ("schedule_state", dict(version="root", scope="complete")),
                 ("set_stay", dict(parent="root", stay=dict(decisions()[1], rooms=True))),
                 ("finish_search", {})]
        a = self.control(steps)
        b = self.control(steps, "other", replace(self.profile, allowed=()))
        self.assertEqual(a[-1], b[-1])
        self.assertEqual(5, a[0]["resources"]["errors"])
        self.assertEqual(1, a[0]["resources"]["internal_candidates"])

    def test_coverage_questions_and_limits(self):
        steps = [("extend_transport", {})]+[("ask_user", dict(topic=t)) for t in
                 ("intercity", "intercity", "breakfast", "walking", "pace")]
        result, _, events, _ = self.control(steps)
        self.assertEqual("resource_limit", result["status"])
        self.assertEqual(3, result["resources"]["questions"])
        self.assertEqual(8, result["resources"]["tool_attempts"])
        answers = [z["result"] for z in events if z["kind"]=="tool_result" and z["name"]=="ask_user"]
        self.assertEqual("unknown", answers[0]["status"])
        self.assertTrue(answers[1]["already_answered"])
        self.assertTrue(any(z["kind"]=="transport_coverage" for z in events))

    def test_batch_is_charged_per_change_and_shared_between_calls(self):
        requests = [page("stays")]+[("set_stay", dict(parent="root", stay=decisions()[1]))]*33
        client = ScriptedClient([Reply(output=[tool(n, a, i) for i, (n, a) in enumerate(requests)])])
        with patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph):
            result = persist_helsinki_run(self.home/"cap", self.cfg, "contract_control", self.req.id,
                                          client, self.profile, valhalla_client=self.http)
        self.assertEqual("resource_limit", result["status"])
        self.assertEqual(32, result["resources"]["state_publications"])
        self.assertEqual(34, result["resources"]["tool_attempts"])
        self.assertEqual(1, result["resources"]["llm_attempts"])

    def test_removal_preserves_sibling_and_exact_evidence(self):
        steps = controls()[:12]+[
            ("schedule_state", dict(version="v1.4", scope="complete")),
            ("set_program", dict(parent="v1.4", program=decisions()[2])),
            ("review_candidate", dict(version="v1.5")),
            ("read_state", dict(version="v1.5")),
            ("read_state", dict(version="v1.4")), ("finish_search", {})]
        result, data, events, _ = self.control(steps)
        self.assertEqual(1, result["resources"]["state_reuses"])
        self.assertEqual(1, result["resources"]["submitted_count"])
        self.assertEqual(["v1.4"], data["versions"][0]["workflow_state"]["submitted_versions"])
        reads = [z["result"] for z in events if z["kind"] == "tool_result" and z["name"] == "read_state"]
        self.assertIsNone(reads[0]["schedule"])
        self.assertEqual(5, len(reads[0]["content"]["stops"]))
        self.assertEqual(7, len(reads[1]["content"]["stops"]))
        self.assertTrue(reads[1]["schedule"]["route_ids"])
        self.assertTrue(any(z.get("result", {}).get("message") == "no_compiled_candidate" for z in events))

    def test_entry_is_explicit_and_versioned(self):
        self.assertEqual("single_agent_v2", development_config("single_agent")["implementation_version"])
        for arch in ("mas", "blackboard"):
            with self.assertRaises(ValueError):
                development_config(arch)
        with self.assertRaises(ValueError):
            persist_helsinki_run(self.home/"wrong", self.cfg, "single_agent", self.req.id, scripted([]), self.profile)
        self.assertFalse((self.home/"wrong").exists())
        self.config = development_config("workflow")
        result, _, selection, _ = support.PoolTests.simulate(self, ten())
        self.assertEqual(10, result["resources"]["submitted_snapshot_only_count"])
        self.assertEqual([8, 4], selection["selected"])
        _, control, _, _ = self.control(controls())
        for i, j in enumerate((0, 6)):
            self.assertEqual(control["submitted_plans"][i]["items"], selection["pool"][j]["items"])
            for field in ("signature", "cost", "quality", "strict", "snapshot"):
                self.assertEqual(control["selection_v2"]["checks"][i][field], selection["checks"][j][field])
        self.assertEqual(read_json(self.home/"case/evaluation.json"),
                         replay_helsinki_run(self.home/"case", self.config, self.profile))
        with self.assertRaises(ValueError):
            replay_helsinki_run(self.home/"case", self.cfg, self.profile)
