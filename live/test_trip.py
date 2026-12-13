"""Local-only contract tests for the live adapter."""

import json
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from src.runtime import Runtime

from .common import HOME, ROOT, load
from .geo import geocode
from .helsinki import money
from .rail import services
from .report import check_inputs
from .trip import ARCH, Dialog, PublicProfile


class AdapterTests(TestCase):
    def test_money(self):
        self.assertEqual(money("adult 35,90€ child 1€"), 3590)
        self.assertEqual(money("€23Standard admission online €21"), 2300)
        with self.assertRaises(ValueError):
            money("unavailable")

    def test_station_match(self):
        with TemporaryDirectory(dir=ROOT) as t:
            p = Path(t) / "test.jsonl"

            def line(i, city):
                tags = {
                    "name": "Test",
                    "addr:street": "Road",
                    "addr:housenumber": "2",
                    "addr:city": city,
                    "railway": "station",
                }
                return json.dumps(["node", i, tags, [60, 24], []]) + "\n"

            p.write_text(line(1, "Other") + line(2, "Test"))
            points = {"x": {"name": "Test", "kind": "station", "city": "Test"}}
            self.assertTrue(geocode(points, [p])[0]["source_url"].endswith("/2"))
            p.write_text(line(1, "Test") + line(2, "Test"))
            with self.assertRaises(ValueError):
                geocode(points, [p])

    def test_cancelled(self):
        self.assertEqual(list(services({"data": [{"cancelled": True}]}, "UTC")), [])

    def test_questions(self):
        sim = Dialog(PublicProfile(), {"theme": "art"})
        rt = Runtime("test")
        sim.ask("theme", rt)
        self.assertTrue(sim.ask("theme", rt)["already_answered"])
        self.assertEqual(rt.counts["questions"], 1)
        self.assertEqual(sim.public.themes, ("art",))

    def test_all_planners(self):
        self.assertEqual(set(ARCH), {"workflow", "mas", "single_agent", "blackboard"})

    def test_fresh_dataset_if_present(self):
        for path in HOME.glob("*/dataset.json"):
            if (path.parent / "locate.json").is_file() and (
                path.parent / "inputs.json"
            ).is_file():
                check_inputs(path.parent)

    def test_real_artifacts_if_present(self):
        from .trip import replay

        runs = list(HOME.glob("*/live.json"))
        if not runs:
            self.skipTest("local live runs unavailable")
        for path in runs:
            if (path.parent / "checks.json").exists():
                check_inputs(HOME / load(path)["dataset"])
                self.assertEqual(replay(path.parent), load(path.parent / "checks.json"))
