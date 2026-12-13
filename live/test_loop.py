"""Network-free live adapter regressions. Real session checks run when present."""

import json
from datetime import datetime, timezone
from pathlib import Path
from types import SimpleNamespace
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

from src.runtime import Limits
from src.llm import Reply
from src import schemas as frozen
from src.checks import trip as strict
from .common import HOME, ROOT, LiveRuntime, save, load
from .core import schemas
from .core.routing.hsl import calculate_fares, ActualMode, RouteStatus
from .offers import amount, witness_hours, weekly_rows
from .loop import (
    ResearchClient,
    allowed,
    read,
    replay,
    registry,
    PLANNERS,
    Blackboard,
    Dialog,
    PublicProfile,
)
from .region import graph, fares
from .offers import normalize


class Client:
    mode = "test"

    def generate(self, messages, tools, rt, actor, schema=None):
        if actor == "coordinator":
            action = "delegate"
            args = dict(specialist="transport", task="Find tickets", handoff_ids=[])
        else:
            tool = next(t for t in tools if t["name"] == "request_research")
            action = tool["name"]
            args = dict(
                kind=tool["parameters"]["properties"]["kind"]["enum"][0],
                reason="no_match",
                need="Missing evidence",
            )
        calls = [
            dict(
                type="function_call",
                name=action,
                arguments=json.dumps(args),
                call_id="call" + actor,
            )
        ]
        rt.event(actor, "llm_response", output=calls, usage={})
        return Reply(calls)


class LoopTests(TestCase):
    def test_isolation(self):
        self.assertNotIn("GBP", frozen.CURRENCIES)
        self.assertIn("GBP", schemas.CURRENCIES)
        self.assertEqual(strict.calculate_cost.__module__, "src.checks.trip")
        self.assertEqual(
            strict.validate_trip.__globals__["calculate_cost"], strict.calculate_cost
        )

    def test_scope(self):
        t = [dict(name="search_transport")]
        self.assertEqual(allowed("coordinator", t), [])
        self.assertEqual(allowed("transport", t), ["transport"])
        self.assertEqual(allowed("stay", t), ["stays"])
        self.assertFalse(allowed("verification", [dict(name="return_proposal")]))

    def test_money(self):
        self.assertEqual(amount("£12.90", "GBP"), 1290)
        self.assertEqual(amount("42,09 PLN", "PLN"), 4209)
        for text in ("£12.90", "$20", "20", "USD 123.456"):
            with self.assertRaises(ValueError):
                amount(text, "USD")

    def test_hours(self):
        rows = weekly_rows(
            {1: "Saturday–Sunday", 2: "10–17"}, "2026-12-19", "2026-12-20"
        )
        self.assertEqual(len(rows), 2)
        witness_hours(rows[0])
        for bad in (dict(end="18:00"), dict(date="2026-12-21"), dict(quote="10–18")):
            with self.assertRaises(ValueError):
                witness_hours(dict(rows[0], **bad))

    def test_region_without_transit(self):
        with TemporaryDirectory(dir=ROOT / "live") as tmp:
            path = Path(tmp) / "manifest.json"
            save(path, dict(osm={"sha256": "a" * 64}, valhalla={"version": "3.9.3"}))
            self.assertFalse(graph(dict(manifest=path)).imported_service_dates)

    def test_fares(self):
        p = dict(timezone="Europe/London", currency="GBP")
        r = SimpleNamespace(
            route_id="route",
            status=RouteStatus.OK,
            departure_at=datetime(2026, 1, 1, 9, tzinfo=timezone.utc),
            arrival_at=datetime(2026, 1, 1, 10, tzinfo=timezone.utc),
            actual_mode=ActualMode.MULTIMODAL,
        )
        a = SimpleNamespace(assumed_schedule=False, departure_at=r.departure_at)
        b = SimpleNamespace(assumed_schedule=False, arrival_at=r.arrival_at)
        r.transit_segments = [
            SimpleNamespace(boarding=a, alighting=b, operator_id="op", remain_on=False)
        ]
        self.assertIsNone(calculate_fares([r], fares(p, []), 2)["total_minor"])
        products = [
            dict(
                rule="flat_per_boarding",
                currency="GBP",
                amount_minor=250,
                operator_id="op",
                source_url="https://example.org",
                checked_at="2025-12-01T10:00:00Z",
                id="t",
                valid_from="2025-12-01",
                valid_until="2026-01-31",
            )
        ]
        self.assertEqual(
            calculate_fares([r], fares(p, products), 2)["total_minor"], 500
        )
        a.assumed_schedule = True
        self.assertIsNone(calculate_fares([r], fares(p, products), 2)["total_minor"])

    def test_registry_dispatch(self):
        paths = list(HOME.glob("*/final.json"))
        if not paths:
            self.skipTest("local live runs unavailable")
        job = next(p.parent for p in paths if (p.parent / "current.json").exists())
        state = read(job)
        req = load(job / "final.json")["request"]
        for arch in [*PLANNERS, "blackboard"]:
            with self.subTest(architecture=arch):
                rt = LiveRuntime("offline", limits=Limits(cost_usd=0.04))
                with patch(
                    "live.loop.routing",
                    return_value=SimpleNamespace(
                        store=SimpleNamespace(path=job / "routes.sqlite")
                    ),
                ):
                    reg = registry(
                        job, state, arch, rt, req, Dialog(PublicProfile(), {})
                    )
                cl = ResearchClient(Client(), req["currency"], [])
                result = (
                    Blackboard(cl, reg).run()
                    if arch == "blackboard"
                    else PLANNERS[arch]().run(cl, reg)
                )
                self.assertIsNotNone(cl.pending, result.get("explanation"))
                self.assertFalse(result["plans"])
                if arch == "mas":
                    self.assertEqual(cl.pending["actor"], "transport")

    def test_real_replays(self):
        for path in HOME.glob("*/final.json"):
            if (path.parent / "current.json").exists():
                with self.subTest(run=path.parent.name):
                    replay(path.parent)

    def test_source_backed_new_point_and_currency(self):
        # Fabricated unit fixture only. Never published to a live catalog.
        with TemporaryDirectory(dir=ROOT / "live") as tmp:
            path = Path(tmp) / "index.jsonl"
            path.write_text(
                json.dumps(
                    [
                        "node",
                        123,
                        {
                            "name": "Venue",
                            "addr:street": "Road",
                            "addr:housenumber": "1",
                            "addr:city": "City",
                        },
                        [51.5, 0],
                        [],
                    ]
                )
                + "\n"
            )
            docs = [
                dict(
                    proof=dict(
                        source_url="https://example.org",
                        checked_at="2026-01-01T10:00:00Z",
                    ),
                    lines={
                        1: "Venue Road 1",
                        2: "Saturday–Sunday",
                        3: "10–17",
                        4: "Standard £21",
                    },
                )
            ]
            pilot = dict(
                destination="City",
                currency="GBP",
                timezone="Europe/London",
                departure_date="2026-12-19",
                return_date="2026-12-20",
            )
            x = dict(
                document=0,
                name="Venue",
                address="Road 1",
                price="£21",
                price_quote="Standard £21",
                category="museum",
                hours=[],
            )
            loc = []
            item = normalize("places", x, docs, pilot, loc, [path])
            self.assertEqual(item["price"]["currency"], "GBP")
            self.assertEqual(item["id"], loc[0]["id"])
            self.assertEqual(len(item["opening_hours"]), 2)
            self.assertEqual(
                schemas.parse_place(item, "place").price.amount_minor, 2100
            )
            for bad in (dict(price="£2"), dict(price="€21"), dict(address="Elsewhere")):
                with self.assertRaises(ValueError):
                    normalize("places", dict(x, **bad), docs, pilot, loc, [path])

    def test_osm_region_index(self):
        try:
            import osmium

            if not hasattr(osmium, "SimpleHandler"):
                raise ImportError
        except ImportError:
            self.skipTest("Optional regional index builder needs osmium")
        from .osm_index import build
        from hashlib import sha256

        with TemporaryDirectory(dir=ROOT / "live") as tmp:
            d = Path(tmp)
            data = d / "sample.osm"
            data.write_text(
                '<osm version="0.6"><node id="1" lat="50" lon="1"><tag k="entrance" v="main"/></node></osm>'
            )
            save(
                d / "manifest.json",
                dict(osm=dict(sha256=sha256(data.read_bytes()).hexdigest())),
            )
            build(d / "manifest.json", data, d / "points.jsonl")
            self.assertEqual(json.loads((d / "points.jsonl").read_text())[1], 1)
            data.write_text("<osm/>")
            with self.assertRaises(ValueError):
                build(d / "manifest.json", data, d / "other.jsonl")

    def test_chain_integrity(self):
        with TemporaryDirectory(dir=ROOT / "live") as tmp:
            job = Path(tmp)
            save(job / "current.json", dict(revision=0, seal="new"))
            save(job / "catalog-0.json", dict(seal="old", revision=0))
            with self.assertRaises(ValueError):
                read(job)
