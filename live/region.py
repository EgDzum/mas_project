"""Trusted local regional settings. No model-supplied paths or network endpoints."""

from datetime import date, datetime
from pathlib import Path
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo
import re

from .common import ROOT, load
from .core.routing.dataset import RoutingDataset
from .core.routing.client import ValhallaClient
from .core.routing.parser import parse_status
from .core.routing.service import RoutingService
from .core.routing.store import RouteStore
from .core.routing.evidence import RouteEvidence
from .core.routing.exceptions import DatasetMismatch
from .core.routing.models import RoutingMode

LOCAL = ROOT / "infrastructure/valhalla/.local"


def regional(config=None):
    if config == "transitous":
        return dict(provider="transitous", indexes=[], products=[], online=True)
    if config is None:
        return dict(
            manifest=str(LOCAL / "manifest.json"),
            endpoint="http://127.0.0.1:8002",
            indexes=[
                str(LOCAL / f)
                for f in (
                    "catalog_osm_features.jsonl",
                    "catalog_osm_subset_features.jsonl",
                )
            ],
            prefix=Path(
                load(LOCAL / "manifest.json").get("gtfs", {}).get("path", "")
            ).stem
            + "_",
            products=[],
        )
    settings = load(config)
    settings.setdefault("products", [])
    if settings.get("provider") == "transitous":
        settings["indexes"] = []
        return settings
    if urlsplit(settings["endpoint"]).hostname not in ("127.0.0.1", "localhost", "::1"):
        raise ValueError("Use a local Valhalla endpoint")
    base = Path(config).resolve().parent
    settings["manifest"] = str((base / settings["manifest"]).resolve())
    settings["indexes"] = [str((base / p).resolve()) for p in settings["indexes"]]
    return settings


def graph(settings):
    path = Path(settings["manifest"])
    data = load(path)
    if data.get("gtfs"):
        raw = RoutingDataset.load(path)
        # Reuse the archive, digest and duplicate checks, replace the pilot namespace.
        types = {
            settings["prefix"] + k.split("_", 1)[1]: v
            for k, v in raw.route_types.items()
        }
        return RoutingDataset(
            raw.valhalla_version,
            raw.osm_sha256,
            raw.gtfs_sha256,
            raw.imported_service_dates,
            types,
        )
    if not re.fullmatch("[a-f0-9]{64}", data["osm"]["sha256"]):
        raise ValueError("Invalid OSM hash")
    return RoutingDataset(
        data["valhalla"]["version"], data["osm"]["sha256"], "none", frozenset(), {}
    )


def pin(settings):
    if settings.get("provider") == "transitous":
        from .routing import VERSION

        local=pin(settings["walking"]) if settings.get("walking") else {}
        return dict(local,provider="transitous", normalization=VERSION,**({"hybrid":True} if local else {}))
    g = graph(settings)
    client = ValhallaClient(settings["endpoint"])
    status = client.request("status", {"verbose": True})
    stamp = parse_status(
        status, g, transit=bool(g.imported_service_dates)
    ).tileset_last_modified
    expected = settings.get("tileset_last_modified")
    if expected is not None and stamp != expected:
        raise DatasetMismatch("Wrong regional graph")
    days = sorted(str(x) for x in g.imported_service_dates)
    return dict(
        valhalla_version=g.valhalla_version,
        osm_sha256=g.osm_sha256,
        gtfs_sha256=g.gtfs_sha256,
        tileset_last_modified=stamp,
        service_dates=days,
        gtfs_imported_from=days[0] if days else None,
        gtfs_imported_until=days[-1] if days else None,
    )


def fares(pilot, products):
    for p in products:
        if (
            p["rule"] != "flat_per_boarding"
            or p["currency"] != pilot["currency"]
            or type(p["amount_minor"]) is not int
            or p["amount_minor"] <= 0
            or not p["operator_id"]
            or not urlsplit(p["source_url"]).hostname
            or urlsplit(p["source_url"]).scheme != "https"
            or not datetime.fromisoformat(p["checked_at"]).tzinfo
            or date.fromisoformat(p["valid_from"])
            > date.fromisoformat(p["valid_until"])
        ):
            raise ValueError("Unsupported or unsubstantiated regional fare")
    return dict(
        currency=pilot["currency"], timezone=pilot["timezone"], products=products
    )


class Evidence(RouteEvidence):
    def check_provenance(self, provenance):
        if self.manifest["routing"].get("hybrid") and provenance.source=="valhalla":
            return super().check_provenance(provenance)
        if self.manifest["routing"].get("provider") == "transitous":
            from .routing import VERSION

            if self.manifest["routing"]["normalization"] != VERSION or not re.fullmatch(
                r"transitous:[a-f0-9]{64}", provenance.source
            ):
                raise DatasetMismatch("Wrong MOTIS evidence")
            return
        return super().check_provenance(provenance)

    def resolve(self, route_id):
        if self.manifest["routing"].get("provider") == "transitous":
            from .routing import replay_route

            r=self.store.get(route_id)
            if self.manifest["routing"].get("hybrid") and r:
                if r.requested_mode != RoutingMode.MULTIMODAL:
                    if r.provenance.source!="valhalla":raise DatasetMismatch("Expected local route")
                    return super().resolve(route_id)
                if not r.provenance.source.startswith("transitous:"):raise DatasetMismatch("Expected transit proof")
            return replay_route(self, route_id)
        r = self.store.get(route_id)
        if r and r.requested_mode == RoutingMode.MULTIMODAL:
            zone = ZoneInfo(self.manifest["pilot"]["timezone"])
            if (
                not r.departure_at
                or str(r.departure_at.astimezone(zone).date())
                not in self.manifest["routing"]["service_dates"]
            ):
                raise DatasetMismatch("Missing service date")
        return super().resolve(route_id)


def routing(ds, settings, store, city=None):
    from .routing import LiveRoutingService

    return LiveRoutingService.open(ds, settings, store, city)


def valhalla(ds, settings, store, city=None):
    pilot = ds.manifest["pilot"]
    g = graph(settings)
    saved = ds.manifest["routing"]
    if (
        any(
            getattr(g, k) != saved[k]
            for k in ("osm_sha256", "gtfs_sha256", "valhalla_version")
        )
        or sorted(map(str, g.imported_service_dates)) != saved["service_dates"]
    ):
        raise DatasetMismatch("Changed regional sources")
    return RoutingService(
        ds.locations,
        g,
        RouteStore(store),
        client=ValhallaClient(settings["endpoint"]),
        city=city or pilot["destination"],
        timezone_name=pilot["timezone"],
        tileset_last_modified=saved["tileset_last_modified"],
    )
