"""Sequential pool regressions. Offline only, using exact local Valhalla recordings."""
from dataclasses import replace
from datetime import date
import gzip
import json
import unittest
from unittest.mock import patch

from src.architectures.sequential_pool import BranchLimits
from src.contracts import read_json
from src.experiments import load_config
from src.helsinki_runs import persist_helsinki_run, replay_helsinki_run
from src.llm import Reply, ScriptedClient
from src.profiles_v2 import development_profile
from src.routing.evidence import RoutingDataset
from tests.helsinki_smoke import RecordedClient
from tests.pool_control import script
from tests.routing_support import FIXTURES, ROOT, scratch
from tests.test_openrouter_helsinki import runner


class PoolTests(unittest.TestCase):
    def setUp(self):
        self.home = self.enterContext(scratch())
        self.config = load_config(ROOT / "configs/helsinki.openrouter-pool.toml")
        self.profile = development_profile()
        self.http = RecordedClient()
        self.http.records = json.loads(gzip.decompress((FIXTURES/"task22_http.json.gz").read_bytes()))
        from src.helsinki_runs import load_pilot_case
        ds, self.req = load_pilot_case(self.config, self.config["scenario"])
        pin = ds.manifest["routing"]
        self.graph = RoutingDataset(pin["valhalla_version"], pin["osm_sha256"], pin["gtfs_sha256"],
                                    frozenset(date(2026, 12, day) for day in range(10, 24)), {})

    def simulate(self, answers, name="case", profile=None):
        client = ScriptedClient(answers)
        root = self.home/name
        profile = profile or self.profile
        with patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph):
            result = persist_helsinki_run(root, self.config, "workflow", self.req.id, client, profile,
                                          valhalla_client=self.http)
        self.assertNotEqual("error", result["status"], result["unresolved"])
        data = read_json(root/"candidates.json")
        flow = data["versions"][0]["workflow_state"]
        return result, flow, data["selection_v2"], client.requests

    def test_b_to_p_and_z(self):
        runner.check_profile(self.config)
        result, flow, selection, requests = self.simulate(script(10))
        self.assertEqual("snapshot_feasible", result["status"])
        self.assertEqual([2, 2, 6, 10], [len(s["retained"]) for s in flow["stages"]])
        self.assertEqual(12, len(requests))
        self.assertEqual(10, len(selection["pool"]))
        self.assertTrue(all(x["snapshot"] and not x["strict"] for x in selection["checks"]))
        self.assertEqual(10, result["resources"]["candidate_checks"])
        self.assertEqual(20, result["resources"]["internal_candidates"])
        self.assertTrue(result["resources"]["compiler_route_reuses"])
        self.assertGreater(result["resources"]["compiler_route_requests"], 6)
        self.assertEqual([8, 4], selection["selected"])
        self.assertTrue(all(r["reason"] == "dominated" for r in selection["rejected"]))
        self.assertEqual(selection["final"], result["snapshot_plans"])
        self.assertTrue(all(len(item["routes"]) == 6 and item["sources"] for item in flow["display"]))
        self.assertEqual("walking", flow["questions"][0]["chosen"])
        self.assertEqual(3, result["resources"]["questions"])
        self.assertEqual(0, flow["rounds"])
        for entry in flow["branches"]:
            if entry["stage"] != "food":
                self.assertIsNone(entry["state"]["candidate"])
        root = self.home/"case"
        self.assertEqual(read_json(root/"evaluation.json"), replay_helsinki_run(root, self.config, self.profile))

    def test_q_no_question_or_filler(self):
        result, flow, selection, _ = self.simulate(script(1))
        self.assertEqual(1, len(selection["final"]))
        self.assertIsNone(flow["questions"][0]["chosen"])
        self.assertEqual(0, result["resources"].get("question_attempts", 0))

    def test_change_rechecks_under_new_budget(self):
        from src.experiments import run_one
        from src.helsinki_runs import load_pilot_case
        from src.routing.locations import LocationCatalog
        from src.routing.evidence import RouteEvidence
        from src.routing.store import RouteStore
        from src.routing.service import RoutingService
        from src.temporal import ScheduleQuality
        from src.runtime import Runtime

        ds, req = load_pilot_case(self.config, self.config["scenario"])
        loc = ds.locations.with_additional(LocationCatalog.load(ROOT / self.config["routing_access"]))
        store = RouteStore(self.home/"routes.sqlite")
        proof = RouteEvidence(store, loc, ds.manifest, ds.fares)
        routing = RoutingService(loc, self.graph, store, client=self.http,
                                 tileset_last_modified=ds.manifest["routing"]["tileset_last_modified"])
        runtime = Runtime("change")
        runtime.branch_limits = BranchLimits()
        runtime.schedule_quality = ScheduleQuality()
        again = script(1)
        for i in (5, 8, 11):
            again[i] = Reply(text=again[i].text.replace("v1.0.", "v2.0."))
        result, details, _, _ = run_one("workflow", req, ds.catalogs, ScriptedClient(script(1)+again),
            runtime, self.profile, changes=[dict(type="budget", budget_kopecks=50000)],
            routing=routing, route_evidence=proof, snapshot_policy=self.config["snapshot_feasibility_policy"],
            workflow_contract="sequential_pool")
        self.assertEqual("snapshot_feasible", result.status)
        states = [v["workflow_state"]["branches"][-1]["state"] for v in details["versions"]]
        self.assertEqual([1, 2], [s["request_version"] for s in states])
        self.assertEqual(10000, states[0]["remaining_minor"]-states[1]["remaining_minor"])

    def test_t_u_v_x(self):
        self.config["branching"]["extra_rounds"] = 1
        inputs = []
        for i, p in enumerate([self.profile, replace(self.profile, allowed=())]):
            result, flow, selection, requests = self.simulate(script(3), str(i), p)
            inputs.append((requests, flow["questions"][0]["before"], flow["questions"][0]["topics"]))
            self.assertEqual(0, flow["rounds"])
            if i:
                self.assertEqual("unknown", flow["questions"][0]["reply"]["status"])
                self.assertEqual({}, read_json(self.home/str(i)/"candidates.json")["revealed"])
            else:
                self.assertNotEqual(flow["questions"][0]["before"]["selected"], selection["selected"])
        self.assertEqual(*inputs)

    def test_y_preserve_verified_prefix(self):
        self.config["branching"]["internal_candidates"] = 8
        result, flow, selection, _ = self.simulate(script(3))
        self.assertEqual("resource_limit", result["status"])
        self.assertTrue(flow["search_incomplete"])
        self.assertEqual(1, len(selection["final"]))
        self.assertEqual(selection["final"], result["snapshot_plans"])
        report = replay_helsinki_run(self.home/"case", self.config, self.profile)
        self.assertFalse(report["legacy_metrics"]["SnapshotSuccess@10"])
        self.assertTrue(report["process"]["resource_limit"])
        self.assertFalse(report["process"]["completed"])
        self.assertTrue(report["metrics"]["SnapshotFeasible@10"])
        self.assertTrue(report["metrics"]["SnapshotSuccess@10"])

    def test_limits_and_parent_checks(self):
        with self.assertRaises(ValueError):
            BranchLimits(width=11)
        for key in ("schedule_attempts", "compiler_attempts"):
            self.config["branching"] = {key: 1}
            # An optional checkout shift no longer overwrites a complete base.
            # Supply another mandatory candidate to test the hard compiler cap.
            result, flow, selection, _ = self.simulate(script(3 if key == "compiler_attempts" else 1), key)
            self.assertEqual("resource_limit", result["status"])
            self.assertEqual(1, result["resources"][key])
            self.assertEqual(int(key == "compiler_attempts"), len(selection["final"]))
        result, flow, selection, _ = self.simulate(script(1), "optional")
        self.assertEqual("snapshot_feasible", result["status"])
        self.assertEqual(1, result["resources"]["compiler_attempts"])
        self.assertEqual(1, len(selection["final"]))
        entries = [json.loads(line) for line in (self.home/"optional"/"events.jsonl").read_bytes().splitlines()]
        self.assertTrue(any(e.get("outcome") == "baseline_retained" and
                            e.get("exhausted") == "compiler_attempts" for e in entries))
        self.config["branching"] = {}
        batch = script(1)
        batch[5] = Reply(text=batch[5].text.replace("v1.0.transport.1", "unknown"))
        result, flow, selection, _ = self.simulate(batch)
        self.assertEqual("invalid_lineage", flow["branches"][-1]["outcome"])
        self.assertFalse(selection["final"])

    def test_w_refresh_activities_and_food_only(self):
        self.config["branching"]["extra_rounds"] = 1
        self.config["limits"]["questions"] = 1
        p = replace(self.profile, target=replace(self.profile.target, pace=((120, 180),)*2))
        batch = script(3)
        # Exercise the post-answer dependency path with a forced topic.
        more = script(5)[6:]
        more[-1] = Reply(text=more[-1].text.replace("v1.0.activities.4", "v1.1.activities.4")
                         .replace("v1.0.activities.5", "v1.1.activities.5"))
        from src.profiles_v2 import Topic
        with patch("src.architectures.sequential_pool.questions",
                   return_value=[(Topic.PACE, (((0, 60),)*2, ((120, 180),)*2))]):
            result, flow, selection, _ = self.simulate(batch+more, profile=p)
        self.assertEqual(1, flow["rounds"])
        self.assertEqual(["activities", "food"], [s["stage"] for s in flow["stages"][4:]])
        self.assertEqual(5, len(selection["pool"]))
        self.assertTrue(result["resources"]["state_reuses"])
        self.assertTrue(result["resources"]["page_hits"])
