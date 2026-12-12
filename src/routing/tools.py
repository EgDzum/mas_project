"""Common planner-tool definitions and compact Valhalla results."""

from datetime import datetime
import math
from zoneinfo import ZoneInfo

from ..contracts import jsonable
from .client import meter_routing
from .evidence import MODES
from .exceptions import InvalidRequest, RoutingError, UnsupportedOperation
from .hsl import calculate_fares
from .models import ActualMode, RouteOptions, RouteRequest, RouteStatus


def _object(props, *, nullable=False):
    return {"type": ["object", "null"] if nullable else "object", "properties": props,
            "required": list(props), "additionalProperties": False}


ID = {"type": "string", "minLength": 1, "maxLength": 128}
MODE = {"type": "string", "enum": list(MODES)}
OPTIONS = _object({
    **{k: {"type": ["integer", "null"], "minimum": 0} for k in (
        "max_walking_distance_m", "max_continuous_walking_distance_m", "max_walking_duration_seconds")},
    **{k: {"type": ["number", "null"], "minimum": 0, "maximum": 1} for k in ("use_bus", "use_rail", "use_transfers")},
}, nullable=True)


def _array(items, maximum):
    return {"type": "array", "items": items, "minItems": 1, "maxItems": maximum}


PAIR = dict(origin_id=ID, destination_id=ID,
            departure_datetime={"type": "string", "description": "ISO 8601 with offset, at an exact minute"}, options=OPTIONS)
SCHEMAS = {
    "get_route": (_object(PAIR | {"mode": MODE}), "Save a dated city route. Copy route_id and physical origin/destination IDs to a transfer event. Car is a driving route."),
    "compare_routes": (_object(PAIR | {"modes": _array(MODE, 3)}), "Compare up to three distinct modes. Each result has its own status."),
    "get_route_matrix": (_object({"origin_ids": _array(ID, 8), "destination_ids": _array(ID, 8),
                                  "mode": {"type": "string", "enum": ["walk", "car"]}}), "Undated shortlist only. At most 64 pairs. No saved routes."),
    "get_route_details": (_object({"route_id": ID}), "Read saved route evidence without returning geometry."),
    "calculate_transport_fare": (_object({"route_ids": _array(ID, 16)}), "Price a sequence of saved routes for the scenario's adults. Unknown evidence gives an unknown total."),
}


def _validate(value, schema, path="arguments"):
    kinds = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
    actual = {type(None): "null", str: "string", int: "integer", float: "number", list: "array", dict: "object"}.get(type(value))
    if actual not in kinds and not (actual == "integer" and "number" in kinds):
        raise InvalidRequest(f"{path}: expected {' or '.join(kinds)}")
    if value is None:
        return
    if "enum" in schema and value not in schema["enum"]:
        raise InvalidRequest(f"{path}: unsupported value")
    if actual == "object":
        if set(value) != set(schema["required"]):
            raise InvalidRequest(f"{path}: expected exactly {', '.join(schema['required'])}")
        for key, rule in schema["properties"].items():
            _validate(value[key], rule, f"{path}.{key}")
    elif actual == "array":
        if not schema["minItems"] <= len(value) <= schema["maxItems"]:
            raise InvalidRequest(f"{path}: invalid array size")
        for i, item in enumerate(value):
            _validate(item, schema["items"], f"{path}[{i}]")
        if len(set(value)) != len(value):
            raise InvalidRequest(f"{path}: entries must be distinct")
    elif actual in {"number", "integer"}:
        if (actual == "number" and not math.isfinite(value) or value < schema.get("minimum", value)
                or value > schema.get("maximum", value)):
            raise InvalidRequest(f"{path}: number outside supported bounds")
    elif not value or value != value.strip() or len(value) > schema.get("maxLength", 64):
        raise InvalidRequest(f"{path}: empty, padded or overlong string")


def _public_mode(mode):
    return {value: key for key, value in MODES.items()}.get(mode, str(mode))


def compact(route):
    def stop(value):
        if value is None:
            return None
        return jsonable(value)

    walking = route.actual_mode == ActualMode.PEDESTRIAN and route.status in {RouteStatus.OK, RouteStatus.WALK_ONLY}
    return jsonable({"route_id": route.route_id, "origin_id": route.origin_id, "destination_id": route.destination_id,
                     "requested_mode": _public_mode(route.requested_mode), "actual_mode": _public_mode(route.actual_mode),
                     "departure_datetime": route.departure_at, "arrival_datetime": route.arrival_at,
                     "duration_seconds": route.duration_seconds, "duration_minutes": route.duration_minutes,
                     "distance_meters": route.distance_m, "walking_distance_meters": route.walking_distance_m,
                     "walking_duration_seconds": route.walking_duration_seconds,
                     "maximum_continuous_walking_distance": route.max_continuous_walking_distance_m,
                     "transfers_count": route.transfers, "status": route.status, "diagnostics": route.diagnostics,
                     "fare_status": "no_fare" if walking else "requires_evidence",
                     "transit_segments": [{"line_id": s.line_id, "line_name": s.line_name, "mode": s.transport_type,
                                           "boarding": stop(s.boarding), "alighting": stop(s.alighting),
                                           "remain_on": s.remain_on} for s in route.transit_segments],
                     "provenance": route.provenance})


def _time(value, request):
    try:
        parsed = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError as exc:
        raise InvalidRequest("departure_datetime must be ISO 8601 with an offset") from exc
    if "T" not in value or parsed.utcoffset() is None or parsed.second or parsed.microsecond:
        raise InvalidRequest("departure_datetime must have an offset and an exact minute")
    local = parsed.astimezone(ZoneInfo(request.timezone))
    if not request.start_date <= local.date() <= request.end_date:
        raise InvalidRequest("departure_datetime is outside the scenario dates")
    return local


def routing_tool(name, arguments, service, evidence, runtime, request):
    if name == "get_route_matrix" and isinstance(arguments, dict) and arguments.get("mode") == "public_transport":
        raise UnsupportedOperation("Valhalla does not offer multimodal matrices")
    _validate(arguments, SCHEMAS[name][0])
    with meter_routing(runtime):
        if name == "get_route_details":
            return compact(evidence.resolve(arguments["route_id"]))
        if name == "calculate_transport_fare":
            routes = [evidence.resolve(id) for id in arguments["route_ids"]]
            zone = ZoneInfo(request.timezone)
            if any(r.departure_at is None or not request.start_date <= r.departure_at.astimezone(zone).date() <= request.end_date
                   for r in routes):
                raise InvalidRequest("Saved route is outside the scenario dates")
            return calculate_fares(routes, evidence.fares, request.adults)
        if name == "get_route_matrix":
            value = service.get_route_matrix(arguments["origin_ids"], arguments["destination_ids"], MODES[arguments["mode"]])
            evidence.check_provenance(value.provenance)
            return jsonable({"status": "ok", "preselection_only": True, "mode": arguments["mode"],
                             "origin_ids": value.origin_ids, "destination_ids": value.destination_ids,
                             "cells": value.cells, "provenance": value.provenance})
        start, end = arguments["origin_id"], arguments["destination_id"]
        if start == end:
            raise InvalidRequest("Route endpoints must be distinct")
        departure = _time(arguments["departure_datetime"], request)
        options = RouteOptions(**(arguments["options"] or {}))
        if name == "get_route":
            saved = service.get_route(RouteRequest(start, end, MODES[arguments["mode"]], departure, options))
            return compact(evidence.resolve(saved.route_id))
        comparisons = service.compare_routes(start, end, departure_at=departure,
                                             modes=tuple(MODES[m] for m in arguments["modes"]), options=options)
        results = []
        for item in comparisons:
            try:
                result = compact(evidence.resolve(item.route.route_id)) if item.route else None
            except RoutingError as exc:
                results.append({"mode": _public_mode(item.mode), "error": exc.code, "message": str(exc)})
            else:
                results.append({"mode": _public_mode(item.mode), "route": result} if result is not None else
                               {"mode": _public_mode(item.mode), "error": item.status, "message": item.diagnostic})
        return {"results": results}
