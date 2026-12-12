"""Durable route cache and immutable route snapshots for independent evaluation."""

from __future__ import annotations

from contextlib import closing, contextmanager
from datetime import datetime
import hashlib
import json
from pathlib import Path
import sqlite3

from ..contracts import jsonable
from .exceptions import StoreError
from .models import (ActualMode, Coordinates, Provenance, RouteOptions, RouteResult, RouteStatus, RoutingMode,
                     TransitSegment, TransitStop)


def _datetime(value: str | None) -> datetime | None:
    return datetime.fromisoformat(value) if value is not None else None


def _stop(value: dict | None) -> TransitStop | None:
    if value is None:
        return None
    return TransitStop(**{**value, "arrival_at": _datetime(value["arrival_at"]),
                          "departure_at": _datetime(value["departure_at"])})


def _decode(payload: str) -> RouteResult:
    values = json.loads(payload)
    values["departure_at"] = _datetime(values["departure_at"])
    values["arrival_at"] = _datetime(values["arrival_at"])
    values["origin_coordinates"] = Coordinates(**values["origin_coordinates"])
    values["destination_coordinates"] = Coordinates(**values["destination_coordinates"])
    values["requested_mode"] = RoutingMode(values["requested_mode"])
    values["actual_mode"] = ActualMode(values["actual_mode"])
    values["status"] = RouteStatus(values["status"])
    values["options"] = RouteOptions(**values["options"])
    values["provenance"] = Provenance(**values["provenance"])
    values["transit_segments"] = tuple(TransitSegment(**{
        **segment, "boarding": _stop(segment["boarding"]), "alighting": _stop(segment["alighting"]),
        "stop_ids": tuple(segment.get("stop_ids", ())),
    }) for segment in values["transit_segments"])
    values["diagnostics"] = tuple(values["diagnostics"])
    values["geometry"] = tuple(values["geometry"]) if values["geometry"] is not None else None
    return RouteResult(**values)


def _checksum(payload: str) -> str:
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()


class RouteStore:
    def __init__(self, path: str | Path, *, read_only: bool = False) -> None:
        self.path = Path(path)
        self.read_only = read_only
        if read_only:
            if not self.path.is_file():
                raise StoreError(f"Route store does not exist: {self.path}")
            return
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self._connection() as connection:
                connection.execute("""
                    CREATE TABLE IF NOT EXISTS routes_v1 (
                        route_id TEXT PRIMARY KEY,
                        payload TEXT NOT NULL,
                        checksum TEXT NOT NULL
                    )
                """)
        except OSError as exc:
            raise StoreError(f"Cannot initialize route store {self.path}: {exc}") from exc

    @contextmanager
    def _connection(self):
        try:
            target = self.path.resolve().as_uri() + "?mode=ro" if self.read_only else self.path
            with closing(sqlite3.connect(target, timeout=5, uri=self.read_only)) as connection, connection:
                yield connection
        except sqlite3.Error as exc:
            raise StoreError(f"Route store {self.path}: {exc}") from exc

    def get(self, route_id: str) -> RouteResult | None:
        with self._connection() as connection:
            row = connection.execute("SELECT payload, checksum FROM routes_v1 WHERE route_id = ?",
                                     (route_id,)).fetchone()
        if row is None:
            return None
        payload, checksum = row
        try:
            if _checksum(payload) != checksum:
                raise ValueError("checksum mismatch")
            result = _decode(payload)
            if result.route_id != route_id:
                raise ValueError("route ID mismatch")
            return result
        except (ValueError, KeyError, TypeError, AttributeError) as exc:
            raise StoreError(f"Invalid stored route {route_id}: {exc}") from exc

    def save(self, route: RouteResult) -> RouteResult:
        if self.read_only:
            raise StoreError("Cannot save to a read-only route store")
        payload = json.dumps(jsonable(route), ensure_ascii=False, sort_keys=True, allow_nan=False)
        with self._connection() as connection:
            connection.execute("INSERT INTO routes_v1 VALUES (?, ?, ?) ON CONFLICT(route_id) DO NOTHING",
                               (route.route_id, payload, _checksum(payload)))
        stored = self.get(route.route_id)
        if stored is None:
            raise StoreError(f"Route {route.route_id} disappeared after saving")
        return stored

    def ids(self) -> tuple[str, ...]:
        with self._connection() as connection:
            return tuple(row[0] for row in connection.execute("SELECT route_id FROM routes_v1 ORDER BY route_id"))
