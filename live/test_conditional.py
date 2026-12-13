from unittest import TestCase
from pathlib import Path
from types import SimpleNamespace
from zoneinfo import ZoneInfo
from .conditional import dimensions, rail_inventory, install_selection
from .offers import normalize
from .core import schemas
from .common import load
from .revisions import dataset
from src import schemas as frozen


class Conditional(TestCase):
    def test_budget(self):
        for total, expected in [
            (None, "unknown"),
            (180, "within_estimate"),
            (300, "over"),
        ]:
            result = dimensions(
                dict(
                    experimental_total_minor=total,
                    lines=[dict(cost_minor=total or 140)],
                    violations=[],
                    blockers=[],
                ),
                dict(incomplete_data=[]),
                SimpleNamespace(budget_minor=200),
                {},
                [],
            )
            self.assertEqual(result["budget"], expected)
            self.assertEqual(
                result["decision"], "failed" if total == 300 else "conditional"
            )
            self.assertEqual(result["commercial"], "unconfirmed")
            self.assertIs(result["experimental_total_minor"], total)

    def test_rail(self):
        job = Path(__file__).parent / ".local/trial/12558bae6b0e4186"
        if not (job / "catalog-0.json").exists():
            self.skipTest("local Transitous archive absent")
        state = load(job / "catalog-0.json")
        for item, points in rail_inventory(job, state):
            state["catalogs"]["transport"]["items"].append(item)
            for p in points:
                if not any(row["id"] == p["id"] for row in state["locations"]):
                    state["locations"].append(p)
        items = dataset(state).catalogs["transport"].items
        self.assertEqual(len(items), 2)
        self.assertTrue(all(i.price.amount_minor is None for i in items))

    def test_flight_contract(self):
        # Offline fixture, never exported as an offer.
        class Geocoder:
            def __init__(self):
                self.cities = {}

            def __call__(self, key, row):
                self.cities[key] = row["city"]
                return dict(id=key, **row)

            def zone(self, key):
                return ZoneInfo(
                    "Europe/London" if self.cities[key] == "A" else "Europe/Paris"
                )

            def country(self, key):
                return self.cities[key]

        p = dict(
            conditional=True,
            origin="A",
            destination="B",
            timezone="Europe/Paris",
            currency="GBP",
            departure_date="2026-12-18",
            return_date="2026-12-20",
        )
        x = dict(
            document=0,
            name="XX 123",
            mode="flight",
            flight_number="XX 123",
            direction="outbound",
            price="",
            price_quote="",
            from_station="A airport",
            to_station="B airport",
            from_address="",
            to_address="",
            direct_quote="Non-stop",
            services=[],
            departure_at="2026-12-18T10:00+00:00",
            arrival_at="2026-12-18T12:05+01:00",
        )
        docs = [
            dict(
                proof=dict(
                    source_url="https://example.org/", checked_at="2026-12-13T10:00:00Z"
                ),
                lines={
                    1: "XX 123 A airport B airport 18 December 2026 10:00 12:05",
                    2: "Non-stop",
                },
            )
        ]

        def call(row):
            return normalize("transport", row, docs, p, [], [], online=Geocoder())

        raw = call(x)
        item = schemas.parse_transport(raw, "t")
        self.assertEqual(item.mode, "flight")
        self.assertIsNone(item.price.amount_minor)
        with self.assertRaises(ValueError):
            frozen.parse_transport(raw, "t")
        for bad in [
            dict(flight_number="XX 12"),
            dict(direct_quote=""),
            dict(arrival_at="2026-12-18T12:05+00:00"),
        ]:
            with self.assertRaises(ValueError):
                call(x | bad)

    def test_missing_cost_not_cheapest(self):
        install_selection()
        from .core import evaluator_v2 as ev

        a = dict(signature=("a",), cost=None)
        self.assertFalse(ev.duplicate(a, dict(signature=("b",), cost=1), 100, None))
        self.assertFalse(ev.dominates(dict(expense=(None, 0)), dict(expense=(-1, -1))))

    def test_unknown_total_does_not_hide_overspend(self):
        r = dimensions(
            dict(
                experimental_total_minor=None,
                lines=[dict(cost_minor=201)],
                violations=[],
                blockers=[],
            ),
            dict(incomplete_data=[]),
            SimpleNamespace(budget_minor=200),
            {},
            [],
        )
        self.assertEqual((r["decision"], r["budget"]), ("failed", "over"))

    def test_empty_walk_is_not_malformed(self):
        from .routing import parse, RouteNotFound
        from .transitous import plan_params
        from datetime import datetime, timezone
        from unittest.mock import patch

        self.assertEqual(
            plan_params("a", "b", datetime.now(timezone.utc), "WALK")["maxDirectTime"],
            5400,
        )
        with (
            patch("live.routing.checked", return_value={"direct": []}),
            self.assertRaises(RouteNotFound),
        ):
            parse({}, None, None, None, "WALK")

    def test_provider_excerpt(self):
        from .recovery import indexed_page

        c = dict(content="Hotel info", title="Room")
        p = indexed_page(c, "https://example.org", "date", "session", 1)
        self.assertEqual(p["channel"], "indexed_excerpt_not_live_inventory")
        self.assertEqual(p["lines"], ["Room", "Hotel info"])

    def test_local_recheck(self):
        """Technical replay of an actual rejected draft, not an MAS submission."""
        import json
        from datetime import datetime
        from .loop import check, read

        job = Path(__file__).parent / ".local/trial/4ae014e6a9a248b0"
        if not job.exists():
            self.skipTest("Private technical replay not installed")
        from unittest.mock import patch

        self.enterContext(patch("live.revisions.HOME", job.parent))
        state = read(job)
        parent = job.parent / state["recovery"]["parent"]
        self.assertEqual(read(parent)["seal"], state["recovery"]["seal"])
        version = load(job / "recheck.json")["version"]
        with (parent / "events.jsonl").open(encoding="utf8") as events:
            draft = next(
                e["result"]["content"]
                for e in map(json.loads, events)
                if e["kind"] == "tool_result"
                and e["actor"] == "logistics"
                and e["name"] == "read_state"
                and e["result"]["version"] == version
            )
        plans = load(job / "technical-plans.json")
        (plan,) = plans
        items = plan["items"]
        self.assertEqual(
            [i["reference_id"] for i in items if i["type"] == "transport"],
            [draft["transport"]["outbound_id"], draft["transport"]["return_id"]],
        )
        self.assertEqual(
            plan["selected_stay"]["reference_id"], draft["stay"]["offer_id"]
        )
        self.assertEqual(plan["selected_stay"]["rooms"], draft["stay"]["rooms"])
        stops = [
            i for i in items if i["type"] not in ("transport", "transfer", "buffer")
        ]
        for event, stop in zip(stops, draft["stops"], strict=True):
            self.assertEqual(event["type"], stop["kind"])
            self.assertEqual(event["start_at"][:10], stop["day"])
            elapsed = datetime.fromisoformat(event["end_at"]) - datetime.fromisoformat(
                event["start_at"]
            )
            self.assertEqual(elapsed.total_seconds(), 60 * stop["minutes"])
            if stop["offer_id"]:
                self.assertEqual(event["reference_id"], stop["offer_id"])
        self.assertEqual(
            [i["mode"] for i in items if i["type"] == "transfer"],
            [s["mode"] for s in draft["stops"] if s["kind"] != "check_out"]
            + [draft["return_mode"]],
        )
        request = dict(
            load(job / "input.json")["request"],
            snapshot_id=state["manifest"]["dataset_id"],
        )
        results = check(job, state, request, plans)
        self.assertEqual(results, load(job / "technical-validation.json"))
        self.assertEqual(results[0]["live"]["status"], "conditional")
        self.assertIsNone(plan["total_cost_minor"])
