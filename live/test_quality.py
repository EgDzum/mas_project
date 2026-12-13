import json
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from .coverage import counts, targets
from .common import load, LiveRuntime, Limits
from .loop import Dialog, PublicProfile, read, replay, cycle
from .routing import MotisService
from src.llm import ScriptedClient
from tests.test_simple_mas import replies


class Quality(TestCase):
    def test_targets(self):
        for days in (2, 3, 5):
            t = targets(dict(start_date="2026-03-01", end_date=f"2026-03-0{days}"))
            self.assertEqual(list(t.values()), [3, 3, days + 2, 4 * days, 4 * days])

    def test_verified(self):
        import shutil

        root = Path(__file__).parent / ".local/trial"
        archive = root / "4ae014e6a9a248b0"
        if not archive.exists():
            self.skipTest("local route archive absent")
        self.enterContext(patch("live.revisions.HOME", root))
        job = Path(self.enterContext(TemporaryDirectory(dir=root)))
        for pattern in (
            "rail-*.json",
            "catalog-*.json",
            "current.json",
            "routes.sqlite",
        ):
            for path in archive.glob(pattern):
                shutil.copy(path, job)
        shutil.copytree(archive / "motis", job / "motis")
        state = read(job)
        self.assertEqual(counts(state)["stays"], 1)
        events = [
            json.loads(i)
            for i in (root / state["recovery"]["parent"] / "events.jsonl")
            .read_bytes()
            .splitlines()
        ]

        def calls(*ids):
            return [(events[i]["name"], events[i]["arguments"]) for i in ids]

        draft = events[362]["result"]["content"]
        submit = events[218]["arguments"]
        submit["program"]["stops"] = [
            {k: s[k] for k in submit["program"]["stops"][0]} for s in draft["stops"]
        ]
        submit["program"]["return_mode"] = draft["return_mode"]
        submit["scope"] = "complete"
        pub = dict(
            summary="Test",
            uncertainties=["Unconfirmed availability"],
            versions=["v1.3"],
            topics=[],
            conflicts=[],
        )
        batches = [
            calls(74, 78),
            calls(118),
            calls(127),
            calls(148),
            calls(169, 173),
            calls(196),
            calls(218),
            [("return_proposal", dict(pub, after_review="done"))],
            [("review_candidate", dict(version="v1.3"))],
            [("return_proposal", pub)],
        ]
        request = load(archive / "input.json")["request"]
        rt = LiveRuntime(
            "offline",
            job / "events.jsonl",
            Limits(llm_attempts=40, tools=70, cost_usd=0.15),
            load(Path("configs/pricing.openrouter-flash.json")),
        )

        def exact(service, request):
            for key in service.store.ids():
                r = service.store.get(key)
                if (
                    r.origin_id,
                    r.destination_id,
                    r.requested_mode,
                    r.departure_at,
                ) == (
                    request.origin_id,
                    request.destination_id,
                    request.mode,
                    request.departure_at,
                ):
                    return r
            raise AssertionError("no archived route")

        with patch.object(MotisService, "get_route", exact):
            cycle(
                job,
                state,
                "blackboard",
                request,
                Dialog(PublicProfile(), {}),
                ScriptedClient(replies(batches)),
                rt,
                0,
                1,
            )

        sub = load(job / "final.json")
        self.assertEqual(
            sub["result"]["status"],
            "conditional",
            str(
                [
                    (e["actor"], e.get("name"), str(e.get("result"))[:80])
                    for e in rt.events
                    if e["kind"] == "tool_result"
                ]
            )[-580:],
        )
        self.assertEqual(len(replay(job)), 1)
        self.assertTrue(any(e["kind"] == "verification_receipt" for e in rt.events))

    def test_parallel(self):
        from .coverage import gather
        from .common import save
        from threading import Barrier


        barrier = Barrier(3, timeout=5)
        root = Path(__file__).parent / ".local"
        root.mkdir(exist_ok=True)
        job = Path(self.enterContext(TemporaryDirectory(dir=root)))
        self.enterContext(patch("live.common.HOME", job))

        def scan(d, llm, rt, k, task, steps):
            barrier.wait()
            save(d / (k + "-actions.json"), [])

        def finish(job, state, need, d, llm, rt):
            return state, dict(ids=[])

        self.enterContext(patch("live.coverage.scan", scan))
        self.enterContext(patch("live.loop.finish_capture", finish))
        req = dict(start_date="2026-03-01", end_date="2026-03-03")
        state = dict(
            manifest=dict(
                pilot=dict(
                    destination="Test",
                    departure_date=req["start_date"],
                    return_date=req["end_date"],
                )
            ),
            catalogs={
                k: dict(items=[]) for k in ("food", "places", "stays", "transport")
            },
        )
        state["catalogs"]["transport"]["items"] = [
            dict(mode="train", direction=d, departure_at=str(n), arrival_at=str(n + 1))
            for d in ("outbound", "return")
            for n in range(3)
        ]
        rt = LiveRuntime("offline", limits=Limits(cost_usd=0.15))
        gather(job, state, req, None, rt, 5)
        self.assertEqual(len(load(job / "coverage.json")["waves"]), 6)
