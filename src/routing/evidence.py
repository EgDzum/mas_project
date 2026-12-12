"""Read-only validation of saved routes against a pinned snapshot and graph."""

from dataclasses import dataclass
from datetime import date
from pathlib import Path
from zoneinfo import ZoneInfo

from ..fares import FareCatalog
from ..schemas import is_route_id
from .dataset import RoutingDataset
from .exceptions import DatasetMismatch, UnknownRoute
from .locations import LocationCatalog
from .models import RouteRequest, RoutingMode
from .service import RoutingService, route_identity
from .store import RouteStore


MODES = {"walk": RoutingMode.PEDESTRIAN, "public_transport": RoutingMode.MULTIMODAL, "car": RoutingMode.AUTO}


@dataclass(frozen=True)
class RouteEvidence:
    store: RouteStore
    locations: LocationCatalog
    manifest: dict
    fares: FareCatalog | None = None

    def check_provenance(self, provenance):
        graph = self.manifest["routing"]
        if provenance.source != "valhalla" or any(getattr(provenance, k) != graph[k] for k in (
                "valhalla_version", "tileset_last_modified", "osm_sha256", "gtfs_sha256")):
            raise DatasetMismatch("Stored route graph differs from the snapshot")

    def resolve(self, route_id):
        if not is_route_id(route_id) or (route := self.store.get(route_id)) is None:
            raise UnknownRoute("Route ID is absent from the trusted store")
        graph, pilot = self.manifest["routing"], self.manifest["pilot"]
        provenance = route.provenance
        self.check_provenance(provenance)
        origin, dest = (self.locations.resolve(id) for id in (route.origin_id, route.destination_id))
        city, zone = pilot["destination"], ZoneInfo(pilot["timezone"])
        if (origin.city != city or dest.city != city or (origin.coordinates, dest.coordinates) !=
                (route.origin_coordinates, route.destination_coordinates)):
            raise DatasetMismatch("Stored endpoints differ from the snapshot coordinates")
        departure = route.departure_at.astimezone(zone) if route.departure_at is not None else None
        expected = route_identity(RouteRequest(route.origin_id, route.destination_id, route.requested_mode, departure, route.options),
                                  origin.coordinates, dest.coordinates, provenance, city, zone.key)
        if expected != route_id:
            raise DatasetMismatch("Route ID differs from the saved normalization contract")
        if route.requested_mode == RoutingMode.MULTIMODAL and (departure is None or not (
                date.fromisoformat(graph["gtfs_imported_from"]) <= departure.date() <= date.fromisoformat(graph["gtfs_imported_until"]))):
            raise DatasetMismatch("Route departure is outside the pinned GTFS coverage")
        return route


def open_routing(dataset, graph_manifest, store_path, *, access_path=None, client=None):
    """Use the same graph and endpoints for serving tools and independent replay."""
    if dataset.manifest is None or dataset.locations is None:
        raise DatasetMismatch("Selected snapshot has no city routing catalog")
    locations = dataset.locations
    if access_path is not None:
        locations = locations.with_additional(LocationCatalog.load(Path(access_path)))
    graph = RoutingDataset.load(graph_manifest)
    expected = dataset.manifest["routing"]
    if any(getattr(graph, k) != expected[k] for k in ("valhalla_version", "osm_sha256", "gtfs_sha256")):
        raise DatasetMismatch("Local OSM/GTFS differs from the snapshot")
    store = RouteStore(store_path)
    pilot = dataset.manifest["pilot"]
    return (RoutingService(locations, graph, store, client=client, city=pilot["destination"],
                           timezone_name=pilot["timezone"], tileset_last_modified=expected["tileset_last_modified"]),
            RouteEvidence(store, locations, dataset.manifest, dataset.fares))
