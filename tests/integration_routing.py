"""Opt-in live tests. Run with python -B -m unittest -v tests.integration_routing."""

import unittest
from collections import Counter
from datetime import datetime
from pathlib import Path

from src.routing import (RouteOptions, RouteRequest, RouteStatus, RouteStore, RoutingDataset,
                         RoutingMode, RoutingService, ValhallaClient)
from src.routing.exceptions import RouteNotFound, ScheduleUnavailable, UnknownLocation, UnsupportedOperation

from .routing_support import LOCAL, catalog, location, scratch


TRANSIT = RouteOptions(use_rail=0.9, use_transfers=1)


class CountingClient(ValhallaClient):
    def __init__(self):
        super().__init__(timeout=15, retries=1)
        self.calls = Counter()

    def request(self, action, payload):
        self.calls[action] += 1
        return super().request(action, payload)


def at(day, time):
    return datetime.fromisoformat(f"2026-12-{day}T{time}+02:00")


class LiveRoutingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = cls.enterClassContext(scratch()) / "routes.sqlite"
        # Test both the published HSL boarding points and their landside approaches.
        cls.locations = catalog(location("ferry_market_1030701", 60.167248, 24.955786),
                                location("ferry_island_1520702", 60.149269, 24.983890),
                                location("ferry_market_approach", 60.1672, 24.9556),
                                location("ferry_island_approach", 60.1486, 24.9825),
                                location("outside_osm_test", 0, 0),
                                location("initial_senate_snap_test", 60.1694, 24.9524))
        cls.dataset = RoutingDataset.load(LOCAL / "manifest.json")
        cls.client = CountingClient()
        cls.service = RoutingService(cls.locations, cls.dataset, RouteStore(cls.path), client=cls.client)

    def route(self, day, origin, destination, mode, time, options=RouteOptions()):
        result = self.service.get_route(RouteRequest(origin, destination, mode, at(day, time), options))
        print(f"{day} {time} {mode} {origin}->{destination}: {result.status}, {result.distance_m} m, "
              f"{result.duration_seconds} s, walking {result.walking_distance_m} m, "
              f"longest {result.max_continuous_walking_distance_m} m, transfers {result.transfers}, "
              f"arrival {result.arrival_at.isoformat()}", flush=True)
        for segment in result.transit_segments:
            print(f"  {segment.line_id} {segment.valhalla_type}/{segment.transport_type} "
                  f"{segment.boarding.departure_at} -> {segment.alighting.arrival_at}", flush=True)
        return result

    def test_pilot_routes(self):
        for day in (19, 20):
            with self.subTest(day=day):
                walking = self.route(day, "central", "senate", "pedestrian", "08:00")
                self.assertEqual(walking.walking_distance_m, walking.distance_m)
                driving = self.route(day, "central", "itakeskus", "auto", "08:00")
                self.assertGreater(driving.distance_m, 0)
                self.assertIsNone(driving.taxi_price)
                morning = self.route(day, "central", "itakeskus", "multimodal", "08:00", TRANSIT)
                afternoon = self.route(day, "central", "itakeskus", "multimodal", "13:00", TRANSIT)
                for route in (morning, afternoon):
                    self.assertTrue(route.transit_segments)
                    assumed = any(stop.assumed_schedule for ride in route.transit_segments
                                  for stop in (ride.boarding, ride.alighting))
                    self.assertEqual(route.status, RouteStatus.SCHEDULE_UNVERIFIED if assumed else RouteStatus.OK)
                self.assertNotEqual(morning.transit_segments[0].boarding.departure_at,
                                    afternoon.transit_segments[0].boarding.departure_at)
                transfer = self.route(day, "kannelmaki", "vuosaari", "multimodal", "08:00", TRANSIT)
                self.assertGreaterEqual(transfer.transfers, 1)
                self.assertGreaterEqual(len({segment.line_id for segment in transfer.transit_segments}), 2)

    def test_walking_limits_and_midnight(self):
        limited = self.route(19, "central", "itakeskus", "multimodal", "08:00",
                             RouteOptions(max_walking_distance_m=100, max_continuous_walking_distance_m=100,
                                          use_rail=0.9, use_transfers=1))
        self.assertEqual(limited.status, RouteStatus.WALKING_LIMIT_EXCEEDED)
        self.assertIn("max_walking_distance_m", limited.diagnostics)
        self.assertIn("max_continuous_walking_distance_m", limited.diagnostics)
        overnight = self.route(19, "central", "senate", "pedestrian", "23:55")
        self.assertEqual(overnight.arrival_at.day, 20)
        short = self.route(20, "central", "senate", "multimodal", "13:00")
        self.assertEqual(short.status, RouteStatus.WALK_ONLY)
        self.assertEqual(short.actual_mode, RoutingMode.PEDESTRIAN)

    def test_ferry(self):
        for day in (19, 20):
            with self.subTest(day=day):
                ferry = self.route(day, "ferry_market_approach", "ferry_island_approach", "multimodal", "12:00", TRANSIT)
                self.assertTrue(ferry.has_ferry)
                segment = next(segment for segment in ferry.transit_segments if segment.transport_type == "ferry")
                self.assertEqual(segment.line_id, "hsl_1019")
                self.assertFalse(segment.boarding.assumed_schedule)
                crossing = self.route(day, "ferry_market_1030701", "ferry_island_1520702", "multimodal", "12:00")
                self.assertEqual(crossing.status, RouteStatus.UNSCHEDULED_FERRY)
                self.assertIsNone(crossing.walking_distance_m)
                self.assertFalse(crossing.transit_segments)

    def test_matrices_and_locate(self):
        for mode in (RoutingMode.PEDESTRIAN, RoutingMode.AUTO):
            with self.subTest(mode=mode):
                matrix = self.service.get_route_matrix(["central", "senate"], ["itakeskus", "vuosaari"], mode)
                print(f"{mode} matrix: {matrix.cells}", flush=True)
                self.assertEqual([len(row) for row in matrix.cells], [2, 2])
                self.assertTrue(all(cell.reachable for row in matrix.cells for cell in row))
        location = self.service.validate_location("central")
        self.assertEqual(location.status, "matched")
        print(f"Central snap distance: {location.snap_distance_m:.3f} m", flush=True)
        self.assertEqual(self.service.validate_location("outside_osm_test").status, "unmatched")
        disconnected = self.service.get_route_matrix(["initial_senate_snap_test"], ["itakeskus"], "pedestrian")
        self.assertFalse(disconnected.cells[0][0].reachable)

    def test_persistent_cache_and_comparison(self):
        request = RouteRequest("central", "itakeskus", "multimodal", at(20, "09:00"), TRANSIT)
        first = self.service.get_route(request)
        calls = self.client.calls["route"]
        new_service = RoutingService(self.locations, self.dataset, RouteStore(Path(self.path)), client=self.client)
        self.assertEqual(new_service.get_route(request), first)
        self.assertEqual(self.client.calls["route"], calls)
        self.assertIsNone(first.geometry)
        self.assertTrue(new_service.get_route_details(first.route_id).geometry)
        comparisons = new_service.compare_routes("central", "itakeskus", departure_at=at(20, "09:00"), options=TRANSIT)
        self.assertEqual([item.mode for item in comparisons], list(RoutingMode))
        self.assertTrue(all(item.route is not None for item in comparisons))
        print(f"Cache reused {first.route_id} without a second /route", flush=True)

    def test_errors(self):
        with self.assertRaises(UnknownLocation):
            self.service.get_route(RouteRequest("missing", "central", "pedestrian"))
        with self.assertRaises(UnsupportedOperation):
            self.service.get_route_matrix(["central"], ["senate"], "multimodal")
        with self.assertRaises(ScheduleUnavailable):
            self.route(24, "central", "itakeskus", "multimodal", "08:00")
        with self.assertRaises(RouteNotFound) as error:
            self.service.get_route(RouteRequest("central", "initial_senate_snap_test", "pedestrian"))
        self.assertEqual(error.exception.error_code, 442)
