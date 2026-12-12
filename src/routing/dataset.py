"""Read routing provenance and the source GTFS route type lookup."""

from __future__ import annotations

import csv
import hashlib
import io
import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path
from types import MappingProxyType
from typing import Mapping
from zipfile import BadZipFile, ZipFile

from ..contracts import read_json
from .exceptions import DatasetMismatch


GTFS_TYPES = {
    0: "tram", 1: "metro", 2: "rail", 3: "bus", 4: "ferry", 5: "cable_tram",
    6: "aerial_lift", 7: "funicular", 11: "trolleybus", 12: "monorail",
    109: "rail", 701: "bus", 702: "bus", 704: "bus", 900: "tram",
}


@dataclass(frozen=True)
class RoutingDataset:
    valhalla_version: str
    osm_sha256: str
    gtfs_sha256: str
    imported_service_dates: frozenset[date]
    route_types: Mapping[str, int]

    def __post_init__(self) -> None:
        object.__setattr__(self, "imported_service_dates", frozenset(self.imported_service_dates))
        object.__setattr__(self, "route_types", MappingProxyType(dict(self.route_types)))

    @classmethod
    def load(cls, path: str | Path) -> RoutingDataset:
        manifest_path = Path(path).resolve()
        try:
            manifest = read_json(manifest_path)
            expected_version = manifest["valhalla"]["version"]
            osm_sha = manifest["osm"]["sha256"]
            gtfs = manifest["gtfs"]
            gtfs_sha = gtfs["sha256"]
            for value in (osm_sha, gtfs_sha):
                if not isinstance(value, str) or not re.fullmatch(r"[a-f0-9]{64}", value):
                    raise ValueError("Invalid source SHA-256")
            if not isinstance(expected_version, str) or not expected_version:
                raise ValueError("Missing Valhalla version")
            dates = frozenset(date.fromisoformat(item) for item in gtfs["imported_service_dates"])
            if not dates:
                raise ValueError("No imported GTFS service dates")
            archive = (manifest_path.parent / gtfs["path"]).resolve()
            if not archive.is_relative_to(manifest_path.parent):
                raise ValueError("GTFS path escapes the manifest directory")
            with archive.open("rb") as stream:
                if hashlib.file_digest(stream, "sha256").hexdigest() != gtfs_sha:
                    raise ValueError("GTFS archive SHA-256 differs from the manifest")
                stream.seek(0)
                with ZipFile(stream) as package, package.open("routes.txt") as entry:
                    with io.TextIOWrapper(entry, encoding="utf-8-sig", newline="") as routes:
                        route_types = {}
                        for row in csv.DictReader(routes):
                            key = f"hsl_{row['route_id']}"
                            if not row["route_id"] or key in route_types:
                                raise ValueError(f"Missing or duplicate GTFS route ID: {key}")
                            route_types[key] = int(row["route_type"])
            if not route_types:
                raise ValueError("No routes in the source GTFS archive")
            return cls(expected_version, osm_sha, gtfs_sha, dates, route_types)
        except (OSError, ValueError, KeyError, TypeError, BadZipFile, csv.Error) as exc:
            raise DatasetMismatch(f"Cannot load routing dataset {manifest_path}: {exc}") from exc
