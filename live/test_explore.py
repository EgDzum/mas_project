from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from pathlib import Path
from .common import LiveRuntime, Limits, save, load
from .loop import refresh
from .offers import witnessed_date
from .agent import research, KINDS
from contextlib import nullcontext


class Explore(TestCase):
    def setUp(self):
        self.rt = LiveRuntime("test", limits=Limits(llm_attempts=40, cost_usd=0.1))
        self.rt.split(extended=True)

    def test_date_controls(self):
        from .browser import guard

        for line in [
            'button "Depart" [ref=f17e86]:',
            'button "vendredi 18 décembre 2026" [ref=f17e86]: "18"',
            """'button "Selected Range: Sunday 13 December to Friday 18 December 2026, Friday, 18 December 2026 selected" [ref=f17e86]':""",
        ]:
            self.assertEqual(guard("click", "f17e86", "", [line]), line)
            with self.assertRaises(ValueError):
                guard(
                    "click", "f17e86", "", [line.replace('button "', 'button "Book ')]
                )
        with self.assertRaises(ValueError):
            guard("click", "e2", "", ["generic [ref=e2]:"])

    def test_truncated_search(self):
        from .agent import discover
        from .common import LimitExceeded
        from unittest.mock import Mock

        client = Mock(links=["https://stale.example/"])
        client.generate.side_effect = LimitExceeded("finish_reason:length")
        with self.rt.research():
            self.assertEqual(discover(client, self.rt, "search"), [])
            self.assertFalse(client.search or self.rt.search)
            self.assertEqual(client.links, [])
        self.assertFalse(self.rt.web.closed)
        client.generate.side_effect = LimitExceeded("cost_reservation")
        with self.assertRaises(LimitExceeded):
            discover(client, self.rt, "search")

    def test_action_availability(self):
        from .agent import actions

        schema = actions(
            dict(sources={"2": "https://other.example/"}, page=""),
            search_left=False,
            loaded=True,
            waited=True,
        )
        self.assertEqual(schema["properties"]["action"]["enum"], ["finish", "open"])

    def test_calendar(self):
        for date in [
            "18 décembre 2026",
            "Dec 18, 2026",
            "18 December 2026",
            "2026-12-18",
        ]:
            witnessed_date(date, "2026-12-18")
        for date in [
            "18 décembre",
            "12/18/26",
            "18 December 2025",
            "118 December 2026",
        ]:
            with self.assertRaises(ValueError):
                witnessed_date(date, "2026-12-18")

    def test_partial(self):
        with TemporaryDirectory() as work, self.rt.research():
            root = Path(work)
            self.assertEqual(self.rt.limits.llm_attempts, 160)
            state = dict(revision=0, catalogs=dict(transport=dict(items=[])))
            attempts = []

            def run(job, state, need, llm, rt, cap, extra, memory):
                attempts.append(extra)
                d = root / str(len(attempts))
                d.mkdir()
                save(
                    d / "transport-actions.json",
                    [dict(action="open", opened="https://test.example/")],
                )
                direction = ["", "outbound", "return"][len(attempts) - 1]
                if direction:
                    state["catalogs"]["transport"]["items"].append(
                        dict(direction=direction)
                    )
                return state, dict(
                    session=d.name, ids=[direction] if direction else [], errors=[]
                )

            with (
                patch("live.loop.source_attempt", run),
                patch("live.loop.directory", lambda k: root / k),
            ):
                _, report = refresh(
                    root, state, dict(kind="transport"), None, self.rt, 15
                )
            self.assertEqual(report["ids"], ["outbound", "return"])
            self.assertIn("directions: return.", attempts[-1])
            self.assertEqual(
                load(root / "research-transport.json")[0]["hosts"], ["test.example"]
            )
        self.assertEqual(self.rt.limits.llm_attempts, 40)

    def test_blocked(self):
        with TemporaryDirectory() as work, self.rt.research():
            d = Path(work)
            for k in KINDS:
                save(d / (k + ".json"), [])
            steps = iter(
                [
                    ("search", "new"),
                    ("open", "1"),
                    ("open", "2"),
                    ("capture", ""),
                    ("finish", ""),
                ]
            )

            def action(*args):
                act, value = next(steps)
                return dict(
                    action=act,
                    value=value,
                    target="",
                    note="",
                    lines=[1] if act == "capture" else [],
                )

            def visit(act, t, v):
                return dict(
                    blocked="blocked" in v,
                    url=v,
                    checked_at="now",
                    lines=["observed"],
                    error="",
                )

            with (
                patch("live.agent.browser", return_value=nullcontext(visit)),
                patch(
                    "live.agent.discover",
                    return_value=["https://blocked.example/", "https://other.example/"],
                ),
                patch("live.agent.decide", action),
            ):
                rows = research(d, None, self.rt, "transport", "test", 5)
            self.assertEqual(
                [r["proof"]["source_url"] for r in rows], ["https://other.example/"]
            )
