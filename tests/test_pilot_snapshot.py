import tomllib
import unittest
from dataclasses import replace
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.catalog import load_catalogs, load_configured_dataset, verify_location_links
from src.catalog_excel import scratch
from src.checks.trip import calculate_cost, validate_trip
from src.pilot_import import _cell, _minor, _read_book, import_snapshot
from src.runtime import Runtime
from src.schedules import materialize_schedule
from src.schemas import SchemaError, parse_event, parse_plan, parse_price, parse_scenario
from src.tools import ToolRegistry
from tests.fixtures import event, make_dataset


ROOT = Path(__file__).resolve().parents[1]
CONFIG = ROOT / "configs/helsinki.toml"
SOURCE = ROOT / "data/editable/helsinki"
SNAPSHOT = ROOT / "data/helsinki/snapshot"
SAT, SUN = date(2026, 12, 19), date(2026, 12, 20)


def helsinki_zone():
    try:
        return ZoneInfo("Europe/Helsinki")
    except ZoneInfoNotFoundError as exc:
        raise unittest.SkipTest("Install the timezone extra for IANA Europe/Helsinki") from exc


class ScheduleTests(unittest.TestCase):
    def setUp(self):
        self.zone = helsinki_zone()

    def schedule(self, value):
        return materialize_schedule(value, SAT, SUN, self.zone)

    def test_unknown_closed_exceptions_and_split_hours(self):
        self.assertEqual(["unknown", "unknown"], [r.status for r in self.schedule(None)])
        days = self.schedule({"weekly": {"sat": None, "sun": []}, "exceptions": {
            "2026-12-19": [["10:00", "12:00"], ["13:00", "24:00"]]}})
        self.assertEqual(["open", "closed"], [x.status for x in days])
        self.assertEqual(2, len(days[0].intervals))
        self.assertEqual("2026-12-20T00:00:00+02:00", days[0].intervals[1].end_at.isoformat())
        self.assertIsNone(self.schedule({"exceptions": {"2026-12-19": None}})[0].intervals)

    def test_midnight_and_next_date_exception(self):
        weekly = {"sat": [["22:00", "02:00"]]}
        sat, sun = self.schedule({"weekly": weekly})
        self.assertEqual("2026-12-20T02:00:00+02:00", sat.intervals[0].end_at.isoformat())
        self.assertEqual("2026-12-20T00:00:00+02:00", sun.intervals[0].start_at.isoformat())
        sat, sun = self.schedule({"weekly": weekly, "exceptions": {"2026-12-20": []}})
        self.assertEqual(0, sat.intervals[0].end_at.hour)
        self.assertEqual("closed", sun.status)

    def test_invalid_or_overlapping_intervals(self):
        invalid = [
            {"sat": [["24:00", "02:00"]]}, {"sat": [["23:00", "23:00"]]},
            {"sat": [["10:00", "12:00"], ["11:00", "14:00"]]},
            {"sat": [["23:00", "02:00"]], "sun": [["01:00", "10:00"]]},
            {"sun": [["23:00", "02:00"]], "mon": [["01:00", "10:00"]]},
        ]
        for value in invalid:
            with self.subTest(value=value), self.assertRaises(SchemaError):
                self.schedule({"weekly": value})

    def test_dst_offsets_and_ambiguous_clocks(self):
        july = date(2026, 7, 4)
        value = {"weekly": {"sat": [["10:00", "18:00"]]}}
        day, = materialize_schedule(value, july, july, self.zone)
        self.assertTrue(day.intervals[0].start_at.isoformat().endswith("+03:00"))
        october = date(2026, 10, 25)
        with self.assertRaisesRegex(SchemaError, "ambiguous"):
            materialize_schedule({"weekly": {"sun": [["03:30", "10:00"]]}}, october, october, self.zone)


class ImportValidationTests(unittest.TestCase):
    def test_nullable_types_and_exact_minor_currency(self):
        self.assertIsNone(_cell("stays", "rating", " null ", None))
        self.assertIsNone(_cell("places", "visit_type", None, None))
        self.assertIs(_cell("stays", "free_cancellation", False, None), False)
        self.assertEqual(1830, _minor(18.3))
        for value in (True, -3, 0.001, "12.30", float("nan")):
            with self.subTest(value=value), self.assertRaises(ValueError):
                _minor(value)
        for currency in ("EUR", "RUB"):
            raw = dict(amount_minor=None, currency=currency, price_unit="adult_ticket", price_kind="unknown",
                       includes_mandatory_fees=None)
            self.assertIsNone(parse_price(raw, "price").amount_minor)
            with self.assertRaises(SchemaError):
                parse_price({**raw, "amount_minor": 0}, "price")
            self.assertEqual(0, parse_price({**raw, "amount_minor": 0, "price_kind": "free"}, "price").amount_minor)
        with self.assertRaises(SchemaError):
            parse_price({**raw, "currency": "USD"}, "price")

    def test_strict_cell_errors_report_actual_field(self):
        try:
            from openpyxl import Workbook
        except ImportError as exc:
            self.skipTest(str(exc))
        from src.pilot_import import HEADERS
        with scratch(ROOT / "tests/.tmp") as directory:
            path = directory / "locations_catalog.xlsx"
            book = Workbook()
            book.active.title = "Locations"
            book.active.append(HEADERS["locations"].split())
            book.active.append(["a", "A", "place", "Helsinki", "Address", True, 24.9, "https://example.org", "2026-12-11"])
            book.save(path)
            with self.assertRaisesRegex(SchemaError, r"locations_catalog\.xlsx:Locations!2\.latitude"):
                _read_book(path, "locations", None)


class PilotSnapshotTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        helsinki_zone()
        cls.dataset = load_configured_dataset(CONFIG)

    def test_all_catalogs_references_fares_and_legacy_loader(self):
        data = self.dataset
        self.assertEqual(484, data.manifest["total_records"])
        self.assertEqual(470, verify_location_links(data.catalogs, data.locations))
        self.assertEqual({"places": 40, "food": 40, "stays": 146, "transport": 122, "transfers": 0},
                         {kind: len(doc.items) for kind, doc in load_catalogs(SNAPSHOT).items()})
        self.assertEqual(40, len(data.fares.items))
        ab = next(f for f in data.fares.items if f.id == "hsl_ab_single")
        self.assertEqual((330, 80, date(2026, 6, 2)), (ab.price.amount_minor, ab.validity_minutes, ab.valid_from))
        self.assertIn(ab, data.fares.applicable("A", SAT, ticket_type="single", required_minutes=80))
        self.assertNotIn(ab, data.fares.applicable("AB", SAT, required_minutes=81))
        self.assertFalse(data.fares.applicable("ABCDE", date(2026, 6, 1)))
        legacy = load_configured_dataset(ROOT / "configs/nizhny_novgorod.toml")
        self.assertEqual(load_catalogs(ROOT / "data/snapshot"), legacy.catalogs)
        self.assertTrue(legacy.catalogs["transfers"].items)
        self.assertEqual("RUB", legacy.catalogs["stays"].items[0].price.currency)

    def test_reference_failure_and_source_values(self):
        data = self.dataset
        stay = data.catalogs["stays"].items[0]
        self.assertIsNone(stay.source.original_fields["rating"])
        self.assertIsNone(stay.source.original_fields["genius_eligibility"])
        self.assertEqual("unknown", stay.availability_status)
        self.assertNotIn("?", stay.source.source_url)
        broken = replace(stay, source=replace(stay.source, original_fields={"location_id": "missing"}))
        bad_docs = {**data.catalogs, "stays": replace(data.catalogs["stays"], items=[broken])}
        with self.assertRaisesRegex(SchemaError, "unknown Locations ID.*missing"):
            verify_location_links(bad_docs, data.locations)

    def test_import_reproduces_snapshot_and_never_mutates_sources(self):
        if not (SOURCE / "stays_catalog.xlsx").is_file():
            self.skipTest("Local original Booking workbook required for replay")
        try:
            import openpyxl
        except ImportError as exc:
            self.skipTest(str(exc))
        inputs = {path: path.read_bytes() for path in SOURCE.glob("*.xlsx")}
        with scratch(ROOT / "tests/.tmp") as temporary:
            config = tomllib.loads(CONFIG.read_text(encoding="utf-8"))
            a, b = temporary / "first", temporary / "second"
            first = import_snapshot(SOURCE, a, config)
            self.assertEqual(first, import_snapshot(SOURCE, b, config))
            self.assertEqual(first, import_snapshot(SOURCE, SNAPSHOT, config, check=True))
            self.assertEqual({f.name: f.read_bytes() for f in a.iterdir()}, {f.name: f.read_bytes() for f in b.iterdir()})
            self.assertEqual(inputs, {p: p.read_bytes() for p in inputs})
            (b / "food.json").write_text("{}", encoding="utf-8")
            with self.assertRaisesRegex(ValueError, "SHA-256"):
                load_catalogs(b)

    def test_existing_tools_and_eur_total_use_offer_scope(self):
        docs = self.dataset.catalogs
        stay = docs["stays"].items[0]
        ride = docs["transport"].items[0]
        self.assertEqual((6200, 1830), (stay.price.amount_minor, ride.price.amount_minor))
        case = make_dataset()
        request = case["scenario"]
        del request["budget_kopecks"]
        request.update(snapshot_id=self.dataset.manifest["dataset_id"], timezone="Europe/Helsinki", origin_city="Tampere",
                       destination_city="Helsinki", start_date=SAT.isoformat(), end_date=SUN.isoformat(), budget_minor=None,
                       currency="EUR")
        request = parse_scenario(request)
        registry = ToolRegistry(docs, request, Runtime("dataset-test"))
        item = registry.execute("get_item", {"id": stay.id})
        self.assertEqual(6200, item["price"]["amount_minor"])
        self.assertNotIn("amount_kopecks", item["price"])
        plan = case["plan"]
        plan.update(snapshot_id=request.snapshot_id, timezone=request.timezone,
                    selected_stay={"reference_id": stay.id, "rooms": 1, "nights": 1},
                    items=[event("e1", "transport", ride.id, ride.departure_at.isoformat(), ride.arrival_at.isoformat()) | {"quantity": 2}])
        plan = parse_plan(plan)
        result = calculate_cost(docs, request, plan)
        self.assertEqual([6200, 3660], [line["cost_minor"] for line in result["lines"]])
        self.assertEqual(9860, result["estimate_minor"])
        self.assertIsNone(result["total_minor"])
        wrong_scope = calculate_cost(docs, replace(request, adults=3), plan)
        self.assertIn("STAY_OFFER_SCOPE", {v["code"] for v in wrong_scope["violations"]})
        wrong_currency = calculate_cost(docs, replace(request, currency="RUB"), plan)
        self.assertIn("INVALID_PRICE_UNIT", {v["code"] for v in wrong_currency["violations"]})
        overnight = next(r for r in docs["transport"].items if r.direction == "return" and r.arrival_at.date() > r.departure_at.date())
        return_event = event("e2", "transport", overnight.id, overnight.departure_at.isoformat(), overnight.arrival_at.isoformat())
        plan = replace(plan, items=[*plan.items, parse_event(return_event | {"quantity": 2, "day": 2}, "return")])
        report = validate_trip(docs, request, plan)
        feasibility = next(c for c in report.checks if c.name == "trip_feasibility")
        self.assertNotIn("TRIP_DATES", {v.code for v in feasibility.violations})
