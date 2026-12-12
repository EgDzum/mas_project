"""Normalize Valhalla responses into the routing contracts."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from math import asin, cos, fsum, isfinite, radians, sin, sqrt

from .dataset import GTFS_TYPES, RoutingDataset
from .exceptions import DatasetMismatch, InvalidRequest, InvalidResponse
from .models import (ActualMode, Coordinates, LocationValidation, MatrixCell, MatrixResult, Provenance,
                     RouteRequest, RouteResult, RouteStatus, RoutingMode, TransitSegment, TransitStop)


# Valhalla's directions.proto maneuver types for getting on or staying on transit.
BOARD_TRANSIT = 30
TRANSFER_TRANSIT = 31
REMAIN_ON_TRANSIT = 32


def _object(value: object, path: str) -> dict:
    if not isinstance(value, dict):
        raise InvalidResponse(f"{path}: expected an object")
    return value


def _array(value: object, path: str) -> list:
    if not isinstance(value, list):
        raise InvalidResponse(f"{path}: expected an array")
    return value


def _number(value: object, path: str) -> float:
    try:
        if type(value) in (float, int) and isfinite(value) and value >= 0:
            return float(value)
    except OverflowError:
        pass
    raise InvalidResponse(f"{path}: expected a finite nonnegative number")


def _integer(value: object, path: str) -> int:
    if type(value) is not int or value < 0:
        raise InvalidResponse(f"{path}: expected a nonnegative integer")
    return value


def _length(value: object, path: str) -> Decimal:
    return Decimal(str(_number(value, path)))


def _meters(kilometers: Decimal) -> int:
    return int((kilometers * 1000).to_integral_value(rounding=ROUND_HALF_UP))


def _optional_text(value: object, path: str) -> str | None:
    if value is not None and not isinstance(value, str):
        raise InvalidResponse(f"{path}: expected a string or null")
    return value or None


def _timestamp(value: object, path: str) -> datetime | None:
    text = _optional_text(value, path)
    if text is None:
        return None
    try:
        result = datetime.fromisoformat(text)
        if result.utcoffset() is not None:
            return result
    except ValueError:
        pass
    raise InvalidResponse(f"{path}: expected ISO datetime with UTC offset")


def parse_status(value: object, dataset: RoutingDataset, *, transit: bool = False) -> Provenance:
    body = _object(value, "/status")
    version = _optional_text(body.get("version"), "/status.version")
    if version != dataset.valhalla_version:
        raise DatasetMismatch(f"Expected Valhalla {dataset.valhalla_version}, got {version or 'no version'}")
    tile_timestamp = _integer(body.get("tileset_last_modified"), "/status.tileset_last_modified")
    if not tile_timestamp or body.get("has_tiles") is not True:
        raise DatasetMismatch("Valhalla has no loaded routing graph")
    if transit and (body.get("has_transit_tiles") is not True or body.get("has_timezones") is not True):
        raise DatasetMismatch("Valhalla has no loaded transit graph or timezone database")
    changeset = body.get("osm_changeset")
    if changeset is not None:
        changeset = _integer(changeset, "/status.osm_changeset")
    return Provenance(version, tile_timestamp, changeset, dataset.osm_sha256, dataset.gtfs_sha256)


def _stop(value: object, path: str) -> TransitStop:
    body = _object(value, path)
    assumed = body.get("assumed_schedule")
    if assumed is not None and type(assumed) is not bool:
        raise InvalidResponse(f"{path}.assumed_schedule: expected boolean or null")
    return TransitStop(_optional_text(body.get("onestop_id"), path), _optional_text(body.get("name"), path),
                       _timestamp(body.get("arrival_date_time"), path),
                       _timestamp(body.get("departure_date_time"), path), assumed)


def _segment(maneuver: dict, kind: int, dataset: RoutingDataset, path: str) -> TransitSegment:
    info = _object(maneuver.get("transit_info", {}), f"{path}.transit_info")
    stops = _array(info.get("transit_stops", []), f"{path}.transit_info.transit_stops")
    parsed_stops = tuple(_stop(stop, f"{path}.transit_stops[{i}]") for i, stop in enumerate(stops))
    boarding = parsed_stops[0] if parsed_stops else None
    alighting = parsed_stops[-1] if len(parsed_stops) >= 2 else None
    line = _optional_text(info.get("onestop_id"), f"{path}.onestop_id")
    raw_type = _optional_text(maneuver.get("travel_type"), f"{path}.travel_type")
    route_type = dataset.route_types.get(line) if line else None
    return TransitSegment(line, _optional_text(info.get("short_name"), f"{path}.short_name"), raw_type,
                          GTFS_TYPES.get(route_type), route_type, boarding, alighting, kind == REMAIN_ON_TRANSIT,
                          tuple(stop.stop_id for stop in parsed_stops), _optional_text(info.get("operator_onestop_id"), path))


def parse_route(value: object, request: RouteRequest, route_id: str, origin: Coordinates,
                destination: Coordinates, provenance: Provenance, dataset: RoutingDataset) -> RouteResult:
    body = _object(value, "/route")
    trip = _object(body.get("trip"), "trip")
    if _integer(trip.get("status"), "trip.status") != 0 or trip.get("units") != "kilometers":
        raise InvalidResponse("trip: expected a successful route in kilometers")
    summary = _object(trip.get("summary"), "trip.summary")
    duration = _number(summary.get("time"), "trip.summary.time")
    distance = _length(summary.get("length"), "trip.summary.length")
    has_ferry = summary.get("has_ferry", False)
    if type(has_ferry) is not bool:
        raise InvalidResponse("trip.summary.has_ferry: expected boolean")
    legs = _array(trip.get("legs"), "trip.legs")
    if not legs:
        raise InvalidResponse("trip.legs: no route legs")

    shapes = []
    segments = []
    modes = set()
    walked = continuous = longest = Decimal(0)
    walking_times = []
    boardings = 0
    for leg_index, item in enumerate(legs):
        path = f"trip.legs[{leg_index}]"
        leg = _object(item, path)
        shape = _optional_text(leg.get("shape"), f"{path}.shape")
        if shape is None:
            raise InvalidResponse(f"{path}.shape: missing route geometry")
        shapes.append(shape)
        maneuvers = _array(leg.get("maneuvers"), f"{path}.maneuvers")
        if not maneuvers:
            raise InvalidResponse(f"{path}.maneuvers: no maneuvers")
        for index, item in enumerate(maneuvers):
            location = f"{path}.maneuvers[{index}]"
            maneuver = _object(item, location)
            mode = _optional_text(maneuver.get("travel_mode"), f"{location}.travel_mode")
            if mode not in {"pedestrian", "transit", "drive"}:
                raise InvalidResponse(f"{location}: unexpected travel_mode {mode!r}")
            kind = _integer(maneuver.get("type"), f"{location}.type")
            length = _length(maneuver.get("length"), f"{location}.length")
            time = _number(maneuver.get("time"), f"{location}.time")
            modes.add(mode)
            if mode == "pedestrian":
                walked += length
                continuous += length
                longest = max(longest, continuous)
                walking_times.append(time)
            else:
                continuous = Decimal(0)
            if mode == "transit":
                if kind not in {BOARD_TRANSIT, TRANSFER_TRANSIT, REMAIN_ON_TRANSIT}:
                    raise InvalidResponse(f"{location}: unexpected transit maneuver {kind}")
                if kind == REMAIN_ON_TRANSIT and not boardings:
                    raise InvalidResponse(f"{location}: remain-on maneuver without a boarding")
                if kind != REMAIN_ON_TRANSIT:
                    boardings += 1
                segments.append(_segment(maneuver, kind, dataset, location))

    requested = request.mode
    allowed = {RoutingMode.PEDESTRIAN: {"pedestrian"}, RoutingMode.AUTO: {"drive"},
               RoutingMode.MULTIMODAL: {"pedestrian", "transit"}}[requested]
    if not modes <= allowed:
        raise InvalidResponse("Route travel modes do not match the requested costing")
    actual = ActualMode.PEDESTRIAN if modes == {"pedestrian"} else ActualMode(requested)
    walking_duration = fsum(walking_times)
    if actual == ActualMode.PEDESTRIAN:
        walked = longest = distance
        walking_duration = duration
    walked_m, longest_m = _meters(walked), _meters(longest)
    diagnostics = []
    status = RouteStatus.OK
    if has_ferry:
        # A road-graph ferry can be embedded in a foot maneuver. Its length and time
        # cannot be separated from walking using the route response alone.
        if actual == ActualMode.PEDESTRIAN:
            actual = ActualMode.OSM_FERRY
        if "pedestrian" in modes:
            walked_m = longest_m = walking_duration = None
        status = RouteStatus.UNSCHEDULED_FERRY
        diagnostics.append("osm_ferry_schedule_unavailable")
    elif requested == RoutingMode.MULTIMODAL and actual == ActualMode.PEDESTRIAN:
        status = RouteStatus.WALK_ONLY
        diagnostics.append("multimodal_returned_pedestrian_only")
    options = request.options
    limits = ((options.max_walking_distance_m, walked_m, "max_walking_distance_m"),
              (options.max_continuous_walking_distance_m, longest_m, "max_continuous_walking_distance_m"),
              (options.max_walking_duration_seconds, walking_duration, "max_walking_duration_seconds"))
    for limit, actual_value, name in limits:
        if limit is not None and actual_value is None:
            diagnostics.append(f"{name}_unverified")
        elif limit is not None and actual_value > limit:
            status = RouteStatus.WALKING_LIMIT_EXCEEDED
            diagnostics.append(name)
    if any(segment.transport_type is None for segment in segments):
        diagnostics.append("unclassified_gtfs_transport_type")
    incomplete_times = any(segment.boarding is None or segment.boarding.departure_at is None
                           or segment.alighting is None or segment.alighting.arrival_at is None
                           for segment in segments)
    if incomplete_times:
        diagnostics.append("incomplete_transit_stop_times")
    stops = [stop for segment in segments for stop in (segment.boarding, segment.alighting) if stop is not None]
    if any(stop.assumed_schedule is True for stop in stops):
        diagnostics.append("valhalla_assumed_schedule")
    if any(stop.assumed_schedule is None for stop in stops):
        diagnostics.append("missing_transit_schedule_flag")
    if status == RouteStatus.OK and (incomplete_times or any(stop.assumed_schedule is not False for stop in stops)):
        status = RouteStatus.SCHEDULE_UNVERIFIED
    departure = request.departure_at
    arrival = None
    if departure is not None:
        try:
            arrival = (departure.astimezone(timezone.utc) + timedelta(seconds=duration)).astimezone(departure.tzinfo)
        except OverflowError as exc:
            raise InvalidResponse("trip.summary.time: arrival outside datetime range") from exc
    return RouteResult(route_id, request.origin_id, request.destination_id, origin, destination, requested,
                       actual, departure, arrival, duration, _meters(distance), walked_m, longest_m,
                       walking_duration, max(0, boardings - 1), tuple(segments),
                       has_ferry or any(segment.transport_type == "ferry" for segment in segments),
                       provenance, options, status, tuple(diagnostics), tuple(shapes))


def parse_matrix(value: object, origins: tuple[str, ...], destinations: tuple[str, ...], mode: RoutingMode,
                 provenance: Provenance) -> MatrixResult:
    body = _object(value, "/sources_to_targets")
    rows = _array(body.get("sources_to_targets"), "sources_to_targets")
    if body.get("units") != "kilometers" or len(rows) != len(origins):
        raise InvalidResponse("Matrix row count or units do not match the request")
    cells = []
    for i, row in enumerate(rows):
        if len(_array(row, f"matrix[{i}]")) != len(destinations):
            raise InvalidResponse(f"matrix[{i}]: unexpected column count")
        result = []
        for j, entry in enumerate(row):
            label = f"matrix[{i}][{j}]"
            cell = _object(entry, label)
            if (_integer(cell.get("from_index"), label), _integer(cell.get("to_index"), label)) != (i, j):
                raise InvalidResponse(f"{label}: incorrect matrix indices")
            if "distance" not in cell or "time" not in cell:
                raise InvalidResponse(f"{label}: missing distance or time")
            distance, duration = cell["distance"], cell["time"]
            result.append(MatrixCell(None, None) if distance is None and duration is None else
                          MatrixCell(_meters(_length(distance, label)), _number(duration, label)))
        cells.append(tuple(result))
    return MatrixResult(origins, destinations, mode, tuple(cells), provenance)


def parse_location(value: object, location_id: str, coordinates: Coordinates, mode: RoutingMode,
                   max_snap_distance_m: float) -> LocationValidation:
    locations = _array(value, "/locate")
    if len(locations) != 1:
        raise InvalidResponse("/locate: expected one location result")
    edges = _array(_object(locations[0], "/locate[0]").get("edges"), "/locate[0].edges")
    if not edges:
        return LocationValidation(location_id, coordinates, mode, "unmatched", diagnostic="No graph edge found")
    candidates = []
    latitude = radians(coordinates.latitude)
    for item in edges:
        edge = _object(item, "/locate.edge")
        try:
            snapped = Coordinates(edge.get("correlated_lat"), edge.get("correlated_lon"))
        except InvalidRequest as exc:
            raise InvalidResponse("/locate.edge: invalid correlated coordinates") from exc
        # Great-circle distance is only a diagnostic for the input-to-edge snap.
        target_lat = radians(snapped.latitude)
        delta_lon = radians(snapped.longitude - coordinates.longitude)
        haversine = sin((target_lat - latitude) / 2)**2 + cos(latitude) * cos(target_lat) * sin(delta_lon / 2)**2
        candidates.append((12_742_000 * asin(sqrt(min(1.0, haversine))), snapped))
    distance, snapped = min(candidates, key=lambda candidate: candidate[0])
    if distance > max_snap_distance_m:
        return LocationValidation(location_id, coordinates, mode, "snap_too_far", snapped, distance,
                                  f"Closest graph candidate exceeds {max_snap_distance_m:g} m")
    return LocationValidation(location_id, coordinates, mode, "matched", snapped, distance)
