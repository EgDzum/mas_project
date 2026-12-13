import json
import unittest

from src.architectures.joint_workflow import Evidence
from src.architectures.single_agent_v4 import Progress
from src.contracts import read_json
from src.helsinki_runs import load_pilot_case
from src.planning_memory import coverage
from src.runtime import Limits, Runtime
from src.tools import ToolRegistry
from tests.routing_support import ROOT
from tests.test_deepseek import profile


class SearchOverviewTests(unittest.TestCase):
    def setUp(self):
        cfg = profile("single-v4")
        ds, self.req = load_pilot_case(cfg, cfg["scenario"])
        self.rt = Runtime("index", limits=Limits(search_page_size=6), pricing=read_json(ROOT/cfg["pricing"]))
        self.reg = ToolRegistry(ds.catalogs, self.req, self.rt, workflow_contract="sequential_pool_v2",
                                route_evidence=object())

    def page(self, kind, offset=0, limit=20, **filters):
        return self.reg.execute("search_"+kind, dict(offset=offset, limit=limit,
                                filters_json=json.dumps(filters)), model_page=True)

    def test_return_window_index_and_evidence(self):
        filters = dict(direction="return", service_date="2026-12-20")
        first = self.page("transport", **filters)
        index = Progress.view(self.rt, "search_transport", first)["index"]
        refs = [row[1] for row in index["rows"]]
        self.assertEqual(len(set(refs)), first["total"])
        self.assertEqual(len(first["items"]), 6)
        self.assertTrue(any(r["departure_at"][11:16] >= "17:00" for r in first["items"]))
        evidence = Evidence(self.reg)
        evidence.collect(self.rt.events)
        self.assertEqual(set(evidence.offers["transport"]), set(refs[:6]))
        for i in range(0, len(refs), 5):
            page = self.page("transport", i, 5, **filters)
            self.assertEqual(refs[i:i+5], [r["id"] for r in page["items"]])
            if i:
                self.assertNotIn("index", page)
        late = self.page("transport", departure_time_from="15:00", **filters)["index"]
        self.assertTrue(all(r[late["columns"].index("dep")] >= "15:00" for r in late["rows"]))

    def test_stays_and_activity_index(self):
        page = self.page("stays")
        hotels = page["index"]["rows"]
        self.assertEqual((12, 146), (len(hotels), sum(r[1] for r in hotels)))
        self.assertEqual(6, len({r["original_fields"]["location_id"] for r in page["items"]}))
        for name, _, _, label, offset in hotels:
            card = self.reg.search_view("search_stays", self.page("stays", offset))["items"][0]
            self.assertEqual((name, label), (card["name"], card["price"]["amount"]))
        for kind in ("places", "food"):
            index = self.page(kind)["index"]
            self.assertEqual(len(index["rows"]), 40)
            self.assertEqual(index["columns"][-2:], ["2026-12-19", "2026-12-20"])

    def test_selected_early_ticket_even_with_later_cards(self):
        self.page("transport", direction="return")
        self.page("transport", id="hel_transport_052")
        self.page("food", id="hel_food_002")
        self.page("places")
        evidence = Evidence(self.reg)
        evidence.collect(self.rt.events)
        data = coverage(self.req, evidence.offers, {"rows": []}, "hel_transport_052")
        self.assertEqual(data["selected_cutoff"][11:16], "07:40")
        self.assertGreater(data["latest_cutoff"], "17:00")
        self.assertIn("hel_food_002", data["observed_only"]["food"]["no_open_time"])
        self.assertTrue(data["observed_only"]["places"]["possible_conflict"])
