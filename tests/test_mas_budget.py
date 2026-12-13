"""Budget isolation, live-trace reproduction and authored recovery on recorded routes."""
import json
import unittest

from src.architectures.mas_budget import Assignment, LIMITS, coordinator_guard
from src.experiments import load_config
from src.runtime import Runtime
from tests import test_simple_mas as support
from tests.routing_support import ROOT
from tests.test_planning_contract import page, decisions
from tests.test_simple_mas import delegate, proposal, script


def profile():
    return load_config(ROOT/"configs/helsinki.openrouter-mas-v2-gpt54-27k.toml")


class AssignmentTests(unittest.TestCase):
    simulate = support.TeamTests.simulate

    def setUp(self):
        support.TeamTests.setUp(self)
        self.old = self.cfg
        self.cfg = profile()

    def test_profile_and_caps(self):
        self.assertEqual(self.cfg, dict(self.old, implementation_version="simple_mas_v2"))
        runner = support.wire.runner
        runner.check_profile(self.cfg)
        runner._apply_cost_cap(self.cfg, runner.MAS54_V2, runner.PROBE54, .60)
        with self.assertRaises(ValueError):
            runner._apply_cost_cap(self.cfg, runner.MAS54, runner.PROBE54, .60)
        for role, expected in dict(transport=(8, 4), stay=(6, 3), places=(8, 4),
                                   logistics=(8, 5), verification=(5, 3)).items():
            rt = Runtime("cap")
            cap = Assignment(role, rt)
            self.assertEqual((cap.granted.tools, cap.granted.llm_calls), expected)
            rt.counts.update(tool_attempts=expected[0]-1)
            self.assertTrue(cap.context()["return_only"])
            self.assertTrue(cap.permits("return_proposal"))
            self.assertFalse(cap.permits("get_item"))

    def test_all_roles_fit(self):
        for rev in (True, False):
            result, events, _ = self.simulate(script(rev), str(rev))
            self.assertEqual(result["status"], "snapshot_feasible")
            self.assertEqual(result["resources"]["local_stops"], 0)
            ends = [e for e in events if e["kind"] == "assignment_end"]
            self.assertEqual(len(ends), 5)
            for e in ends:
                for key in ("tools", "llm_calls"):
                    self.assertLessEqual(e["used"][key], e["granted"][key])

    def test_full_allowances_fit_together(self):
        a = script()
        read = ("read_state", {"version": "v1.3"})
        actions = [a[0], a[1], [page("transport", 6)]*3, [page("transport", 6)]*2, a[2],
                   a[3], [page("stays")]*4, a[4], a[5], [page("food")]*3, [page("food")]*2,
                   a[6], a[7], a[8], [read]*2, [read]*2, [read]*2, a[9],
                   a[10], a[11], [read]*3, a[12], a[13], a[14]]
        result, events, _ = self.simulate(actions)
        self.assertEqual(result["status"], "snapshot_feasible")
        for key, n in dict(tools=42, llm_attempts=24, errors=0, verified_versions=1).items():
            self.assertEqual(result["resources"][key], n, key)
        ends = [e for e in events if e["kind"] == "assignment_end"]
        self.assertEqual(len(ends), 5)
        for e in ends:
            self.assertEqual(e["used"], e["granted"])

    def test_coordinator_batch_respects_reserve(self):
        actions = script()
        actions[10][:0] = [("inspect_pool", {})]*30
        result, events, _ = self.simulate(actions)
        self.assertEqual(result["status"], "snapshot_feasible")
        self.assertTrue(any(e["kind"] == "tool_deferred" and e["reason"] == "verification_reserve"
                            for e in events))
        self.assertEqual(result["resources"]["verified_versions"], 1)

    def test_nested_and_batch(self):
        actions = script()
        actions[1] += [("extend_transport", {}), ("extend_transport", {})] + [page("transport", 6)]*12
        result, events, client = self.simulate(actions)
        self.assertEqual(result["status"], "snapshot_feasible")
        end = next(e for e in events if e["kind"] == "assignment_end")
        self.assertEqual(end["used"]["tools"], 8)
        self.assertEqual([x["name"] for x in client.requests[2]["tools"]], ["return_proposal"])
        self.assertEqual(len([e for e in events if e["kind"] == "tool_call" and e["name"] == "extend_transport"]), 1)
        self.assertGreater(result["resources"]["deferred_calls"], 0)
        self.assertEqual(len(client.requests[2]["messages"]), 2+2*len(actions[1]))

    def test_partial_and_reassign(self):
        actions = script()
        actions[2:3] = [[page("transport", 6)],[page("transport", 6)],[page("transport", 6)]]
        self.recover(actions, 9)

    def recover(self, actions, pos):
        actions[pos:pos+1] = [[delegate("transport", "h1")], [page("transport", 6), page("transport", 75)],
                              [proposal(*decisions()[0].values())], [delegate("logistics", "h2", "h3", "h4")]]
        actions[pos+6] = [delegate("verification", "h5")]
        result, events, client = self.simulate(actions)
        self.assertEqual(result["status"], "snapshot_feasible")
        first = next(e["result"] for e in events if e["kind"] == "specialist_result")
        self.assertTrue(first["partial"])
        self.assertTrue(first["observed_ids"])
        self.assertFalse(first["offers"])
        self.assertIn(first["observed_ids"][0], str(client.requests[pos+1]["messages"]))
        self.assertEqual(result["resources"]["local_stops"], 1)
        self.assertEqual(result["resources"]["redelegations"], 1)
        self.assertEqual(result["resources"]["verified_versions"], 1)

    def test_verification_reserve(self):
        rt = Runtime("reserve")
        rt.counts.update(tool_attempts=rt.limits.tools-10, llm_attempts=rt.limits.llm_attempts-7)
        cap = Assignment("places", rt)
        self.assertEqual((cap.granted.tools, cap.granted.llm_calls), (3, 2))
        rt.counts.update(tool_attempts=rt.limits.tools-7, llm_attempts=rt.limits.llm_attempts-4)
        self.assertFalse(coordinator_guard(rt, "delegate", "stay", True))
        self.assertTrue(coordinator_guard(rt, "delegate", "verification", True))
        rt.attempt_tool()
        self.assertEqual(Assignment("verification", rt).granted, LIMITS["verification"])

    def test_partial_logistics_and_last_verification(self):
        actions = script()
        actions[9:10] = [[("read_state", {"version": "v1.3"})]]*4
        actions[13][0] = delegate("verification", "h4")
        result, events, _ = self.simulate(actions)
        self.assertEqual(result["resources"]["local_stops"], 1)
        self.assertEqual(result["resources"]["submitted_count"], 1)
        self.assertEqual(result["status"], "snapshot_feasible")

    def test_repeat_view_scoped_to_role(self):
        actions = script()
        ref = decisions()[0]["outbound_id"]
        read = ("get_item", dict(id=ref, view="auto"))
        actions[2:2] = [[read], [read]]
        actions[13].insert(0, read)
        result, _, client = self.simulate(actions)
        self.assertEqual(result["status"], "snapshot_feasible")
        self.assertEqual(json.loads(client.requests[4]["messages"][1]["content"])["details"][ref]["reads"], 2)
        self.assertTrue(json.loads(client.requests[4]["messages"][-1]["output"])["unchanged"])
        first = json.loads(client.requests[14]["messages"][-2]["output"])
        self.assertFalse(first["already_read"])
        self.assertIn("detail", first)

    def test_task36_recording(self):
        from src.helsinki_runs import replay_helsinki_run
        from src.contracts import read_json
        root = ROOT/self.old["runs_dir"]/support.wire.runner.MAS54/"full"
        if not root.is_dir():
            self.skipTest("Local TASK_36 archive unavailable")
        self.assertEqual(replay_helsinki_run(root, self.old, self.profile), read_json(root/"evaluation.json"))
        events = [json.loads(l) for l in (root/"events.jsonl").read_bytes().splitlines()]
        batches = [[(c["name"], json.loads(c["arguments"])) for c in e["output"]]
                   for e in events if e["kind"] == "llm_response"]
        self.cfg = self.old
        previous, _, _ = self.simulate(batches, "original")
        self.assertEqual(previous["status"], "resource_limit")
        self.assertEqual(previous["resources"]["mas_roles"]["transport"]["tools"], 44)
        self.assertEqual(previous["resources"]["delegations"], 1)
        self.cfg = profile()
        # Real prefix through the fourth transport turn, then authored responses only.
        self.recover(batches[:5]+script()[3:], 9)
