"""Shared, explicitly labelled test points from the Helsinki smoke run."""

import json
import shutil
from contextlib import contextmanager
from datetime import date
from pathlib import Path
from uuid import uuid4

from src.routing import Coordinates, Location, LocationCatalog


ROOT = Path(__file__).resolve().parents[1]
FIXTURES = ROOT / "tests" / "routing_fixtures"
LOCAL = ROOT / "infrastructure" / "valhalla" / ".local"


def smoke():
    return json.loads((FIXTURES / "valhalla_3_9_3.json").read_text(encoding="utf-8"))


def location(name, lat, lon):
    return Location(name, name, "test_point", "Helsinki", "Routing test coordinate",
                    Coordinates(lat, lon), "https://www.hsl.fi/en/hsl/open-data", date(2026, 12, 11))


def catalog(*additional):
    cases = smoke()
    points = {}
    for label, ids in (("route_pedestrian", ("central", "senate")),
                       ("route_auto", ("central", "itakeskus")),
                       ("route_multimodal_transfer", ("kannelmaki", "vuosaari"))):
        for label_id, point in zip(ids, cases[label]["request"]["locations"]):
            points[label_id] = location(label_id, point["lat"], point["lon"])
    return LocationCatalog([*points.values(), *additional])


@contextmanager
def scratch():
    path = ROOT / "tests" / ".tmp" / f"routing-{uuid4().hex}"
    path.mkdir(parents=True)
    try:
        yield path
    finally:
        shutil.rmtree(path)
