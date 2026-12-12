"""Architecture-independent public routing operations."""

from __future__ import annotations

from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import replace
from datetime import datetime, timezone
from math import isfinite
from pathlib import Path
from threading import Lock
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from ..contracts import digest
from .client import ValhallaClient, routing_meter
from .dataset import RoutingDataset
from .exceptions import (DatasetMismatch, InvalidRequest, RouteNotFound, RoutingError,
                         ScheduleUnavailable, UnknownRoute, UnsupportedOperation)
from .locations import LocationCatalog
from .models import (Coordinates, LocationValidation, MatrixResult, Provenance, RouteComparison,
                     RouteOptions, RouteRequest, RouteResult, RoutingMode)
from .parser import parse_location, parse_matrix, parse_route, parse_status
from .store import RouteStore


# Increment when the route request contract or normalization changes.
ROUTE_VERSION = 2


def route_identity(request, origin, destination, provenance, city, timezone_name):
    return "route_" + digest({"version": ROUTE_VERSION, "request": request,
                              "origin": origin, "destination": destination, "provenance": provenance,
                              "city": city, "timezone": timezone_name})


def _mode(value: RoutingMode | str) -> RoutingMode:
    try:
        return RoutingMode(value)
    except ValueError as exc:
        raise InvalidRequest(f"Unknown routing mode: {value!r}") from exc


class RoutingService:
    def __init__(self, locations: LocationCatalog, dataset: RoutingDataset, store: RouteStore, *,
                 client: ValhallaClient | None = None, city: str = "Helsinki",
                 timezone_name: str = "Europe/Helsinki", tileset_last_modified: int | None = None) -> None:
        if not isinstance(city, str) or not city.strip():
            raise InvalidRequest("city must be a nonempty string")
        try:
            self.timezone = ZoneInfo(timezone_name)
        except (ZoneInfoNotFoundError, ValueError, TypeError) as exc:
            raise InvalidRequest(f"Timezone {timezone_name!r} is unavailable. On Windows install the timezone extra.") from exc
        self.city = city
        self.locations = locations
        self.dataset = dataset
        self.store = store
        self.client = client if client is not None else ValhallaClient()
        self.tileset_last_modified = tileset_last_modified
        self._graph: Provenance | None = None
        self._graph_lock = Lock()
        self._boundary = ContextVar("route_boundary", default=None)

    @contextmanager
    def route_series(self):
        """One sequential calculation. Share only adjacent successful road checks."""
        token = self._boundary.set(False)
        try:
            yield
        finally:
            self._boundary.reset(token)

    @classmethod
    def from_files(cls, locations_path: str | Path, manifest_path: str | Path, store_path: str | Path,
                   **options) -> RoutingService:
        return cls(LocationCatalog.load(locations_path), RoutingDataset.load(manifest_path), RouteStore(store_path),
                   **options)

    def _provenance(self, mode: RoutingMode) -> Provenance:
        status = self.client.request("status", {"verbose": True})
        provenance = parse_status(status, self.dataset, transit=mode == RoutingMode.MULTIMODAL)
        if self.tileset_last_modified is not None and provenance.tileset_last_modified != self.tileset_last_modified:
            raise DatasetMismatch("Running Valhalla tileset differs from the snapshot")
        with self._graph_lock:
            if self._graph is not None and provenance != self._graph:
                raise DatasetMismatch("The Valhalla graph changed. Open a new routing service with the matching manifest.")
            self._graph = provenance
        return provenance

    def _coordinates(self, location_id: str) -> Coordinates:
        location = self.locations.resolve(location_id)
        if location.city.casefold() != self.city.casefold():
            raise InvalidRequest(f"Location {location_id!r} belongs to {location.city!r}, expected {self.city!r}")
        return location.coordinates

    def _departure(self, request: RouteRequest) -> datetime | None:
        departure = request.departure_at
        if departure is None:
            return None
        utc = departure.astimezone(timezone.utc)
        if utc.astimezone(departure.tzinfo).replace(tzinfo=None) != departure.replace(tzinfo=None):
            raise InvalidRequest("Departure time does not exist in its input time zone")
        local = utc.astimezone(self.timezone)
        if local.second or local.microsecond:
            raise InvalidRequest("Valhalla departure requests require an exact local minute")
        if local.replace(fold=0).utcoffset() != local.replace(fold=1).utcoffset():
            raise InvalidRequest("Valhalla cannot disambiguate a repeated local departure minute")
        if request.mode == RoutingMode.MULTIMODAL and local.date() not in self.dataset.imported_service_dates:
            raise ScheduleUnavailable(f"{local.date()} is outside the imported GTFS service dates")
        return local

    def get_route(self, request: RouteRequest) -> RouteResult:
        if not isinstance(request, RouteRequest):
            raise InvalidRequest("get_route requires a RouteRequest")
        origin = self._coordinates(request.origin_id)
        destination = self._coordinates(request.destination_id)
        departure = self._departure(request)
        request = replace(request, departure_at=departure)
        # A previous post-check can serve as the next pre-check. Consume it
        # before I/O, so a failed operation never leaves an unchecked boundary.
        boundary = self._boundary.get()
        road = request.mode != RoutingMode.MULTIMODAL
        if boundary is not None:
            self._boundary.set(False)
        shared = boundary == request.mode and road and self._graph is not None
        provenance = self._graph if shared else self._provenance(request.mode)
        route_id = route_identity(request, origin, destination, provenance, self.city, self.timezone.key)
        route = self.store.get(route_id)
        if route is None:
            payload = {"locations": [origin.to_valhalla(), destination.to_valhalla()],
                       "costing": request.mode, "units": "kilometers"}
            if departure is not None:
                payload["date_time"] = {"type": 1, "value": departure.strftime("%Y-%m-%dT%H:%M")}
            preferences = request.options.transit_preferences()
            if preferences:
                payload["costing_options"] = {"transit": preferences}
            response = self.client.request("route", payload)
            self._provenance(request.mode)
            route = self.store.save(parse_route(response, request, route_id, origin, destination,
                                                provenance, self.dataset))
            if boundary is not None and road:
                self._boundary.set(request.mode)
        else:
            if shared:  # no post-route check on a store hit
                self._provenance(request.mode)
            if (meter := routing_meter.get()) is not None:
                meter.routing_cache_hit()
        return replace(route, geometry=None)

    def compare_routes(self, origin_id: str, destination_id: str, *, departure_at: datetime | None = None,
                       modes: tuple[RoutingMode | str, ...] = tuple(RoutingMode),
                       options: RouteOptions = RouteOptions()) -> tuple[RouteComparison, ...]:
        if not isinstance(modes, (tuple, list)) or not modes:
            raise InvalidRequest("Provide at least one mode to compare")
        if not isinstance(options, RouteOptions):
            raise InvalidRequest("options must be RouteOptions")
        selected = tuple(_mode(mode) for mode in modes)
        if len(set(selected)) != len(selected):
            raise InvalidRequest("Modes must be unique when comparing routes")
        road_options = replace(options, use_transfers=None, use_rail=None, use_bus=None)
        results = []
        for mode in selected:
            try:
                request = RouteRequest(origin_id, destination_id, mode, departure_at,
                                       options if mode == RoutingMode.MULTIMODAL else road_options)
                route = self.get_route(request)
                results.append(RouteComparison(mode, route.status, route))
            except RoutingError as exc:
                results.append(RouteComparison(mode, exc.code, diagnostic=str(exc)))
        return tuple(results)

    def get_route_matrix(self, origin_ids: tuple[str, ...] | list[str], destination_ids: tuple[str, ...] | list[str],
                         mode: RoutingMode | str) -> MatrixResult:
        mode = _mode(mode)
        if mode == RoutingMode.MULTIMODAL:
            raise UnsupportedOperation("Valhalla has no multimodal source-to-target matrix")
        if (not isinstance(origin_ids, (list, tuple)) or not origin_ids
                or not isinstance(destination_ids, (list, tuple)) or not destination_ids):
            raise InvalidRequest("Matrix requires nonempty origin and destination ID sequences")
        origins, destinations = tuple(origin_ids), tuple(destination_ids)
        sources = [self._coordinates(item).to_valhalla() for item in origins]
        targets = [self._coordinates(item).to_valhalla() for item in destinations]
        provenance = self._provenance(mode)
        response = self.client.request("sources_to_targets", {"costing": mode, "sources": sources,
                                       "targets": targets, "units": "kilometers", "verbose": True})
        self._provenance(mode)
        return parse_matrix(response, origins, destinations, mode, provenance)

    def get_route_details(self, route_id: str, *, include_geometry: bool = True) -> RouteResult:
        if not isinstance(route_id, str) or not route_id:
            raise InvalidRequest("Provide a route ID")
        result = self.store.get(route_id)
        if result is None:
            raise UnknownRoute(f"Route ID is absent from the store: {route_id!r}")
        return result if include_geometry else replace(result, geometry=None)

    def validate_location(self, location_id: str, mode: RoutingMode | str = RoutingMode.PEDESTRIAN, *,
                          max_snap_distance_m: float = 100) -> LocationValidation:
        mode = _mode(mode)
        if (type(max_snap_distance_m) not in (int, float) or not isfinite(max_snap_distance_m)
                or max_snap_distance_m <= 0):
            raise InvalidRequest("max_snap_distance_m must be positive and finite")
        coordinates = self._coordinates(location_id)
        self._provenance(mode)
        try:
            result = self.client.request("locate", {"locations": [coordinates.to_valhalla()], "costing": mode})
        except RouteNotFound as exc:
            return LocationValidation(location_id, coordinates, mode, "unmatched", diagnostic=str(exc))
        self._provenance(mode)
        return parse_location(result, location_id, coordinates, mode, max_snap_distance_m)
