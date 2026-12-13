"""Offline regression for alternating reads and retained snapshot evidence."""
import unittest

from src.event_contract import stale_reads, compact_read
from tests import flat_control, test_simple_mas as team, test_single_agent_v4 as single
from tests.test_deepseek import profile
from tests import test_recovery_pool as fixed


class ProgressTests(unittest.TestCase):
    def test_change_and_mixed_turn(self):
        seen = set()
        read = ("inspect_pool", {}, {"selected": ["a"]})
        self.assertFalse(stale_reads([read], seen))
        self.assertTrue(stale_reads([read], seen))
        self.assertFalse(stale_reads([read, ("ask_user", {}, {})], seen))
        self.assertFalse(stale_reads([("inspect_pool", {}, {"selected": []})], seen))
        self.assertFalse(stale_reads([], seen))

    def test_evidence_roundtrip(self):
        items = [dict(route_id="route", minutes=4), dict(route_id=None, minutes=5)]
        state = dict(content={}, schedule=dict(events=items))
        view = compact_read(state)["schedule"]
        self.assertEqual(items, [dict(zip(view["events_columns"], row)) for row in view["events"]])
        self.assertIs(state["schedule"]["events"], items)

    def test_alternating_loop_preserves_candidate_and_replays(self):
        fixed.RecoveryTests.setUp(self)
        self.cfg = profile("single-v4")
        script = flat_control.replies(single.granularity("C"))[:-1]
        script.extend(team.replies([[("read_state", dict(version="v1.3"))],
                                    [("inspect_pool", {})]] * 3))
        result, ev, client = single.IntentTests.simulate(self, script)
        self.assertEqual(result["resources"]["submitted_snapshot_feasible_count"], 1)
        self.assertEqual([x["turns"] for x in ev if x["kind"] == "unchanged_reads"], [1, 2, 3])
        self.assertEqual(next(x for x in ev if x["kind"] == "agent_stop")["reason"], "no_new_evidence")

    def parallel(self, is_board):
        from threading import Barrier
        from src.experiment_contract import low_profile
        from tests import test_blackboard as board
        from src.llm import ScriptedClient
        fixed.RecoveryTests.setUp(self)
        self.cfg = low_profile(profile("blackboard-v1" if is_board else "mas-v2"))
        batches = flat_control.actions(board.actions() if is_board else team.script())
        if is_board:
            batches[7][0][1]["after_review"] = "done"
        replies = board.responses(batches) if is_board else team.replies(batches)
        roles = ["places", "stay", "transport"] if is_board else ["transport", "stay", "places"]
        start = 0 if is_board else 1
        clients = {r: ScriptedClient(replies[i:i+2]) for r, i in zip(roles, range(start, start+6, 2))}
        barrier = Barrier(3, timeout=8)
        class Parallel(ScriptedClient):
            def generate(this, messages, tools, runtime, actor, schema=None):
                if actor in clients:
                    if not clients[actor].requests:
                        barrier.wait()
                    return clients[actor].generate(messages, tools, runtime, actor, schema)
                return super().generate(messages, tools, runtime, actor, schema)
        client = Parallel(replies[:start]+replies[start+6:])
        simulate = board.BoardTests.simulate if is_board else team.TeamTests.simulate
        result, ev, _ = simulate(self, batches, client=client)
        self.assertEqual(result["resources"]["verified_versions"], 1)
        self.assertEqual(result["resources"]["llm_attempts"], len(replies))
        self.assertEqual(result["resources"]["submitted_snapshot_feasible_count"], 1)

    def test_board_concurrency(self):
        self.parallel(True)

    def test_team_concurrency(self):
        self.parallel(False)

    def test_batch_allocations(self):
        from unittest.mock import patch
        from types import SimpleNamespace
        from decimal import Decimal
        from tests.test_deepseek import runner
        from tests.routing_support import ROOT
        from src.runtime import Limits, Runtime, LimitExceeded
        with patch.dict("sys.modules", {"_bootstrap": SimpleNamespace(ROOT=ROOT), "run_openrouter_helsinki": runner}):
            from scripts import run_task46 as batch
        for n in (4, 8):
            jobs = list(batch.jobs(80, n, Decimal("0.600001")))
            self.assertEqual(len(set(x[1] for x in jobs)), n)
            self.assertLessEqual(sum(Decimal(str(x[2])) for x in jobs), Decimal("0.600001"))
        for invalid in ("0", "NaN", "5"):
            with self.assertRaises(ValueError):
                list(batch.jobs(80, 4, Decimal(invalid)))
        rt = Runtime("cost", limits=Limits(cost_usd=1.2), pricing=dict(
            input_per_million=10, cached_input_per_million=1, output_per_million=10))
        rt.batch_share = 0.01
        with self.assertRaisesRegex(LimitExceeded, "cost_reservation"):
            rt.reserve_llm(100)
        self.assertEqual(rt.counts["llm_attempts"], 0)

    def test_low_interfaces(self):
        from unittest.mock import patch
        from tests import test_deepseek as ds
        from src.experiment_contract import low_profile
        test = ds.DeepSeekTests("test_preflight_all_interfaces")
        self.addCleanup(test.doCleanups)
        with patch.object(ds, "profile", side_effect=lambda label: low_profile(profile(label))):
            test.setUp()
            test.test_preflight_all_interfaces()

    def test_review_cache(self):
        fixed.RecoveryTests.setUp(self)
        self.cfg = profile("single-v4")
        script = flat_control.replies(single.granularity("C"))
        script[-1:-1] = team.replies([[("review_candidate", dict(version="v1.3")), ("inspect_pool", {})]]*2)
        result, ev, client = single.IntentTests.simulate(self, script)
        r = result["resources"]
        self.assertEqual(r["candidate_checks"], 1)
        self.assertEqual(r["review_reuses"], 2)
        self.assertGreaterEqual(r["selection_reuses"], 1)

    def test_low_probe_proof(self):
        from unittest.mock import patch
        from tests import test_deepseek as ds
        from src.experiment_contract import low_profile
        test = ds.DeepSeekTests("test_all_probes")
        self.addCleanup(test.doCleanups)
        with (patch.object(ds, "profile", side_effect=lambda label: low_profile(profile(label))),
              patch.object(ds.runner, "PROBE_DS", ds.runner.PROBE_LOW)):
            test.setUp()
            test.test_all_probes()
