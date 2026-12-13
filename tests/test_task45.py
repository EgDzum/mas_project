"""Shared interface boundaries and authored controls. No production model requests."""
from collections import Counter
from copy import deepcopy
from datetime import date
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from src import event_contract as flat
from src.architectures.blackboard import Blackboard
from src.architectures.decisions import ArgumentIssue, require_shape
from src.architectures.sequential_pool import BranchLimits, schema, refinement_schema
from src.helsinki_runs import load_pilot_case, replay_helsinki_run
from src.llm import Reply, validate_strict_schema
from src.planning import Draft, FLAT_TOOLS
from src.runtime import Runtime, Limits
from src.temporal import Stop
from tests import flat_control, test_simple_mas as team, test_blackboard as board
from tests import test_recovery_pool as fixed, test_single_agent_v4 as single
from tests.routing_support import ROOT
from tests.test_deepseek import profile, runner
from tests.test_task44 import archive, events

with patch.dict("sys.modules", {"_bootstrap": SimpleNamespace(ROOT=ROOT), "run_openrouter_helsinki": runner}):
    from scripts import probe_task45 as probe


def edit(position, remove, stops, parent="v1.3", scope="complete"):
    return "edit_program", dict(parent=parent, position=position, remove=remove, stops=stops,
                                return_mode=None, scope=scope)


def restore(data):
    return [Stop(**dict(s, day=date.fromisoformat(s["day"]))) for s in data]


class ContractTests(unittest.TestCase):
    def test_strict_flat(self):
        for spec in [FLAT_TOOLS[k][1] for k in ("set_program", "submit_intent", "edit_program")] + [
                schema(k, BranchLimits(), content=True, flat_events=True) for k in ("activities", "food")
        ] + [refinement_schema(["example"]), flat.BLOCK]:
            validate_strict_schema(spec)
            self.assertNotIn("anyOf", json.dumps(spec))
        valid = single.decisions()[3]
        flat_control.events(valid["stops"])
        row = valid["stops"][2]
        for field, value in (("offer_id", "not-a-stay"), ("meal_type", "snack"), ("booking_id", "id")):
            with self.assertRaises(ArgumentIssue) as err:
                flat.decode({**row, field: value}, ["stops", 2])
            self.assertEqual(err.exception.diagnostic["path"], ["stops", 2, field])
        for bad in (dict(row, minutes=True), dict(row, minutes=0), dict(row, mode="taxi"),
                    dict(row, meal_type="pizza"), dict(row, extra=None), dict(row, offer_id=[])):
            with self.assertRaises(ArgumentIssue):
                require_shape("stop", bad, flat.EVENT)

    def test_ranges_and_immutable_parent(self):
        data = single.decisions()[3]
        rows = data["stops"]
        flat_control.events(rows)
        draft = Draft(stops=tuple(restore([dict(row, key=str(i)) for i, row in enumerate(rows)])), return_mode="walk")
        for pos, remove in ((0, 0), (8, 1), (9, 0), (1, 7)):
            with self.assertRaises(ArgumentIssue):
                flat.splice(draft, edit(pos, remove, [])[1])
        new = flat.splice(draft, edit(2, 1, [rows[0]])[1])
        self.assertEqual(new["stops"][1], rows[0])
        self.assertEqual(flat.wire(draft.stops), rows)
        self.assertEqual(len(flat.splice(draft, edit(8, 0, [rows[0]])[1])["stops"]), 8)

    def test_observations_only_for_complete_exchanges(self):
        call = dict(type="function_call", call_id="abc", name="get_item",
                    arguments='{"id":"museum"}', assistant_context={"reasoning_details": ["private"]})
        answer = dict(type="function_call_output", call_id="abc", output='{"name":"a"}')
        msg = [call, answer]
        original = deepcopy(msg)
        self.assertEqual(flat.observations([call]), [call])
        packed = flat.observations(msg)
        self.assertNotIn("private", str(packed))
        self.assertEqual(json.loads(packed[0]["content"])["last_observations"][0]["result"], {"name": "a"})
        self.assertEqual(msg, original)

    def test_archived_degenerate_edits(self):
        _, req = load_pilot_case(profile("single-v4"), "helsinki_smoke_01")
        for role, expected in (("single_agent", 9), ("mas", 5)):
            path = archive(f"dsv4-{role}-02")
            if not path.exists():
                self.skipTest("local archive absent")
            drafts = [e for e in events(path) if e["kind"] == "state_published"]
            self.assertEqual(len(drafts), expected)
            for entry in drafts:
                issues = flat.diagnose(restore(entry["content"]["stops"]), req)
                self.assertTrue({"missing_meal", "missing_visit"} <= {x["code"] for x in issues})

    def test_pending_dependency(self):
        obj = Blackboard.__new__(Blackboard)
        obj.versions, obj.answers, obj.conflicts, obj.agenda = set(), [], set(), {}
        obj.offered, obj.receipts, obj.turns, obj.waiting_logistics = {}, {}, Counter(), []
        obj.reg = SimpleNamespace(request=SimpleNamespace(constraints=SimpleNamespace(
            activities_on_both_dates=True, meals_on_both_dates=True)))
        trigger = dict(subject="logistics", issue="arrives early", change="check feasibility")
        obj.notify(dict(role="transport", conflicts=[trigger], offers={
            "t":dict(catalog="transport", direction="outbound"), "r":dict(catalog="transport", direction="return")}))
        obj.notify(dict(role="places", conflicts=[], offers={"p":dict(catalog="places"), "m":dict(catalog="food")}))
        self.assertNotIn("logistics", obj.agenda)
        obj.notify(dict(role="stay", conflicts=[], offers={"h":dict(catalog="stays")}))
        self.assertIn(trigger, obj.agenda["logistics"])
        self.assertEqual(obj.waiting_logistics, [])
        self.assertEqual(obj.missing(), {})

    def test_probe_comparison(self):
        cfg = profile("single-v4")
        ds, req = load_pilot_case(cfg, cfg["scenario"])
        rows = probe.task(ds, req)
        rt = Runtime("wire", limits=Limits(**cfg["probe_limits"]))
        obj = single.submit(program=dict(stops=[dict(x, mode="walk", booking_id=None) for x in rows],
                                         return_mode="walk"), scope="none")[1]
        class Client:
            def generate(this, messages, tools, runtime, actor, schema):
                runtime.event(actor, "llm_response", provider_upstream="Baidu", model=runner.DSV4, usage={})
                self.assertEqual(bool(tools), schema is None)
                if tools:
                    return Reply(output=[dict(name="submit_intent", type="function_call", arguments=json.dumps(obj))])
                return Reply(text=json.dumps(obj))
        results = probe.run(cfg, rows, rt, lambda settings: Client())
        self.assertEqual([(r["requested_effort"], r["channel"]) for r in results], probe.CASES)
        self.assertTrue(all(r["outcome"] == "exact" for r in results))
        self.assertEqual(cfg["llm"]["generation"]["reasoning"]["effort"], "high")
        obj["program"]["stops"][0]["minutes"] += 1
        with self.assertRaisesRegex(ValueError, "wrong_stop_1"):
            probe.check(Reply(text=json.dumps(obj)), "response_format", rows)


class Cycles(unittest.TestCase):
    def setUp(self):
        fixed.RecoveryTests.setUp(self)

    def test_local_repair_after_structural_failure(self):
        self.cfg = profile("single-v4")
        script = flat_control.replies(single.granularity("C"))
        initial = script[-2].output[0]
        args = json.loads(initial["arguments"])
        row = args["program"]["stops"][1]
        args["program"]["stops"][1] = dict(args["program"]["stops"][3], minutes=1)
        initial["arguments"] = json.dumps(args)
        script[-1:-1] = team.replies([[edit(2, 1, [row])]])
        result, ev, client = single.IntentTests.simulate(self, script)
        self.assertEqual(result["status"], "snapshot_feasible")
        self.assertEqual(result["resources"]["submitted_snapshot_feasible_count"], 1)
        first, last = [e for e in ev if e["kind"] == "state_published"]
        self.assertEqual(first["feedback"]["issues"][0], dict(code="rest_outside_stay", positions=[2]))
        self.assertEqual(first["content"]["stops"][1]["kind"], "rest")
        self.assertEqual(last["content"]["stops"][1]["kind"], "visit")
        self.assertEqual([e["version"] for e in ev if e["kind"] == "state_calculated"], ["v1.4"])
        self.assertEqual([e["version"] for e in ev if e["kind"] == "program_conflict"], ["v1.3"])
        self.assertNotIn("read_state", {t["name"] for t in client[0]["tools"]})
        self.assertIn("edit_program", {t["name"] for t in client[-2]["tools"]})

    def test_duplicate_not_republished(self):
        self.cfg = profile("single-v4")
        script = flat_control.replies(single.granularity("C"))
        script.insert(-1, deepcopy(script[-2]))
        result, ev, _ = single.IntentTests.simulate(self, script)
        self.assertEqual(result["resources"]["duplicate_edits"], 1)
        self.assertEqual(result["resources"]["submitted_snapshot_feasible_count"], 1)
        self.assertEqual(sum(e["kind"] == "state_published" for e in ev), 1)
        self.assertEqual(next(e["result"]["existing_version"] for e in ev if e["kind"]=="tool_rejected"), "v1.3")

    def test_role_blocks_and_receipt(self):
        self.cfg = profile("mas-v2")
        a = flat_control.actions(team.script())
        block = dict(label="morning", stops=a[8][0][1]["program"]["stops"][:2])
        a[6][0][1]["blocks"] = [block]
        result, ev, client = team.TeamTests.simulate(self, a)
        self.assertEqual(result["resources"]["verified_versions"], 1)
        self.assertTrue(any("morning" in str(q["messages"]) and any(t["name"] == "submit_intent" for t in q["tools"])
                            for q in client.requests))
        self.assertEqual(len([e for e in ev if e["kind"] == "verification_receipt"]), 1)

    def fixed_revision_script(self):
        script = flat_control.replies(fixed.ten())
        # Distinct hotels now precede repeat rates. Fetch the page spanning
        # Citybox and the second Hotel F6 rate used by the authored revisions.
        call = script[3].output[1]
        call["arguments"] = json.dumps(dict(json.loads(call["arguments"]), offset=9))
        return script

    def test_fixed_optional_revision(self):
        self.config = profile("pool-v2")
        script = self.fixed_revision_script()
        script.append(Reply(text='{"revisions":[]}'))
        result, flow, _, requests = fixed.RecoveryTests.simulate(self, script)
        self.assertEqual(result["status"], "snapshot_feasible")
        self.assertEqual(flow["refinement"]["outcome"], "declined")
        self.assertEqual(len(requests), len(script))
        self.assertEqual(len(result["snapshot_plans"]), 2)
        replay_helsinki_run(self.home/"case", self.config, self.profile)

    def test_fixed_rechecks_new_offer_after_disclosure(self):
        self.config = profile("pool-v2")
        script = self.fixed_revision_script()
        script.append(Reply(text=json.dumps(dict(revisions=[dict(
            parent_id="v1.0.food.9", change="Different rate", tradeoff="Review conditions",
            stay=dict(offer_id="hel_stay_004", rooms=1), program=None, transport=None)]))))
        result, flow, selection, _ = fixed.RecoveryTests.simulate(self, script)
        self.assertEqual(result["resources"]["candidate_checks"], 11, flow["refinement"])
        self.assertEqual(len(selection["checks"]), 11)
        self.assertEqual(selection["checks"][-1]["facts"]["stay"], "hel_stay_004")
        self.assertEqual(selection["checks"][8]["facts"]["stay"], "hel_stay_003")
        self.assertTrue(selection["checks"][-1]["snapshot"])
        replay_helsinki_run(self.home/"case", self.config, self.profile)

    def test_board_expansion_only_after_verification(self):
        self.cfg = profile("blackboard-v1")
        a = flat_control.actions(board.actions())
        a[7][0][1]["after_review"] = "expand"
        a += [[("return_proposal", dict(summary="No further alternatives", uncertainties=[],
                                         versions=["v1.3"], after_review="done"))]]
        result, ev, client = board.BoardTests.simulate(self, a)
        self.assertEqual(result["resources"]["verified_versions"], 1)
        self.assertEqual([x["actor"] for x in ev if x["kind"] == "board_activation"][-3:],
                         ["logistics", "verification", "logistics"])
        self.assertEqual({t["name"] for t in client.requests[7]["tools"]}, {"return_proposal"})
