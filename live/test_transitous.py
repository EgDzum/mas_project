"""Run with network blocked. Recorded cases are optional private receipts."""

from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from .common import load, save
from .transitous import Transitous, ROOT
from .journeys import setup, trip_request, lookup
from .probe_transitous import CASES
from .routing import (
    parse,
    instant,
    RouteRequest,
    RoutingMode,
    DatasetMismatch,
    InvalidResponse,
)
from .region import routing, regional, Evidence, pin, RouteStore
from .core.routing.locations import LocationCatalog
from .core.routing.models import Coordinates
from .core.routing.exceptions import ServerUnavailable, UnsupportedOperation
from .revisions import initial, read, dataset

when = instant("2026-12-15T09:00:00Z")


class TestLive(TestCase):
    def setUp(self):
        ROOT.mkdir(exist_ok=True)
        tmp = TemporaryDirectory(dir=ROOT)
        self.addCleanup(tmp.cleanup)
        self.job = Path(tmp.name)
        self.settings = regional("transitous")
        self.settings["online"] = False
        self.request = dict(
            trip_request(
                ["London", "Paris", "2026-12-15", "2026-12-16"], "GBP", 70000, 2
            ),
            schema_version="0.2.0",
            snapshot_id="live",
            is_template=False,
        )

    def proof(self, name):
        path = ROOT / (name + "-1797325200.json")
        if not path.exists():
            self.skipTest("Local public probe unavailable")
        return load(path)

    def test_budget(self):
        for api in (Transitous(self.job, 0, True), Transitous(self.job)):
            with self.assertRaises(ServerUnavailable):
                api.get("v1/geocode", dict(text="London"))

    def test_new_session(self):
        initial(self.job, self.settings, dict(self.request, timezone="Europe/Paris"))
        ds = dataset(read(self.job))
        self.assertEqual(ds.fares["currency"], "GBP")
        self.assertEqual(ds.fares["products"], [])
        service = routing(ds, self.settings, self.job / "routes.sqlite")
        with self.assertRaises(UnsupportedOperation):
            service.get_route_matrix(["a"], ["b"], RoutingMode.MULTIMODAL)
        with self.assertRaises(DatasetMismatch):
            Evidence(
                service.store, ds.locations, ds.manifest, ds.fares
            ).check_provenance(SimpleNamespace(source="valhalla"))

    def test_four_registries(self):
        from .loop import registry, Dialog, PublicProfile, PLANNERS
        from .common import LiveRuntime, Limits

        state = initial(
            self.job, self.settings, dict(self.request, timezone="Europe/Paris")
        )
        req = dict(
            self.request,
            timezone="Europe/Paris",
            snapshot_id=state["manifest"]["dataset_id"],
        )
        for arch in [*PLANNERS, "blackboard"]:
            with self.subTest(arch=arch):
                rt = LiveRuntime("offline", limits=Limits(cost_usd=0.04))
                reg = registry(
                    self.job, state, arch, rt, req, Dialog(PublicProfile(), {})
                )
                self.assertEqual(reg.routing.city, "Paris")
                self.assertIs(reg.routing.store, reg.route_evidence.store)

    def test_stations(self):
        files = list(ROOT.glob("geo-*.json"))
        if not files:
            self.skipTest("Probe geocodes unavailable")
        from urllib.parse import parse_qs, urlsplit

        proofs = {
            parse_qs(urlsplit(v["url"]).query)["text"][0]: v for v in map(load, files)
        }
        with patch.object(
            Transitous, "get", side_effect=lambda path, params: proofs[params["text"]]
        ):
            setup(self.job, self.settings, self.request, ["GB", "FR"])
            state = initial(self.job, self.settings, self.request)
            self.assertEqual(
                state["manifest"]["pilot"]["origin_timezone"], "Europe/London"
            )
            self.assertEqual(self.request["timezone"], "Europe/Paris")
            with self.assertRaises(InvalidResponse):
                lookup(Transitous(), "Paris", "Paris", "GB")

    def test_web_fare(self):
        from .revisions import web_fare

        # Isolated parser fixture. This is not a commercial offer.
        pilot = dict(
            currency="GBP",
            timezone="Europe/London",
            departure_date="2026-12-15",
            return_date="2026-12-16",
        )
        proof = dict(
            source_url="https://fixture.invalid/ticket",
            checked_at="2026-12-13T00:00:00Z",
        )
        agencies = [dict(id="fixture", name="Test", url="https://fixture.invalid")]
        quote = "Test adult GBP 1.23 per boarding all lines 2026-01-01 to 2026-12-31"
        x = dict(
            name="Test",
            price="GBP 1.23",
            price_quote=quote,
            document=0,
            valid_from="2026-01-01",
            valid_until="2026-12-31",
        )
        docs = [dict(proof=proof, lines={1: quote})]
        self.assertEqual(web_fare(x, docs, agencies, pilot)["amount_minor"], 123)
        for bad in [dict(currency="CHF"), dict(return_date="2027-01-01")]:
            with self.assertRaises(ValueError):
                web_fare(x, docs, agencies, pilot | bad)
        with self.assertRaises(ValueError):
            web_fare(x, docs, [], pilot)

    def test_independent_rail(self):
        from .journeys import replay_rail

        files = list(ROOT.glob("rail-*.json"))
        if not files:
            self.skipTest("No recorded rail queries")
        for file in files:
            bundle = replay_rail(file)
            self.assertIsNone(bundle["price"])
            self.assertIsNone(bundle["boarding_conditions"])

    def test_cache(self):
        from unittest.mock import MagicMock
        from urllib.error import HTTPError
        from .transitous import API

        with patch("live.transitous.build_opener") as factory:
            reply = MagicMock()
            reply.status = 200
            reply.read.return_value = b"[]"
            http = factory.return_value.open
            http.return_value.__enter__.return_value = reply
            api = Transitous(self.job, 1, True)
            first = api.get("v1/geocode", dict(text="Paris"))
            self.assertEqual(
                Transitous(self.job).get("v1/geocode", dict(text="Paris")), first
            )
            self.assertEqual(http.call_count, 1)
            http.side_effect = HTTPError(
                API, 429, "Slow down", {"Retry-After": "900"}, None
            )
            api = Transitous(self.job, 3, True)
            with self.assertRaisesRegex(ServerUnavailable, "900"):
                api.get("v1/geocode", dict(text="London"))
            with self.assertRaisesRegex(ServerUnavailable, "cooldown"):
                api.get("v1/geocode", dict(text="Berlin"))
            self.assertEqual(http.call_count, 2)

    def test_raw(self):
        for name, (a, b, m) in CASES.items():
            with self.subTest(case=name):
                receipt = self.proof(name)
                mode = RoutingMode.PEDESTRIAN if m == "WALK" else RoutingMode.MULTIMODAL
                req = RouteRequest("a", "b", mode, when)
                coords = [Coordinates(*map(float, x.split(","))) for x in (a, b)]
                route = parse(receipt, req, *coords, m)[0]
                self.assertGreater(route.duration_seconds, 0)
                if name == "london-paris":
                    seg = route.transit_segments[0]
                    self.assertEqual(
                        seg.boarding.departure_at.isoformat(),
                        "2026-12-15T09:31:00+00:00",
                    )
                    self.assertEqual(
                        seg.alighting.arrival_at.isoformat(),
                        "2026-12-15T12:49:00+01:00",
                    )
                if name in ("paris", "paris-brussels"):
                    self.assertEqual(route.transfers, 1)
                if m != "WALK":
                    for it in receipt["body"]["itineraries"]:
                        for leg in it["legs"]:
                            leg["cancelled"] = True
                    with self.assertRaises(InvalidResponse):
                        parse(receipt, req, *coords, m)

    def test_store(self):
        for name in ("paris-walk", "paris"):
            receipt = self.proof(name)
            points = [
                dict(
                    id=k,
                    name=k,
                    city="Paris",
                    address=k,
                    kind="station",
                    latitude=float(v.split(",")[0]),
                    longitude=float(v.split(",")[1]),
                    source_url=receipt["url"],
                    checked_at=receipt["checked_at"],
                )
                for k, v in zip("ab", CASES[name])
            ]
            loc = LocationCatalog.from_rows(points)
            manifest = dict(
                routing=pin(self.settings),
                pilot=dict(destination="Paris", timezone="Europe/Paris"),
            )
            path = self.job / (name + ".sqlite")
            service = routing(
                SimpleNamespace(manifest=manifest, locations=loc), self.settings, path
            )
            self.assertEqual(service.validate_location("a").status, "geocoded")
            mode = (
                RoutingMode.PEDESTRIAN
                if name.endswith("walk")
                else RoutingMode.MULTIMODAL
            )
            with patch.object(service.client, "plan", return_value=receipt):
                route = service.get_route(RouteRequest("a", "b", mode, when))
            ev = Evidence(RouteStore(path, read_only=True), loc, manifest, {})
            self.assertEqual(
                ev.resolve(route.route_id).duration_seconds, route.duration_seconds
            )
            if name == "paris":
                from .core.routing.hsl import calculate_fares

                self.assertIsNone(
                    calculate_fares(
                        [route],
                        dict(products=[], currency="EUR", timezone="Europe/Paris"),
                        2,
                    )["total_minor"]
                )
            file = (
                self.job / "motis" / (route.provenance.source.split(":")[1] + ".json")
            )
            save(file, dict(receipt, status=400))
            with self.assertRaises(DatasetMismatch):
                ev.resolve(route.route_id)
            if name == "paris-walk":
                with patch.object(
                    service.client, "get", return_value=self.proof("matrix")
                ):
                    matrix = service.get_route_matrix(["a"], ["b"], mode)
                    self.assertEqual(matrix.cells[0][0].duration_seconds, 624)
