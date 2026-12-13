"""Offline checks. No external input, browser or model."""

import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zoneinfo import ZoneInfo

from live import common
from live.agent import discover, record
from live.browser import guard, public_url, snapshot
from live.draft import build_event, compose, verified


class LiveTests(unittest.TestCase):
    def test_control(self):
        for label in (
            "Add from 33 €",
            "Book now",
            "Buy ticket",
            "Confirm search",
            "Payment details",
            "Sign in",
            "Subscribe",
            "Add to cart",
            "Accept all",
            "CAPTCHA",
            "Pay now",
        ):
            with self.subTest(label=label), self.assertRaises(ValueError):
                guard("click", "e7", "", [f'button "{label}" [ref=e7]'])
        guard("click", "e4", "", ['button "Search" [ref=e4]'])
        guard("fill", "e5", "Oslo", ['textbox "Destination" [ref=e5]'])
        for field in ("Password", "Phone", "E-mail"):
            with self.assertRaises(ValueError):
                guard("fill", "e1", "test", [f'textbox "{field}" [ref=e1]'])

    def test_address(self):
        self.assertEqual(
            public_url("https://example.com/a?sid=a#x"), "https://example.com/a"
        )
        for s in (
            "file:///x",
            "https://127.0.0.1/",
            "https://abc.local/",
            "https://me@example.com",
            "https://example.com:8888",
            "https://example.com/pay",
            "http://example.com",
        ):
            with self.assertRaises(ValueError):
                public_url(s)

    def test_evidence(self):
        page = {
            "url": "https://example.com/",
            "checked_at": common.utc(),
            "blocked": False,
            "error": "",
            "lines": ["visible"],
        }
        with TemporaryDirectory(dir=common.ROOT) as work:
            d = Path(work)
            proof = snapshot(d, page)
            self.assertEqual(verified(d, proof), page)
            self.assertEqual(
                record(d, "foods", page, proof, [1], "")["quotes"], ["visible"]
            )
            for index in ([], [0], [2], [-1], [True]):
                with self.assertRaises(ValueError):
                    record(d, "foods", page, proof, index, "")
            page["blocked"] = True
            with self.assertRaises(ValueError):
                record(d, "foods", page, proof, [1], "")
            common.save(d / proof["file"], page)
            with self.assertRaises(ValueError):
                verified(d, proof)

    def test_reserve(self):
        with (
            TemporaryDirectory(dir=common.ROOT) as work,
            patch.object(common, "HOME", Path(work)),
            patch.object(common, "client"),
        ):
            with common.funded(common.session(), ".15") as (_, rt):
                with (
                    self.assertRaises(ValueError),
                    common.funded(common.session(), ".06"),
                ):
                    self.fail()
                rt.consume("llm_attempts")
            with self.assertRaises(ValueError), common.funded(common.session(), ".06"):
                self.fail()

    def test_search_cleanup(self):
        class Failed:
            def generate(self, *args):
                raise ValueError()

        llm, rt = Failed(), Failed()
        with self.assertRaises(ValueError):
            discover(llm, rt, "query")
        self.assertFalse(llm.search or rt.search)

    def test_draft(self):
        item = {
            "kind": "places",
            "id": "id",
            "name": "name",
            "excluded": False,
            "coordinates": None,
            "source": {"original_fields": {"2": "9am to 5pm"}},
        }
        row = {
            "id": "id",
            "start": "2027-01-08T11:00",
            "end": "2027-01-08T12:00",
            "opening": "09:00",
            "closing": "17:00",
            "mode": "",
        }
        plan = {
            "zone": "UTC",
            "events": [
                row,
                row,
                dict(row, id="missing"),
                dict(row, end="2027-01-08T18:00"),
            ],
            "adults": 1,
            "question": "",
        }
        result = compose(None, {"id": item}, plan)
        self.assertEqual(len(result["timeline"]), 1)
        self.assertEqual(len(result["warnings"]), 3)
        self.assertEqual(result["status"], "unverified_draft")
        for changed in (
            {"excluded": True},
            {"kind": "stays"},
            {"kind": "transport"},
            {"kind": "fares"},
        ):
            with self.assertRaises(ValueError):
                build_event(row, item | changed, ZoneInfo("UTC"), None, 1, 1)

    def test_room_scope(self):
        item = {
            "kind": "stays",
            "id": "id",
            "name": "name",
            "excluded": False,
            "source": {"original_fields": {"4": "Dec 19, 2026 - Dec 20, 2026"}},
        }
        row = {"start": "2026-12-19T22:30", "end": "2026-12-20T08:30"}
        event, status = build_event(row, item, ZoneInfo("UTC"), None, 2, 1)
        self.assertEqual((event.type, status), ("rest", "unverified"))
        with self.assertRaises(ValueError):
            build_event(
                dict(row, end="2026-12-21T08:30"), item, ZoneInfo("UTC"), None, 2, 1
            )

    def test_daylight_saving_gap(self):
        item = {"kind": "places", "excluded": False}
        row = {"start": "2026-03-29T02:30", "end": "2026-03-29T04:30"}
        with self.assertRaisesRegex(ValueError, "Ambiguous"):
            build_event(row, item, ZoneInfo("Europe/Paris"), None, 1, 1)


if __name__ == "__main__":
    unittest.main()
