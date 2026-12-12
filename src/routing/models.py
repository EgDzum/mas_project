"""Typed public contracts for local city routing."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum
from math import ceil

from .exceptions import InvalidRequest


class RoutingMode(StrEnum):
    PEDESTRIAN = "pedestrian"
    AUTO = "auto"
    MULTIMODAL = "multimodal"


class ActualMode(StrEnum):
    PEDESTRIAN = "pedestrian"
    AUTO = "auto"
    MULTIMODAL = "multimodal"
    OSM_FERRY = "osm_ferry"


class RouteStatus(StrEnum):
    OK = "ok"
    WALK_ONLY = "walk_only"
    WALKING_LIMIT_EXCEEDED = "walking_limit_exceeded"
    SCHEDULE_UNVERIFIED = "schedule_unverified"
    UNSCHEDULED_FERRY = "unscheduled_ferry"


@dataclass(frozen=True)
class Coordinates:
    latitude: float
    longitude: float

    def __post_init__(self) -> None:
        for value, bound in ((self.latitude, 90), (self.longitude, 180)):
            if type(value) not in (int, float) or not -bound <= value <= bound:
                raise InvalidRequest("Coordinates must be finite numbers in WGS84 bounds")
        # Equivalent Excel integers and JSON floats should produce the same cache key.
        object.__setattr__(self, "latitude", float(self.latitude) or 0.0)
        object.__setattr__(self, "longitude", float(self.longitude) or 0.0)

    def to_valhalla(self) -> dict[str, float]:
        return {"lat": self.latitude, "lon": self.longitude}


@dataclass(frozen=True)
class RouteOptions:
    max_walking_distance_m: int | None = None
    max_continuous_walking_distance_m: int | None = None
    max_walking_duration_seconds: int | None = None
    use_transfers: float | None = None
    use_rail: float | None = None
    use_bus: float | None = None

    def __post_init__(self) -> None:
        for name in ("max_walking_distance_m", "max_continuous_walking_distance_m", "max_walking_duration_seconds"):
            value = getattr(self, name)
            if value is not None and (type(value) is not int or value < 0):
                raise InvalidRequest(f"{name} must be a nonnegative integer")
        for name in ("use_transfers", "use_rail", "use_bus"):
            value = getattr(self, name)
            if value is not None:
                if type(value) not in (int, float) or not 0 <= value <= 1:
                    raise InvalidRequest(f"{name} must be between 0 and 1")
                object.__setattr__(self, name, float(value) or 0.0)

    def transit_preferences(self) -> dict[str, float]:
        return {key: value for key in ("use_transfers", "use_rail", "use_bus")
                if (value := getattr(self, key)) is not None}


@dataclass(frozen=True)
class RouteRequest:
    origin_id: str
    destination_id: str
    mode: RoutingMode
    departure_at: datetime | None = None
    options: RouteOptions = RouteOptions()

    def __post_init__(self) -> None:
        for value in (self.origin_id, self.destination_id):
            if not isinstance(value, str) or not value or value.strip() != value:
                raise InvalidRequest("A location ID must be a nonempty string without surrounding whitespace")
        try:
            object.__setattr__(self, "mode", RoutingMode(self.mode))
        except ValueError as exc:
            raise InvalidRequest(f"Unknown routing mode: {self.mode!r}") from exc
        if not isinstance(self.options, RouteOptions):
            raise InvalidRequest("options must be RouteOptions")
        departure = self.departure_at
        if departure is not None and (not isinstance(departure, datetime) or departure.utcoffset() is None):
            raise InvalidRequest("departure_at must include a UTC offset")
        if self.mode == RoutingMode.MULTIMODAL and departure is None:
            raise InvalidRequest("Multimodal routing requires departure_at")
        if self.mode != RoutingMode.MULTIMODAL and self.options.transit_preferences():
            raise InvalidRequest("Transit preferences require multimodal routing")


@dataclass(frozen=True)
class Provenance:
    valhalla_version: str
    tileset_last_modified: int
    osm_changeset: int | None
    osm_sha256: str
    gtfs_sha256: str
    source: str = "valhalla"


@dataclass(frozen=True)
class TransitStop:
    stop_id: str | None
    name: str | None
    arrival_at: datetime | None
    departure_at: datetime | None
    assumed_schedule: bool | None


@dataclass(frozen=True)
class TransitSegment:
    line_id: str | None
    line_name: str | None
    valhalla_type: str | None
    transport_type: str | None
    gtfs_route_type: int | None
    boarding: TransitStop | None
    alighting: TransitStop | None
    remain_on: bool
    stop_ids: tuple[str | None, ...] = ()
    operator_id: str | None = None


@dataclass(frozen=True)
class RouteResult:
    route_id: str
    origin_id: str
    destination_id: str
    origin_coordinates: Coordinates
    destination_coordinates: Coordinates
    requested_mode: RoutingMode
    actual_mode: ActualMode
    departure_at: datetime | None
    arrival_at: datetime | None
    duration_seconds: float
    distance_m: int
    walking_distance_m: int | None
    max_continuous_walking_distance_m: int | None
    walking_duration_seconds: float | None
    transfers: int
    transit_segments: tuple[TransitSegment, ...]
    has_ferry: bool
    provenance: Provenance
    options: RouteOptions
    status: RouteStatus
    diagnostics: tuple[str, ...]
    geometry: tuple[str, ...] | None = None  # One Valhalla polyline6 per leg.

    @property
    def duration_minutes(self) -> int:
        return ceil(self.duration_seconds / 60)

    @property
    def taxi_available(self) -> None:
        return None

    @property
    def taxi_price(self) -> None:
        return None


@dataclass(frozen=True)
class RouteComparison:
    mode: RoutingMode
    status: str
    route: RouteResult | None = None
    diagnostic: str | None = None


@dataclass(frozen=True)
class MatrixCell:
    distance_m: int | None
    duration_seconds: float | None

    @property
    def reachable(self) -> bool:
        return self.duration_seconds is not None


@dataclass(frozen=True)
class MatrixResult:
    origin_ids: tuple[str, ...]
    destination_ids: tuple[str, ...]
    mode: RoutingMode
    cells: tuple[tuple[MatrixCell, ...], ...]
    provenance: Provenance


@dataclass(frozen=True)
class LocationValidation:
    id: str
    coordinates: Coordinates
    mode: RoutingMode
    status: str
    snapped_coordinates: Coordinates | None = None
    snap_distance_m: float | None = None
    diagnostic: str | None = None
