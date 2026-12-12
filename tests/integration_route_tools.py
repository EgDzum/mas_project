"""Opt-in end-to-end city routing with real Helsinki catalog IDs and no LLM."""

import json
import unittest
from datetime import datetime

from src.catalog import load_configured_dataset
from src.checks import calculate_cost
from src.checks.dynamic_routes import validate_city_fragment
from src.contracts import jsonable
from src.routing.evidence import RouteEvidence, open_routing
from src.routing.store import RouteStore
from src.runtime import Runtime
from src.schemas import parse_plan, parse_scenario
from src.tools import ToolRegistry
from tests.routing_support import LOCAL, ROOT, scratch


MAIN = "hsl_kauppatori_ferry_approach"
ISLAND = "hsl_suomenlinna_ferry_approach"
MARKET = "hel_place_032"
MUSEUM = "hel_place_018"
STATION = "station_helsinki_central"


def pilot_request(dataset, *, walking=90):
    p = dataset.manifest["pilot"]
    return parse_scenario({"id": "helsinki-routing-control", "snapshot_id": dataset.manifest["dataset_id"],
                           "schema_version": "0.2.0", "is_template": False, "timezone": p["timezone"],
                           "origin_city": p["origin"], "destination_city": p["destination"],
                           "start_date": p["departure_date"], "end_date": p["return_date"], "adults": p["adults"],
                           "nights": p["nights"], "currency": p["currency"], "budget_minor": 15000,
                           "preferences": {"pace": "normal", "interests": []}, "notes": None,
                           "constraints": {"required_place_ids": [], "max_walking_minutes_per_day": walking,
                                           "min_departure_buffer_minutes": 0}})


def stamp(day, minute):
    return f"2026-12-{day}T{minute}+02:00"


def transfer(result, number, day, *, end=None):
    return {"id": f"city-{number}", "type": "transfer", "day": day - 18, "quantity": 2,
            "label": "Saved city transfer", "reference_id": result["route_id"], "origin_id": result["origin_id"],
            "destination_id": result["destination_id"], "mode": result["requested_mode"],
            "start_at": result["departure_datetime"], "end_at": end or result["arrival_datetime"]}


class LiveRouteTools(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = cls.enterClassContext(scratch()) / "routes.sqlite"
        cls.dataset = load_configured_dataset(ROOT / "configs/helsinki.toml")
        cls.service, cls.evidence = open_routing(cls.dataset, LOCAL / "manifest.json", cls.path,
                                                 access_path=ROOT / "data/helsinki/routing_access.json")
        cls.request = pilot_request(cls.dataset)

    def setUp(self):
        self.runtime = Runtime(self.id())
        self.tools = ToolRegistry(self.dataset.catalogs, self.request, self.runtime,
                                  routing=self.service, route_evidence=self.evidence)

    def route(self, day, start, end, mode, when):
        result = self.tools.execute("get_route", {"origin_id": start, "destination_id": end, "mode": mode,
                    "departure_datetime": stamp(day, when), "options": None})
        print(day, start, end, mode, when, {k: result[k] for k in (
            "status", "distance_meters", "duration_seconds", "transfers_count", "arrival_datetime", "error", "error_code") if k in result})
        return result

    def test_all_catalogs_both_days_matrix_compare_and_cache(self):
        stay = next(row for row in self.dataset.catalogs["stays"].items if row.location_id == "hel_stay_loc_003")
        for day in (19, 20):
            for start, end, when in ((STATION, stay.location_id, "09:00"), (stay.location_id, "hel_food_003", "09:20"),
                                     ("hel_food_003", "hel_place_001", "09:40")):
                result = self.route(day, start, end, "walk", when)
                self.assertEqual("ok", result["status"])
                self.assertEqual(result, self.tools.execute("get_route_details", {"route_id": result["route_id"]}))
        a = self.route(19, STATION, stay.location_id, "walk", "09:00")
        self.assertEqual(a["route_id"], self.route(19, STATION, stay.location_id, "walk", "09:00")["route_id"])
        self.assertGreater(self.runtime.counts["route_cache_hits"], 0)
        self.assertGreater(self.runtime.counts["valhalla_http_attempts"], self.runtime.counts["route_cache_hits"])
        matrix = self.tools.execute("get_route_matrix", {"origin_ids": [STATION], "destination_ids": ["hel_place_001"], "mode": "walk"})
        self.assertTrue(matrix["preselection_only"])
        self.assertNotIn("route_id", matrix)
        print("MATRIX", json.dumps(matrix))
        compare = self.tools.execute("compare_routes", {"origin_id": STATION, "destination_id": "hel_food_022",
                                     "departure_datetime": stamp(20, "08:00"), "modes": ["walk", "car", "public_transport"], "options": None})
        self.assertEqual(["walk", "car", "public_transport"], [v["mode"] for v in compare["results"]])
        self.assertTrue(compare["results"][-1]["route"]["transit_segments"])
        print("COMPARE", json.dumps([{k: row["route"][k] for k in ("requested_mode", "status", "distance_meters", "duration_seconds")}
                                     if "route" in row else row for row in compare["results"]]))

    def test_ferry_442_explicit_access_and_ticket_reuse(self):
        for day in (19, 20):
            direct = self.route(day, MARKET, MUSEUM, "public_transport", "12:45")
            self.assertEqual(("route_not_found", 442), (direct["error"], direct["error_code"]))
            first = self.route(day, MAIN, MUSEUM, "public_transport", "12:45")
            foot = self.route(day, MUSEUM, ISLAND, "walk", "13:25")
            last = self.route(day, ISLAND, MAIN, "public_transport", "13:40")
            result = self.tools.execute("calculate_transport_fare", {"route_ids": [first["route_id"], foot["route_id"], last["route_id"]]})
            self.assertEqual(("ok", 660, 1), (result["status"], result["total_minor"], len(result["tickets"])))
            self.assertEqual(2, len(result["tickets"][0]["route_ids"]))
            independent = RouteEvidence(RouteStore(self.path, read_only=True), self.evidence.locations, self.evidence.manifest, self.evidence.fares)
            items = [transfer(row, i, day) for i, row in enumerate((first, foot, last), 1)]
            validated = validate_city_fragment(self.dataset.catalogs, self.request, independent, MAIN, items)
            self.assertEqual(("passed", 660), (validated["status"], validated["total_minor"]))
            plan = parse_plan({"schema_version": "0.2.0", "id": "fare-accounting-control", "snapshot_id": self.request.snapshot_id,
                               "scenario_id": self.request.id, "is_template": False, "timezone": self.request.timezone,
                               "selected_stay": {"reference_id": "hel_stay_001", "rooms": 1, "nights": 1},
                               "total_cost_minor": None, "validation_status": "not_checked", "unresolved_items": [],
                               "items": items})
            costs = calculate_cost(self.dataset.catalogs, self.request, plan, route_evidence=independent)
            self.assertEqual(660, sum(line["cost_minor"] for line in costs["lines"] if line["label"] == "HSL ticket"))
            self.assertIsNone(costs["total_minor"])  # saved hotel quote is not confirmed as the full price
            self.save_replay(f"hsl-ferry-check-{day}.json", independent, MAIN, items, validated)
            print("HSL", day, json.dumps(result))

    def test_control_fragment_with_two_real_visits(self):
        day = 19
        first = self.route(day, STATION, "hel_place_017", "walk", "10:50")
        second = self.route(day, "hel_place_017", "hel_place_016", "walk", "11:50")
        self.assertLess(datetime.fromisoformat(first["arrival_datetime"]), datetime.fromisoformat(stamp(day, "11:05")))
        self.assertLess(datetime.fromisoformat(second["arrival_datetime"]), datetime.fromisoformat(stamp(day, "12:00")))
        def visit(id, key, start, end):
            return {"id": id, "day": 1, "type": "visit", "reference_id": key, "quantity": 2, "label": "Catalog visit",
                    "start_at": stamp(day, start), "end_at": stamp(day, end)}
        plan = [transfer(first, 1, day), visit("v1", "hel_place_017", "11:05", "11:50"),
                transfer(second, 2, day), visit("v2", "hel_place_016", "12:00", "12:45")]
        evidence = RouteEvidence(RouteStore(self.path, read_only=True), self.evidence.locations, self.evidence.manifest, self.evidence.fares)
        report = validate_city_fragment(self.dataset.catalogs, self.request, evidence, STATION, plan)
        self.assertEqual(("passed", 0), (report["status"], report["total_minor"]), report)
        print("CONTROL", json.dumps({"items": plan, "report": report}))
        self.save_replay("city-fragment-check.json", evidence, STATION, plan, report)

    def save_replay(self, filename, evidence, start, items, report):
        control_store = RouteStore(LOCAL / "city-fragment-routes.sqlite")
        for item in items:
            if item["type"] == "transfer":
                control_store.save(evidence.resolve(item["reference_id"]))
        (LOCAL / filename).write_text(json.dumps({"scenario": jsonable(self.request), "start_location_id": start,
            "items": items, "report": report}, indent=2), encoding="utf-8")
