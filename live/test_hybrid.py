from unittest import TestCase
from unittest.mock import Mock, patch
from types import SimpleNamespace
from .routing import MotisService,RoutingMode
from .revisions import geocoded_only
from .region import Evidence
from .core.routing.exceptions import DatasetMismatch

class HybridTests(TestCase):
    def test_local(self):
        service=MotisService(None,None,Mock(),"Paris","Europe/Paris")
        service.walking=Mock()
        req=SimpleNamespace(mode=RoutingMode.PEDESTRIAN)
        service.get_route(req)
        service.get_route_matrix(["a"],["b"],req.mode)
        service.validate_location("a")
        service.walking.get_route.assert_called_once_with(req)
        service.walking.get_route_matrix.assert_called_once()
        service.walking.validate_location.assert_called_once_with("a")
        self.assertFalse(service.client.mock_calls)

    def test_terminal_scope(self):
        state=dict(region=dict(provider="transitous",walking=dict(endpoint="local")),manifest=dict(pilot=dict(destination="Paris")))
        self.assertTrue(geocoded_only(state,dict(city="London")))
        self.assertFalse(geocoded_only(state,dict(city="Paris")))

    def test_provider_swap(self):
        evidence=Evidence(Mock(),None,dict(routing=dict(provider="transitous",hybrid=True)))
        for mode,source in [(RoutingMode.MULTIMODAL,"valhalla"),(RoutingMode.PEDESTRIAN,"transitous:"+"0"*64)]:
            evidence.store.get.return_value=SimpleNamespace(requested_mode=mode,provenance=SimpleNamespace(source=source))
            with self.assertRaises(DatasetMismatch):evidence.resolve("id")
