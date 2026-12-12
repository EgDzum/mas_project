import copy
import hashlib
import importlib.util
import io
import json
import unittest
from datetime import date, datetime, timedelta, timezone
from urllib.error import HTTPError, URLError
from unittest.mock import patch
from zipfile import ZipFile
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from src.routing import (Coordinates, LocationCatalog, RouteOptions, RouteRequest, RouteStatus, RouteStore,
                         RoutingDataset, RoutingMode, RoutingService, ValhallaClient)
from src.routing.exceptions import (CatalogError, DatasetMismatch, InvalidRequest, InvalidResponse,
                                    RouteNotFound, ScheduleUnavailable, ServerUnavailable, UnknownLocation,
                                    UnknownRoute, UnsupportedOperation, ValhallaError)
from src.routing.parser import parse_location, parse_matrix, parse_route, parse_status

from .routing_support import FIXTURES, catalog, scratch, smoke


def fixture_dataset(path):
    archive = path / "hsl.zip"
    with ZipFile(archive, "w") as package:
        package.write(FIXTURES / "hsl_routes.csv", "routes.txt")
    gtfs = hashlib.sha256(archive.read_bytes()).hexdigest()
    manifest = path / "manifest.json"
    manifest.write_text(json.dumps({"valhalla": {"version": "3.9.3"}, "osm": {"sha256": "0" * 64},
        "gtfs": {"sha256": gtfs, "path": archive.name,
                 "imported_service_dates": [f"2026-12-{day}" for day in range(10, 24)]}}), encoding="utf-8")
    return manifest


def helsinki_available():
    try:
        ZoneInfo("Europe/Helsinki")
    except ZoneInfoNotFoundError:
        return False
    return True


class ParserTests(unittest.TestCase):
    def setUp(self):
        scratch_dir = self.enterContext(scratch())
        self.dataset = RoutingDataset.load(fixture_dataset(scratch_dir))
        self.data = smoke()
        self.provenance = parse_status(self.data["status"]["response"], self.dataset, transit=True)

    def parsed(self, name, *, body=None, departure=None, mode=None, options=RouteOptions()):
        case = self.data[name]
        payload = case["request"]
        origin, destination = (Coordinates(p["lat"], p["lon"]) for p in payload["locations"])
        if departure is None and "date_time" in payload:
            departure = datetime.fromisoformat(payload["date_time"]["value"] + "+02:00")
        return parse_route(body if body is not None else case["response"],
                           RouteRequest("source", "target", mode or payload["costing"], departure, options),
                           "route_test", origin, destination, self.provenance, self.dataset)

    def test_real_route_metrics(self):
        expected = {
            "route_pedestrian": (922, 656.080, 922, 922, 0),
            "route_auto": (10596, 794.617, 0, 0, 0),
            "route_multimodal_08:00": (10155, 1287.436, 376, 253, 0),
            "route_multimodal_13:00": (10155, 1167.436, 376, 253, 0),
            "route_multimodal_transfer": (22996, 2704.647, 551, 370, 1),
        }
        for name, metrics in expected.items():
            with self.subTest(name=name):
                result = self.parsed(name)
                self.assertEqual((result.distance_m, result.duration_seconds, result.walking_distance_m,
                                  result.max_continuous_walking_distance_m, result.transfers), metrics)
                self.assertTrue(result.geometry)
        direct = self.parsed("route_multimodal_08:00")
        self.assertAlmostEqual(direct.walking_duration_seconds, 266.432, places=3)
        self.assertEqual(direct.duration_minutes, 22)
        self.assertEqual(direct.arrival_at.isoformat(), "2026-12-14T08:21:27.436000+02:00")
        self.assertEqual(direct.transit_segments[0].boarding.departure_at.isoformat(), "2026-12-14T08:05:00+02:00")
        self.assertEqual(direct.transit_segments[0].alighting.arrival_at.minute, 20)
        transfer = self.parsed("route_multimodal_transfer")
        self.assertEqual([(x.line_id, x.valhalla_type, x.transport_type, x.gtfs_route_type)
                          for x in transfer.transit_segments],
                         [("hsl_3001I", "tram", "rail", 109), ("hsl_31M1", "metro", "metro", 1)])
        self.assertIsNone(self.parsed("route_auto").taxi_price)
        self.assertIsNone(self.parsed("route_auto").taxi_available)

    def test_remain_on_does_not_count_as_transfer(self):
        body = copy.deepcopy(self.data["route_multimodal_transfer"]["response"])
        maneuvers = body["trip"]["legs"][0]["maneuvers"]
        second = [m for m in maneuvers if m["travel_mode"] == "transit"][1]
        second["type"] = 32
        result = self.parsed("route_multimodal_transfer", body=body)
        self.assertEqual(result.transfers, 0)
        self.assertTrue(result.transit_segments[1].remain_on)
        second["type"] = 31
        self.assertEqual(self.parsed("route_multimodal_transfer", body=body).transfers, 1)

    def test_walk_only_and_limits(self):
        departure = datetime.fromisoformat("2026-12-19T23:55+02:00")
        result = self.parsed("route_pedestrian", departure=departure, mode="multimodal")
        self.assertEqual(result.actual_mode, RoutingMode.PEDESTRIAN)
        self.assertEqual(result.status, RouteStatus.WALK_ONLY)
        self.assertEqual(result.arrival_at.isoformat(), "2026-12-20T00:05:56.080000+02:00")
        restricted = self.parsed("route_multimodal_transfer", options=RouteOptions(550, 369, 1))
        self.assertEqual(restricted.status, RouteStatus.WALKING_LIMIT_EXCEEDED)
        self.assertEqual(len(restricted.diagnostics), 3)

    def test_assumed_schedule_is_visible_in_result(self):
        body = copy.deepcopy(self.data["route_multimodal_08:00"]["response"])
        maneuvers = body["trip"]["legs"][0]["maneuvers"]
        transit = next(m for m in maneuvers if m["travel_mode"] == "transit")
        transit["transit_info"]["transit_stops"][0]["assumed_schedule"] = True
        route = self.parsed("route_multimodal_08:00", body=body)
        self.assertEqual(route.status, RouteStatus.SCHEDULE_UNVERIFIED)
        self.assertIn("valhalla_assumed_schedule", route.diagnostics)

    def test_invalid_route_and_matrix_values(self):
        body = copy.deepcopy(self.data["route_auto"]["response"])
        body["trip"]["summary"]["time"] = True
        with self.assertRaises(InvalidResponse):
            self.parsed("route_auto", body=body)
        body = copy.deepcopy(self.data["matrix_auto"]["response"])
        args = (("a", "b"), ("c", "d"), RoutingMode.AUTO, self.provenance)
        measured = parse_matrix(body, *args)
        self.assertEqual(measured.cells[0][0].distance_m, 10597)
        body["sources_to_targets"][1][0].update(time=None, distance=None)
        self.assertFalse(parse_matrix(body, *args).cells[1][0].reachable)
        body["sources_to_targets"][1][0]["distance"] = 1
        with self.assertRaises(InvalidResponse):
            parse_matrix(body, *args)

    def test_locate_uses_only_snap_distance_for_diagnostic(self):
        point = Coordinates(60.1719, 24.9414)
        value = [{"edges": [{"correlated_lat": 60.171899, "correlated_lon": 24.941377}]}]
        self.assertEqual(parse_location(value, "x", point, RoutingMode.PEDESTRIAN, 100).status, "matched")
        self.assertEqual(parse_location(value, "x", point, RoutingMode.PEDESTRIAN, 0.1).status, "snap_too_far")
        self.assertEqual(parse_location([{"edges": []}], "x", point, RoutingMode.PEDESTRIAN, 100).status, "unmatched")


class CatalogTests(unittest.TestCase):
    row = {"id": "central", "name": "Central smoke point", "kind": "test_point", "city": "Helsinki",
           "address": "Test coordinate", "latitude": 60.1719, "longitude": 24.9414,
           "source_url": "https://www.hsl.fi/en/hsl/open-data", "checked_at": "2026-12-11"}

    def test_catalog_json_and_bad_input(self):
        with scratch() as directory:
            path = directory / "locations.json"
            for records in ([self.row, self.row], [{**self.row, "latitude": 91}], [{**self.row, "city": ""}]):
                path.write_text(json.dumps(records), encoding="utf-8")
                with self.assertRaises(CatalogError):
                    LocationCatalog.load(path)
            path.write_text(json.dumps([self.row]), encoding="utf-8")
            result = LocationCatalog.load(path)
            self.assertEqual(result.resolve("central").coordinates.latitude, 60.1719)
            with self.assertRaises(UnknownLocation):
                result.resolve("CENTRAL")

    @unittest.skipUnless(importlib.util.find_spec("openpyxl"), "Optional Excel editor dependency")
    def test_catalog_excel(self):
        from openpyxl import Workbook

        with scratch() as directory:
            path = directory / "locations.xlsx"
            workbook = Workbook()
            sheet = workbook.active
            sheet.title = "locations"
            sheet.append(list(self.row))
            sheet.append(list(self.row.values()))
            workbook.save(path)
            self.assertEqual(LocationCatalog.load(path).resolve("central").checked_at, date(2026, 12, 11))
            sheet["F2"] = "=1+1"
            workbook.save(path)
            workbook.close()
            with self.assertRaises(CatalogError):
                LocationCatalog.load(path)

    def test_dataset_rejects_an_archive_without_matching_hash(self):
        with scratch() as directory:
            manifest = fixture_dataset(directory)
            (directory / "hsl.zip").write_bytes(b"corrupt")
            with self.assertRaises(DatasetMismatch):
                RoutingDataset.load(manifest)


class HttpTests(unittest.TestCase):
    def test_retries_temporary_errors_and_validates_body(self):
        client = ValhallaClient(retries=2, retry_delay=0)
        with patch.object(client._opener, "open", side_effect=[URLError("temporary"), io.BytesIO(b'{"ok":true}')]) as call:
            self.assertEqual(client.request("route", {}), {"ok": True})
            self.assertEqual(call.call_count, 2)
        with patch.object(client._opener, "open", side_effect=URLError("offline")) as call:
            with self.assertRaises(ServerUnavailable):
                client.request("route", {})
            self.assertEqual(call.call_count, 3)
        with patch.object(client._opener, "open", return_value=io.BytesIO(b'{"time":NaN}')):
            with self.assertRaises(InvalidResponse):
                client.request("route", {})

    def test_http_400_and_route_not_found_are_not_retried(self):
        client = ValhallaClient(retries=2)
        valhalla_response = json.dumps(smoke()["invalid_costing"]["response"]).encode()
        for payload, expected, code in ((valhalla_response, ValhallaError, 125),
                                        (b'{"error_code":442,"error":"No path"}', RouteNotFound, 442)):
            error = HTTPError("http://127.0.0.1:8002/route", 400, "Bad Request", {}, io.BytesIO(payload))
            with patch.object(client._opener, "open", side_effect=error) as call:
                with self.assertRaises(expected) as ctx:
                    client.request("route", {})
                self.assertEqual(ctx.exception.error_code, code)
                self.assertEqual(call.call_count, 1)


@unittest.skipUnless(helsinki_available(), "Optional timezone data required on Windows")
class ServiceTests(unittest.TestCase):
    def setUp(self):
        path = self.enterContext(scratch())
        self.fixture = smoke()
        self.dataset = RoutingDataset.load(fixture_dataset(path))
        self.store_path = path / "stored.sqlite"
        self.client = ValhallaClient()
        self.service = RoutingService(catalog(), self.dataset, RouteStore(self.store_path), client=self.client)

    def test_route_cache_and_offline_details(self):
        data = self.fixture
        departure = datetime.fromisoformat("2026-12-19T08:00+02:00")
        request = RouteRequest("central", "senate", "pedestrian", departure)
        with patch.object(self.client, "request", side_effect=lambda action, payload: data[
                "status" if action == "status" else "route_pedestrian"]["response"]) as calls:
            first = self.service.get_route(request)
            identical = RouteRequest("central", "senate", "pedestrian", departure.astimezone(timezone.utc))
            self.assertEqual(first, self.service.get_route(identical))
            shifted = RouteRequest("central", "senate", "pedestrian", departure + timedelta(minutes=1))
            self.assertNotEqual(first.route_id, self.service.get_route(shifted).route_id)
            reverse = RouteRequest("senate", "central", "pedestrian", departure)
            self.assertNotEqual(first.route_id, self.service.get_route(reverse).route_id)
            limited = RouteRequest("central", "senate", "pedestrian", departure, RouteOptions(100))
            self.assertNotEqual(first.route_id, self.service.get_route(limited).route_id)
            self.assertEqual(sum(call.args[0] == "route" for call in calls.call_args_list), 4)
        self.assertIsNone(first.geometry)
        self.assertTrue(RouteStore(self.store_path).get(first.route_id).geometry)
        with patch.object(self.client, "request", side_effect=AssertionError("Details must be offline")):
            self.assertEqual(first, self.service.get_route_details(first.route_id, include_geometry=False))

    def test_refuses_missing_locations_expired_dates_and_multimodal_matrix(self):
        with patch.object(self.client, "request", side_effect=AssertionError("No HTTP expected")):
            with self.assertRaises(UnsupportedOperation):
                self.service.get_route_matrix(["central"], ["senate"], "multimodal")
            with self.assertRaises(UnknownLocation):
                self.service.get_route(RouteRequest("missing", "senate", "pedestrian"))
            with self.assertRaises(UnknownRoute):
                self.service.get_route_details("route_missing")
            with self.assertRaises(ScheduleUnavailable):
                self.service.get_route(RouteRequest("central", "senate", "multimodal",
                                                   datetime.fromisoformat("2026-12-24T00:00+02:00")))
            with self.assertRaises(InvalidRequest):
                self.service.get_route(RouteRequest("central", "senate", "pedestrian",
                                                   datetime.fromisoformat("2026-10-25T03:30+03:00")))
            with self.assertRaises(InvalidRequest):
                self.service.get_route(RouteRequest("central", "senate", "pedestrian",
                                                   datetime.fromisoformat("2026-12-19T08:30:01+02:00")))

    def test_series_keeps_multimodal_checks_and_exact_transfer(self):
        case = self.fixture["route_multimodal_transfer"]
        departure = datetime.fromisoformat(case["request"]["date_time"]["value"] + "+02:00")
        status = self.fixture["status"]["response"]
        responses = [status, self.fixture["route_pedestrian"]["response"], status,
                     status, case["response"], status]
        with patch.object(self.client, "request", side_effect=responses) as calls, self.service.route_series():
            self.service.get_route(RouteRequest("central", "senate", "pedestrian"))
            route = self.service.get_route(RouteRequest("kannelmaki", "vuosaari", "multimodal", departure))
        self.assertEqual(1, route.transfers)
        self.assertEqual(["status", "route", "status"] * 2, [c.args[0] for c in calls.call_args_list])

    def test_changed_graph_is_detected_before_persisting(self):
        status = self.fixture["status"]["response"]
        changed = {**status, "tileset_last_modified": status["tileset_last_modified"] + 1}
        with patch.object(self.client, "request", side_effect=[status, self.fixture["route_auto"]["response"], changed]):
            with self.assertRaises(DatasetMismatch):
                self.service.get_route(RouteRequest("central", "itakeskus", "auto"))
