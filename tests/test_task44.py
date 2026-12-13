"""TASK_44. Authored decisions and local archives only, not new model trials."""
import json
import unittest
from copy import deepcopy
from types import SimpleNamespace

from src.architectures.blackboard import Blackboard
from src.architectures.board_view import board_view, restore_view
from src.architectures.decisions import ArgumentIssue, require_shape, unhandled_luggage
from src.architectures.simple_mas import Team
from src.contracts import read_json, strict_json
from src.experiment_contract import COMMON_IMPLEMENTATIONS, COMMON_LIMITS, PlanningLimits
from src.experiments import load_config, matrix
from src.helsinki_runs import load_pilot_case, replay_helsinki_run
from src.llm import Reply
from src.planning import INTENT_TOOLS
from src.planning_memory import stage_view
from src.profiles_v2 import AtomicSimulator, development_profile
from src.reporting import aggregate_v2, verified_report
from src.routing.evidence import RouteEvidence
from src.routing.exceptions import ServerUnavailable
from src.routing.locations import LocationCatalog
from src.routing.store import RouteStore
from src.runtime import Limits, Runtime
from src.run_audit import verify_journal
from src.temporal import ScheduleQuality
from src.tools import ToolRegistry
from tests import test_blackboard as board, test_simple_mas as team, test_single_agent_v4 as single
from tests import test_recovery_pool as fixed
from tests.test_deepseek import profile, runner
from tests.routing_support import ROOT
from tests import flat_control


ARCHIVES = ROOT/"runs/helsinki-openrouter"


def archive(suffix):
    return ARCHIVES/("helsinki_smoke_01-"+suffix)/"full"


def events(path):
    return [json.loads(line) for line in (path/"events.jsonl").read_bytes().splitlines()]


class ProtocolTests(unittest.TestCase):
    def test_strict_edits(self):
        for raw in ('{"x":1,"x":2}', '{"a":{"x":2,"x":3}}', '{"a":NaN}', '{"a":1e999}'):
            with self.assertRaises(ValueError):
                strict_json(raw)
        with self.assertRaises(ArgumentIssue) as err:
            require_shape("submit_intent", single.submit(transport="null")[1], INTENT_TOOLS["submit_intent"][1])
        self.assertEqual(err.exception.diagnostic["path"], ["transport"])
        self.assertFalse(err.exception.diagnostic["applied"])

    def test_storage_applies_outside_occupation(self):
        occupied = ["check_in", "visit", "rest", "meal", "check_out"]
        self.assertFalse(unhandled_luggage(occupied))
        self.assertTrue(unhandled_luggage(["meal", *occupied]))
        self.assertTrue(unhandled_luggage([*occupied, "visit"]))
        self.assertFalse(unhandled_luggage([*occupied, "luggage_drop", "visit", "luggage_pickup"]))
        self.assertTrue(unhandled_luggage(["luggage_drop", "luggage_pickup", "meal", *occupied]))

    def test_matrix_and_dsv4_gate(self):
        jobs = matrix(["a", "b"], 2, experiment_contract="planning_v1")
        self.assertEqual(len(jobs), 16)
        for sid in ("a", "b"):
            for i in (1, 2):
                self.assertEqual({j["architecture"] for j in jobs if j["scenario_id"] == sid
                                  and j["repeat"] == i}, set(COMMON_IMPLEMENTATIONS))
        for label in ("single-v4", "pool-v2", "mas-v2", "blackboard-v1"):
            cfg = profile(label)
            self.assertEqual(cfg["limits"], COMMON_LIMITS)
            target = f"helsinki_smoke_01-dsv4-{cfg['architecture']}-02"
            runner._apply_cost_cap(cfg, target, runner.PROBE_DS, 1.20)
            with self.assertRaises(ValueError):
                runner._apply_cost_cap(cfg, target, "helsinki_smoke_01-dsv4-probes-01", 1.20)
            with self.assertRaises(ValueError):
                runner._apply_cost_cap(cfg, target, runner.PROBE_DS, 1.21)

    def test_exact_fact_projections(self):
        rows = [dict(id=str(n), unknown=None, flag=bool(n), time="11:00") for n in range(5)]
        task = dict(parents={row["id"]: row for row in rows}, offers=rows)
        packed = stage_view(task)
        self.assertEqual(packed["shared_parent_fields"], {"unknown": None, "time": "11:00"})
        self.assertEqual(rows, [{**packed["shared_offer_fields"], **r} for r in packed["offers"]])
        data = dict(board=[dict(handoff_id="b1", offers=task["parents"], summary="own")])
        self.assertEqual(restore_view(board_view(data)), data)

    def test_board_missing_domains_and_dedup(self):
        obj = Blackboard.__new__(Blackboard)
        obj.versions, obj.answers, obj.conflicts, obj.agenda = set(), [], set(), {}
        obj.offered = {"t":dict(catalog="transport", direction="outbound"), "p":dict(catalog="places")}
        needs = SimpleNamespace(activities_on_both_dates=True, meals_on_both_dates=True)
        obj.reg = SimpleNamespace(request=SimpleNamespace(constraints=needs))
        self.assertEqual(obj.missing(), {"transport":["return"], "stay":["stay"], "places":["food"]})
        conflict = dict(subject="stay", issue="Fix room capacity", change="Check again")
        for change in ("Check", "Check another"):
            obj.notify(dict(role="test", conflicts=[dict(conflict, change=change)]))
        self.assertEqual(len(obj.agenda["stay"]), 1)
        obj.versions.add("v1.3")
        obj.notify(dict(role="test", conflicts=[conflict]))
        self.assertEqual(len(obj.conflicts), 2)

    def test_partial_preserves_rejected_selection_privately(self):
        obj = Team.__new__(Team)
        obj.rt, obj.cards, obj.history = Runtime("partial"), {"places": {"museum": {}}}, {"places": []}
        start = obj.rt.event("coordinator", "delegation")
        attempt = obj.rt.event("places", "tool_attempt", name="return_proposal")
        obj.rt.event("places", "tool_call", parent_id=attempt, name="return_proposal",
                     arguments={"offer_ids": ["museum", "ticket"]})
        obj.rt.event("places", "tool_rejected", parent_id=attempt, name="return_proposal",
                     result=dict(code="invalid_selection", invalid_indices=[1]))
        value = obj.partial("places", start, "assignment_limit")
        self.assertEqual(value["offers"], {})
        self.assertNotIn("unpublished_ids", value)
        self.assertEqual(obj.history["places"][0]["unpublished_ids"], ["museum", "ticket"])
        self.assertEqual(obj.history["places"][0]["invalid_indices"], [1])


class NewRuns(unittest.TestCase):
    def setUp(self):
        fixed.RecoveryTests.setUp(self)

    def test_single_bad_json_then_recover(self):
        self.cfg = profile("single-v4")
        bad = Reply(output=[dict(name="submit_intent", type="function_call", arguments='{"stay":', call_id="bad")])
        other = deepcopy(bad)
        other.output[0].update(arguments='{"program":', call_id="other")
        result, ev, calls = single.IntentTests.simulate(self, [bad, other]+flat_control.replies(single.granularity("C")))
        self.assertEqual(result["status"], "snapshot_feasible")
        self.assertEqual([x["result"]["position"] for x in ev if x["kind"] == "tool_rejected"], [8, 11])
        self.assertIn("set_program", calls[2]["messages"][1]["content"])
        tool = next(x for x in calls[0]["tools"] if x["name"] == "submit_intent")
        self.assertEqual(tool["parameters"]["properties"]["parent"]["enum"], ["root"])

    def test_addressed_missing_review_and_omitted_draft(self):
        self.cfg = profile("mas-v2")
        a = team.script()
        a[0].insert(0, team.delegate("verification"))
        a[9] = [team.proposal(versions=True)]
        result, ev, _ = team.TeamTests.simulate(self, flat_control.actions(a))
        self.assertEqual(result["resources"]["verified_versions"], 1)
        self.assertEqual(next(x for x in ev if x["kind"] == "tool_rejected")["result"]["code"],
                         "missing_review_source")
        h = next(x["result"] for x in ev if x["kind"] == "specialist_result" and x["actor"] == "logistics")
        self.assertEqual(h["selected_versions"], [])
        self.assertIn("v1.3", h["versions"])
        self.assertEqual(sum(x["kind"] == "verification_report" for x in ev), 1)

    def test_board_cross_domain_rejection_then_resubmit(self):
        self.cfg = profile("blackboard-v1")
        actions = board.actions()
        actions[7][0][1]["after_review"] = "done"
        ids = actions[1][0][1]["offer_ids"]
        outside = actions[3][0][1]["offer_ids"][0]
        actions.insert(1, [team.proposal(*ids, outside)])
        result, ev, client = board.BoardTests.simulate(self, flat_control.actions(actions))
        self.assertEqual(result["resources"]["verified_versions"], 1)
        denial = next(e["result"] for e in ev if e["kind"] == "tool_rejected")
        self.assertEqual(denial["invalid_indices"], [len(ids)])
        self.assertFalse(denial["applied"])
        pub = next(e["result"] for e in ev if e["kind"] == "board_publication")
        self.assertEqual(list(pub["offers"]), ids)
        schema = next(x for x in client.requests[1]["tools"] if x["name"] == "return_proposal")
        self.assertNotIn(outside, schema["parameters"]["properties"]["offer_ids"]["items"]["enum"])

    def test_fixed_search_before_submission(self):
        self.config = profile("pool-v2")
        replies = flat_control.replies(fixed.repair_script())
        # Reproduce the original early train cards explicitly. An unbounded
        # directional page now spans the day, so its IDs have changed.
        for call, end in zip(replies[0].output + replies[1].output,
                             ("05:45", "09:00", "08:04"), strict=True):
            args = json.loads(call["arguments"])
            filters = json.loads(args["filters_json"])
            args["filters_json"] = json.dumps(dict(filters, mode="train", departure_time_to=end))
            call["arguments"] = json.dumps(args)
        result, flow, _, calls = fixed.RecoveryTests.simulate(self, replies)
        self.assertEqual(result["status"], "snapshot_feasible")
        discovery = next(t for t in calls if any(x["name"] == "search_places" for x in t["tools"]))
        self.assertNotIn("get_item", {t["name"] for t in discovery["tools"]})
        self.assertTrue(flow["repairs"])
        path = self.home/"case"
        self.assertEqual(replay_helsinki_run(path, self.config, self.profile), read_json(path/"evaluation.json"))


@unittest.skipUnless(archive("task39-mas-gpt54-40k-01").exists(), "Local real archives unavailable")
class ArchiveTests(unittest.TestCase):
    def setUp(self):
        self.path = archive("task39-mas-gpt54-40k-01")
        self.cfg = load_config(ROOT/"configs/helsinki.openrouter-mas-v2-gpt54-40k.toml")
        self.profile = development_profile()

    def test_retention_at_last_compilation_or_schedule(self):
        ds, req = load_pilot_case(self.cfg, self.cfg["scenario"])
        history = events(self.path)
        store = RouteStore(self.path/"routes.sqlite", read_only=True)
        evidence = RouteEvidence(store, ds.locations.with_additional(LocationCatalog.load(ROOT/self.cfg["routing_access"])),
                                 ds.manifest, ds.fares)
        records = [evidence.resolve(key) for key in store.ids()]

        def exact(q):
            for r in records:
                if ((r.origin_id, r.destination_id, r.departure_at, r.requested_mode, r.options) ==
                        (q.origin_id, q.destination_id, q.departure_at, q.mode, q.options)):
                    return r
            raise ServerUnavailable("Missing exact recorded route")
        routing = SimpleNamespace(store=store, get_route=exact)
        for key in ("compiler_attempts", "schedule_attempts"):
            rt = Runtime("test", limits=Limits(**self.cfg["limits"]))
            rt.branch_limits = PlanningLimits(**self.cfg["branching"])
            rt.schedule_quality = ScheduleQuality(**self.cfg["schedule_quality"])
            rt.intent_submission = True
            rt.implementation_version = "simple_mas_v2"
            rt.events = deepcopy(history[:170])
            rt.counts[key] = getattr(rt.branch_limits, key)-1
            reg = ToolRegistry(ds.catalogs, req, rt, AtomicSimulator(self.profile), routing=routing,
                               route_evidence=evidence, workflow_contract="planning_v1",
                               snapshot_policy=self.cfg["snapshot_feasibility_policy"])
            mas = Team(None, reg)
            outcome = reg.planning.execute("submit_intent", history[170]["change"], "logistics")
            self.assertTrue(outcome["review"]["snapshot"])
            self.assertEqual(list(reg.planning.pool), ["v1.3"])
            self.assertEqual(mas.pool(), {})
            self.assertEqual(rt.counts[key], getattr(rt.branch_limits, key))
            self.assertTrue(any(e.get("outcome") == "baseline_retained" for e in rt.events))

    def test_no_duplicate_or_mixed_runs(self):
        first = verified_report(self.path, self.cfg, self.profile)
        sid = first["scenario_id"]
        aggregate_v2({sid:"feasible"}, {(sid, 1):first})
        edited = deepcopy(first)
        edited["evidence"]["series"] = "different"
        with self.assertRaises(ValueError):
            aggregate_v2({sid:"feasible"}, {(sid, 1):edited})
        for row in (deepcopy(first), read_json(self.path/"evaluation.json")):
            with self.assertRaises(ValueError):
                aggregate_v2({sid:"feasible"}, {(sid, 1):first, (sid, 2):row})
        other = archive("dsv4-mas-01")
        if other.exists():
            second = verified_report(other, profile("mas-v2"), self.profile)
            with self.assertRaisesRegex(ValueError, "Mixed experiment"):
                aggregate_v2({sid:"feasible"}, {(sid, 1):first, (sid, 2):second})

    def test_corrupted_resource_counts(self):
        manifest = read_json(self.path/"manifest.json")
        details = read_json(self.path/"candidates.json")
        result = read_json(self.path/"result.json")
        for field in ("tools", "llm_attempts", "input_tokens", "valhalla_http_attempts",
                      "cost_usd", "reported_provider_cost_usd"):
            altered = deepcopy(result)
            altered["resources"][field] += 1
            with self.assertRaisesRegex(ValueError, "Journal"):
                verify_journal(self.path, manifest, self.profile, altered, details)
