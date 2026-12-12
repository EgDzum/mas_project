"""Authored actions exercising the shared protocol with recorded Valhalla evidence."""
import json
import unittest
from dataclasses import replace
from unittest.mock import patch

from src.contracts import read_json
from src.experiment_contract import development_config
from src.helsinki_runs import persist_helsinki_run, replay_helsinki_run
from src.llm import ScriptedClient, validate_strict_schema
from src.planning_memory import record_detail
from src.runtime import Runtime
from tests import test_sequential_pool as support
from tests.test_planning_contract import decisions, page
from tests.test_single_agent_v2 import FINISH, trace, turns


def submit(transport=None, stay=None, program=None, parent="root", scope="complete"):
    return "submit_intent", dict(parent=parent, transport=transport, stay=stay, program=program, scope=scope)


def granularity(case):
    tickets, stay, _, program, _ = decisions()
    searches = [page("transport", 6), page("transport", 75), page("stays"), page("places"), page("food")]
    variants = {
        "A": [("set_transport", dict(parent="root", transport=tickets)),
              ("set_stay", dict(parent="v1.1", stay=stay)),
              ("set_program", dict(parent="v1.2", program=program)),
              ("schedule_state", dict(version="v1.3", scope="complete"))],
        "B": [submit(tickets, stay, scope="partial"), submit(program=program, parent="v1.2")],
        "C": [submit(tickets, stay, program)],
    }
    edits = variants[case]
    return turns(searches + edits, [5] + [1]*len(edits)) + [FINISH]


class IntentTests(unittest.TestCase):
    def setUp(self):
        support.PoolTests.setUp(self)
        self.cfg = development_config("single_agent", "single_agent_v4")

    def simulate(self, answers, name="run", profile=None):
        path = self.home/name
        client = ScriptedClient(answers)
        profile = profile or self.profile
        with patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph):
            result = persist_helsinki_run(path, self.cfg, "single_agent", self.req.id, client, profile,
                                          valhalla_client=self.http)
        self.assertEqual(read_json(path/"evaluation.json"), replay_helsinki_run(path, self.cfg, profile))
        events = [json.loads(line) for line in (path/"events.jsonl").read_text(encoding="utf-8").splitlines()]
        return result, events, client.requests

    def test_frozen_profile(self):
        from tests.routing_support import ROOT
        with patch.dict("sys.modules", {"_bootstrap": type("Bootstrap", (), {"ROOT": ROOT})}):
            from scripts.run_openrouter_helsinki import check_profile, _apply_cost_cap
        from src.experiments import load_config
        config = load_config("configs/helsinki.openrouter-single-v4.toml")
        check_profile(config)
        old = load_config("configs/helsinki.openrouter-single-v3.toml")
        self.assertEqual(config["limits"], old["limits"])
        self.assertEqual(.30, _apply_cost_cap(config, "task31-test", "prior", .30)["limits"]["cost_usd"])
        with self.assertRaises(ValueError):
            _apply_cost_cap(config, "task31-test", "prior", .31)

    def test_equivalent_submissions(self):
        plans = []
        for label in "ABC":
            res, ev, req = self.simulate(granularity(label), label)
            self.assertEqual("snapshot_feasible", res["status"], res["unresolved"])
            self.assertEqual(1, res["resources"]["submitted_count"])
            self.assertEqual(3, res["resources"]["content_attempts"])
            plans.append(res["snapshot_plans"][0]["items"])
            if label != "A":
                last = [e for e in ev if e["kind"] == "tool_result" and e["name"] == "submit_intent"][-1]
                self.assertTrue(last["result"]["review"]["snapshot"])
            if label == "B":
                self.assertIn("partial_scheduled", json.dumps(req[2]))
            for tool in req[0]["tools"]:
                validate_strict_schema(tool["parameters"])
        self.assertEqual(plans[0], plans[1])
        self.assertEqual(plans[0], plans[2])

    def test_schema_parent_evidence_and_atomicity(self):
        t, s, _, program, _ = decisions()
        invalid = dict(s, rooms=True)
        queries = [submit(t, invalid), submit(t, parent="unknown"), submit(t, s, program),
                   submit(t, s, dict(program, stops=[])), submit(), submit(stay=s, scope="partial")]
        res, ev, req = self.simulate(turns([page("transport", 6), page("transport", 75), page("stays")]+queries,
                                           [3, len(queries)])+[FINISH])
        self.assertEqual(1, res["resources"]["state_publications"])
        self.assertEqual(5, res["resources"]["invalid_tool_attempts"])
        for issue in ("schema_error", "unknown_version", "unseen_food", "empty_program",
                      "no_changes", "insufficient_state"):
            self.assertIn(issue, json.dumps(req[-1]))
        self.assertFalse(next(x for x in ev if x["kind"] == "state_published")["content"]["transport"])

    def test_read_incomplete_version(self):
        ops = [page("stays"), submit(stay=decisions()[1], scope="partial"),
               ("read_state", {"version": "v1.1"})]
        res, _, req = self.simulate(turns(ops, [1, 1, 1])+[FINISH])
        self.assertEqual(0, res["resources"]["errors"])
        self.assertIn("missing_parts", json.dumps(req[-1]))

    def test_conflict_retention_and_multiple_children(self):
        t, s, _, first, second = decisions()
        bad = dict(t, return_id="hel_transport_049")
        steps = [page("transport", 48), submit(bad, s, first),
                 submit(t, program=first, parent="v1.3"), submit(t, program=second, parent="v1.3")]
        result, ev, requests = self.simulate(granularity("C")[:1]+turns(steps, [1, 1, 2])+[FINISH])
        outputs = [z["result"] for z in ev if z["kind"] == "tool_result" and z["name"] == "submit_intent"]
        self.assertEqual("activity_window_too_short", outputs[0]["diagnostic"]["code"])
        self.assertEqual(["v1.3", "v1.3"], [x["parent"] for x in outputs[1:]])
        self.assertEqual(2, result["resources"]["submitted_count"])
        self.assertIn("conflict", json.dumps(requests[-1]))

    def test_detail_cycle_and_explicit_reread(self):
        ids = ["hel_place_001", "hel_place_002", "hel_place_003"]
        steps = [("get_item", dict(id=i, view="auto")) for i in ids*2]
        steps.append(("get_item", dict(id=ids[0], view="full")))
        _, ev, req = self.simulate(turns(steps, [1]*7)+[FINISH])
        reads = [z for z in ev if z["kind"] == "detail_read"]
        self.assertEqual([True]*3+[False]*4, [z["new_facts"] for z in reads])
        self.assertEqual(3, reads[-1]["reads"])
        self.assertEqual(reads[0]["first"], reads[-1]["first"])
        self.assertNotIn("detail", json.loads(req[-2]["messages"][-1]["output"]))
        self.assertIn("detail", json.loads(req[-1]["messages"][-1]["output"]))

    def test_detail_content_and_request_version(self):
        rt = Runtime("read")
        for seq, (v, value) in enumerate([(1, "a"), (1, "b"), (1, "b"), (2, "b")], 1):
            record_detail(rt, "test", v, seq, dict(id="same", name=value), "auto")
        self.assertEqual([True, True, False, True], [x["new_facts"] for x in rt.events])
        self.assertEqual(1, rt.events[-1]["reads"])

    def test_limit_after_publication_keeps_previous_candidate(self):
        from src.runtime import LimitExceeded
        original = Runtime.planning_attempt
        def constrained(runtime, key, amount=1):
            if key == "schedule_attempts" and runtime.counts.get("candidate_publications"):
                raise LimitExceeded("schedule_attempts")
            original(runtime, key, amount)
        with patch.object(Runtime, "planning_attempt", constrained):
            res, ev, _ = self.simulate(granularity("C")[:-1]+granularity("C")[1:2])
        self.assertEqual("resource_limit", res["status"])
        self.assertEqual(2, res["resources"]["state_publications"])
        self.assertEqual(1, res["resources"]["submitted_count"])
        self.assertTrue(res["snapshot_plans"])

    def test_legacy_controls_and_no_private_input(self):
        for label in "ABC":
            res, _, req = self.simulate(trace(label), label)
            self.assertEqual("snapshot_feasible", res["status"])
            self.assertNotIn('"target"', json.dumps(req))
        profile = replace(self.profile, target=replace(self.profile.target, comfortable_minor=40000))
        baseline = self.simulate([FINISH], "base")[2]
        changed = self.simulate([FINISH], "other", profile)[2]
        def public(requests):
            data = json.loads(requests[0]["messages"][1]["content"])
            data["remaining"].pop("seconds")
            return data
        self.assertEqual(public(baseline), public(changed))

    def test_internal_cap_is_atomic(self):
        t, s, _, program, _ = decisions()
        steps = [submit(t, s, program, scope="none")]*11
        res, _, _ = self.simulate(granularity("C")[:1]+turns(steps, [11]))
        self.assertEqual("resource_limit", res["status"])
        self.assertEqual(30, res["resources"]["internal_candidates"])
        self.assertEqual(10, res["resources"]["state_publications"])
        self.assertEqual(16, res["resources"]["tool_attempts"])

    def test_unknown_routes_cannot_confirm(self):
        from src.routing.exceptions import ServerUnavailable
        with patch.object(self.http, "request", side_effect=ServerUnavailable("offline")):
            res, ev, _ = self.simulate(granularity("C"))
        self.assertFalse(res["snapshot_plans"])
        self.assertEqual("unknown", next(z["result"]["status"] for z in ev
                                        if z["kind"] == "tool_result" and z["name"] == "submit_intent"))

    def test_task30_content_conflict(self):
        # Same public choices as the archived v1.5, with no route needed to prove the conflict.
        t = dict(outbound_id="hel_transport_006", return_id="hel_transport_050")
        s = dict(offer_id="hel_stay_002", rooms=1)
        def stop(day, kind, minutes, **extra):
            return dict(day=day.isoformat(), kind=kind, minutes=minutes, mode="walk", **extra)
        a, b = self.req.start_date, self.req.end_date
        program = dict(return_mode="walk", stops=[
            stop(a, "visit", 90, offer_id="hel_place_001", booking_id=None),
            stop(a, "meal", 45, offer_id="hel_food_002", meal_type="lunch", booking_id=None),
            stop(a, "check_in", 10), stop(a, "rest", 360),
            stop(b, "visit", 75, offer_id="hel_place_006", booking_id=None),
            stop(b, "meal", 45, offer_id="hel_food_003", meal_type="breakfast", booking_id=None),
            stop(b, "check_out", 10)])
        steps = [page("transport"), page("transport", 48), page("stays"), page("places"), page("food"),
                 submit(t, s, program)]
        res, ev, _ = self.simulate(turns(steps, [5, 1])+[FINISH])
        result = next(z["result"] for z in ev if z["kind"] == "tool_result" and z["name"] == "submit_intent")
        self.assertEqual("activity_window_too_short", result["diagnostic"]["code"])
        self.assertEqual(0, res["resources"]["submitted_count"])
        from src.intent_adapter import project
        original = next(z["content"] for z in ev if z["kind"] == "state_published")
        projected = project(original)
        # Stop serialization adds optional unset fields outside the public schema.
        for saved, supplied in zip(projected["stops"], program["stops"], strict=True):
            for key in saved.keys() - supplied.keys():
                self.assertIsNone(saved.pop(key))
        self.assertEqual(dict(transport=t, stay=s, **program), projected)
