"""Read the independently maintained location catalog."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime
from pathlib import Path
from types import MappingProxyType
from typing import Iterable
from urllib.parse import urlsplit
from zipfile import BadZipFile

from ..contracts import read_json
from .exceptions import CatalogError, UnknownLocation
from .models import Coordinates


FIELDS = ("id", "name", "kind", "city", "address", "latitude", "longitude", "source_url", "checked_at")


@dataclass(frozen=True)
class Location:
    id: str
    name: str
    kind: str
    city: str
    address: str
    coordinates: Coordinates
    source_url: str
    checked_at: date | datetime

    def __post_init__(self) -> None:
        for field in ("id", "name", "kind", "city", "address", "source_url"):
            value = getattr(self, field)
            if not isinstance(value, str) or not value or value != value.strip():
                raise CatalogError(f"{field} must be a nonempty string without surrounding whitespace")
        try:
            url = urlsplit(self.source_url)
            if url.scheme not in {"http", "https"} or not url.hostname or any(c.isspace() for c in self.source_url):
                raise ValueError
        except ValueError as exc:
            raise CatalogError("source_url must be an absolute HTTP(S) URL") from exc
        if not isinstance(self.checked_at, date):
            raise CatalogError("checked_at must be a date or datetime")
        if not isinstance(self.coordinates, Coordinates):
            raise CatalogError("coordinates must be Coordinates")


def _location(row: object, path: str) -> Location:
    if not isinstance(row, dict) or set(row) != set(FIELDS):
        raise CatalogError(f"{path}: expected exactly {', '.join(FIELDS)}")
    values = dict(row)
    try:
        checked = values["checked_at"]
        if isinstance(checked, str):
            try:
                values["checked_at"] = date.fromisoformat(checked)
            except ValueError:
                values["checked_at"] = datetime.fromisoformat(checked)
        values["coordinates"] = Coordinates(values.pop("latitude"), values.pop("longitude"))
        return Location(**values)
    except ValueError as exc:
        raise CatalogError(f"{path}: {exc}") from exc


def _xlsx_rows(path: Path) -> list[Location]:
    try:
        from openpyxl import load_workbook
        from openpyxl.utils.exceptions import InvalidFileException
    except ImportError as exc:
        raise CatalogError("Install the existing editor extra to read XLSX, or use the JSON catalog") from exc

    try:
        workbook = load_workbook(path, read_only=True, data_only=False)
    except (OSError, ValueError, BadZipFile, InvalidFileException, KeyError) as exc:
        raise CatalogError(f"Cannot read {path}: {exc}") from exc
    try:
        if "locations" in workbook.sheetnames:
            sheet = workbook["locations"]
        elif len(workbook.worksheets) == 1:
            sheet = workbook.worksheets[0]
        else:
            raise CatalogError(f"{path}: expected a sheet named locations")
        rows = sheet.iter_rows()
        headers = [cell.value for cell in next(rows, ())]
        # Ignore formatting in empty columns, while rejecting populated unlabelled cells.
        named = [name for name in headers if name is not None]
        if len(named) != len(FIELDS) or set(named) != set(FIELDS):
            raise CatalogError(f"{path}: expected the headers {', '.join(FIELDS)}")
        locations = []
        for number, cells in enumerate(rows, start=2):
            if all(cell.value is None for cell in cells):
                continue
            label = f"{path}:{sheet.title}:{number}"
            row = {}
            for i, cell in enumerate(cells):
                if getattr(cell, "data_type", None) in {"f", "e"}:
                    raise CatalogError(f"{label}: formulas and Excel error cells are unsupported")
                if i < len(headers) and headers[i] is not None:
                    row[headers[i]] = cell.value
                elif cell.value is not None:
                    raise CatalogError(f"{label}: value in a column without a header")
            locations.append(_location(row, label))
        return locations
    finally:
        workbook.close()


class LocationCatalog:
    def __init__(self, locations: Iterable[Location]) -> None:
        by_id: dict[str, Location] = {}
        for location in locations:
            if not isinstance(location, Location):
                raise CatalogError("Expected Location records")
            if location.id in by_id:
                raise CatalogError(f"Duplicate location ID: {location.id!r}")
            by_id[location.id] = location
        self._by_id = MappingProxyType(by_id)

    @classmethod
    def from_rows(cls, body: object, *, source: str = "locations") -> LocationCatalog:
        if not isinstance(body, list):
            raise CatalogError(f"{source}: expected an array of locations")
        return cls(_location(row, f"{source}[$/{index}]") for index, row in enumerate(body))

    @classmethod
    def load(cls, path: str | Path) -> LocationCatalog:
        source = Path(path)
        if source.suffix.lower() == ".xlsx":
            return cls(_xlsx_rows(source))
        if source.suffix.lower() != ".json":
            raise CatalogError("Location catalog must be .xlsx or .json")
        try:
            body = read_json(source)
        except (OSError, ValueError) as exc:
            raise CatalogError(f"Cannot read {source}: {exc}") from exc
        return cls.from_rows(body, source=str(source))

    def resolve(self, location_id: str) -> Location:
        if not isinstance(location_id, str) or location_id not in self._by_id:
            raise UnknownLocation(f"Unknown location ID: {location_id!r}")
        return self._by_id[location_id]

    def with_additional(self, extra: LocationCatalog) -> LocationCatalog:
        return LocationCatalog([*self._by_id.values(), *extra._by_id.values()])
