import unittest

from src.outcome_metrics import PREVIOUS_SCORING, score_outcomes
from src.profiles_v2 import VERSION
from src.reporting import aggregate_v2
from src.runtime import Runtime


class OutcomeTests(unittest.TestCase):
    def setUp(self):
        usage = Runtime("metrics").summary()
        usage["valhalla_http_attempts"] = 0
        self.limits = usage["limits"]
        self.row = dict(snapshot=True, strict=False, snapshot_duplicate=False,
                        snapshot_utility=dict(lower=.7, upper=.8, unknown_mass=.1))
        self.old = dict(version=VERSION, status="resource_limit", rows=[self.row],
                        resources=usage, metrics={"SnapshotSuccess@1": False})

    def score(self, **changes):
        return score_outcomes(dict(self.old, **changes), self.limits)

    def test_limit_with_verified_final(self):
        for status in ("resource_limit", "budget_exhausted", "snapshot_feasible"):
            result = self.score(status=status)
            self.assertEqual(result["process"]["completed"], status == "snapshot_feasible")
            for k in (1, 5, 10):
                self.assertTrue(result["metrics"][f"SnapshotSuccess@{k}"])
                if k != 1:
                    self.assertFalse(result["metrics"][f"StrictFeasible@{k}"])
        self.assertFalse(self.old["metrics"]["SnapshotSuccess@1"])

    def test_strict_top_one_is_audit_only(self):
        self.old["metrics"]["StrictFeasible@1"] = False
        previous = score_outcomes(self.old, self.limits, version=PREVIOUS_SCORING)
        self.assertIn("StrictFeasible@1", previous["metrics"])
        current = self.score()
        self.assertFalse(current["rows"][0]["strict"])
        for result in (current, aggregate_v2({"a": "feasible"}, {("a", 1): current})["first"]):
            for key in ("metrics", "legacy_metrics"):
                self.assertNotIn("StrictFeasible@1", result[key])
            self.assertTrue(result["metrics"]["SnapshotFeasible@1"])

    def test_prefix_and_threshold(self):
        uncertain = dict(self.row, snapshot_utility=dict(lower=.69, upper=.8, unknown_mass=.11))
        invalid = dict(strict=False, snapshot=False)
        m = self.score(rows=[invalid, uncertain, dict(self.row, snapshot_duplicate=True)])["metrics"]
        self.assertFalse(m["SnapshotFeasible@1"])
        self.assertTrue(m["SnapshotFeasible@5"])
        self.assertTrue(m["SnapshotUncertain@5"])
        self.assertFalse(m["SnapshotSuccess@5"])
        self.assertEqual(m["SnapshotUtility@10"], .69)

    def test_fail_closed(self):
        for result in (self.score(rows=[]), self.score(status="error"),
                       self.score(resources=dict(self.old["resources"], usage_complete=False)),
                       self.score(resources=dict(self.old["resources"], seconds=self.limits["seconds"]+1))):
            self.assertFalse(result["metrics"]["SnapshotFeasible@10"])
        with self.assertRaises(ValueError):
            score_outcomes(self.old, dict(self.limits, seconds=0))

    def test_process_denominator_and_versions(self):
        strata = {"a": "feasible"}
        runs = {("a", 1): self.score(), ("a", 2): self.score(status="error")}
        report = aggregate_v2(strata, runs)["all_repeats"]
        for name in ("ResourceLimitRate", "ErrorRate", "MissingRate"):
            self.assertEqual(report["process"][name], 1/3)
        self.assertEqual(report["metrics"]["SnapshotSuccess@10"], 1/3)
        runs["a", 3] = self.old
        with self.assertRaises(ValueError):
            aggregate_v2(strata, runs)
