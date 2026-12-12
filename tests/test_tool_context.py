import json
import unittest

from src.architectures.common import PROPOSAL_SCHEMA, SUMMARY_SCHEMA, session
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case
from src.llm import Reply, ScriptedClient
from src.runtime import Limits, LimitExceeded, Runtime
from src.search_cards import category_tags, price_display
from src.tools import ToolRegistry
from tests.full_fixtures import parsed
from tests.routing_support import ROOT
from tests.test_routing import helsinki_available


def call(name, arguments, call_id="first"):
    return {"type": "function_call", "name": name, "arguments": arguments, "call_id": call_id}


class ToolAttemptTests(unittest.TestCase):
    def setUp(self):
        catalogs, request, _ = parsed()
        self.runtime = Runtime("tool-attempts")
        self.registry = ToolRegistry(catalogs, request, self.runtime)

    def test_bad_arguments_in_proposal(self):
        for args, error in (("{", "invalid_json"), ("null", "invalid_argument_type"),
                            ("[]", "invalid_argument_type"), (None, "invalid_argument_type")):
            with self.subTest(args=args):
                client = ScriptedClient([Reply(output=[call("validate_plan", args)]), Reply(text=json.dumps({
                    "summary": "done", "plans_json": "[]", "object_ids": [], "route_ids": [], "uncertainties": [],
                }))])
                value = session(client, self.registry, "logistics", {}, schema=PROPOSAL_SCHEMA)
                self.assertEqual(value["validation"][0]["result"]["error"], error)
                self.assertIsNone(value["validation"][0]["arguments"])
        self.assertEqual(self.runtime.counts["invalid_tool_attempts"], 4)
        self.assertEqual(self.runtime.counts["tools"], 0)

    def test_batch_keeps_each_call_and_parent_distinct(self):
        calls = [call("get_item", '{"id":"train_back"}'), call("validate_plan", "{", "second"),
                 call("ask_user", "{}", "third")]
        client = ScriptedClient([Reply(output=calls), Reply(text=json.dumps({
            "summary": "done", "plans_json": "[]", "object_ids": [], "route_ids": [], "uncertainties": [],
        }))])
        proposal = session(client, self.registry, "logistics", {}, schema=PROPOSAL_SCHEMA,
                           allowed={"get_item", "validate_plan"})
        self.assertIsNone(proposal["validation"][0]["arguments"])
        outputs = [json.loads(m["output"]) for m in client.requests[-1]["messages"]
                   if m.get("type") == "function_call_output"]
        self.assertEqual([x.get("error") for x in outputs], [None, "invalid_json", "tool_unavailable"])
        events = {event["seq"]: event for event in self.runtime.events}
        for event in events.values():
            if event["kind"] in {"tool_call", "tool_rejected"}:
                self.assertEqual("tool_attempt", events[event["parent_id"]]["kind"])
            if event["kind"] in {"tool_result", "tool_execution"}:
                self.assertEqual("tool_call", events[event["parent_id"]]["kind"])
        self.assertEqual((3, 1, 2), tuple(self.runtime.counts[x] for x in
                                         ("tool_attempts", "tools", "invalid_tool_attempts")))

    def test_invalid_attempts_cannot_bypass_tool_ceiling(self):
        self.runtime.limits.tools = 1
        client = ScriptedClient([Reply(output=[call("get_item", "{"), call("get_item", "{}", "second")])])
        with self.assertRaisesRegex(LimitExceeded, "tools"):
            session(client, self.registry, "workflow", {}, schema=SUMMARY_SCHEMA)
        self.assertEqual(0, self.runtime.counts["tools"])
        self.assertEqual(1, self.runtime.counts["invalid_tool_attempts"])

    def test_rub_price_and_legacy_lookup(self):
        self.assertEqual("18.30 RUB/adult", price_display({
            "amount_kopecks": 1830, "currency": "RUB", "price_unit": "adult_ticket",
            "price_kind": "listed", "includes_mandatory_fees": True,
        }, 2)["amount"])
        result = self.registry.execute("get_item", {"id": "train_back"})
        self.assertEqual("RUB", result["price"]["currency"])


@unittest.skipUnless(helsinki_available(), "Helsinki timezone data required")
class SearchCardTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        dataset, cls.request = load_pilot_case(load_config(ROOT / "configs/helsinki.ollama.toml"),
                                               "helsinki_smoke_01")
        cls.registry = ToolRegistry(dataset.catalogs, cls.request, Runtime("cards", limits=Limits(tools=1000)),
                                    snapshot_policy="helsinki_snapshot_v1")

    def search(self, kind, filters, offset=0, limit=20, *, model=True):
        return self.registry.execute("search_" + kind, {"filters_json": json.dumps(filters),
                                     "offset": offset, "limit": limit}, model_page=model)

    def test_all_348_rows_project_and_roundtrip_to_source(self):
        counts = {}
        for kind in ("transport", "stays", "places", "food"):
            counts[kind] = 0
            offset = 0
            while offset is not None:
                page = self.search(kind, {}, offset)
                cards = self.registry.search_view("search_" + kind, page)["items"]
                self.assertLessEqual(len(cards), 3)
                for row, card in zip(page["items"], cards, strict=True):
                    with self.subTest(kind=kind, id=row["id"]):
                        self.assertEqual(row["id"], card.get("offer_id", card.get("id")))
                        self.assertEqual(row, self.registry.execute("get_item", {"id": row["id"]}))
                        self.assertEqual(price_display(row["price"], self.request.adults), card["price"])
                        if kind == "transport":
                            for saved, shown in (("from_station", "from_id"), ("to_station", "to_id")):
                                self.assertEqual(row[saved]["id"], card[shown])
                            for key in ("departure_at", "arrival_at", "service_date", "availability_status"):
                                self.assertEqual(row[key], card[key])
                        elif kind == "stays":
                            self.assertEqual(row["original_fields"]["location_id"], card["location_id"])
                            for key in ("check_in_date", "check_out_date", "check_in_from", "check_out_until",
                                        "room_capacity_adults", "availability_status"):
                                self.assertEqual(row[key], card[key])
                            self.assertNotIn("group", card["price"])
                        else:
                            self.assertEqual(row["id"], card["location_id"])
                            for item in row["opening_hours"]:
                                expected = ([[i["start_at"], i["end_at"]] for i in item["intervals"]]
                                            if item["status"] == "open" else item["status"])
                                self.assertEqual(expected, card["opening_hours"][item["date"]])
                        if kind == "food":
                            self.assertEqual(row["meal_types"], card["meal_types"])
                            self.assertEqual(row["price_basis"], card["price_basis"])
                            self.assertEqual("walk-in", card["snapshot_policy"])
                    counts[kind] += 1
                offset = page["next_offset"]
        self.assertEqual({"transport": 122, "stays": 146, "places": 40, "food": 40}, counts)

    def test_filter_and_availability_contracts(self):
        names = {d["name"]: d for d in self.registry.definitions}
        self.assertNotIn("search_transfers", names)
        self.assertNotIn("get_reviews", names)
        self.assertNotIn("seat_class", names["search_transport"]["description"])
        returned = []
        offset = 0
        while offset is not None:
            page = self.search("stays", {"min_capacity": 2}, offset, model=False)
            returned.extend(i["room_capacity_adults"] for i in page["items"])
            offset = page["next_offset"]
        self.assertIn(3, returned)
        self.assertGreaterEqual(min(returned), 2)
        exact = self.search("stays", {"room_capacity_adults": 2})
        self.assertTrue(all(i["room_capacity_adults"] == 2 for i in exact["items"]))
        tag = self.search("places", {"tag": " MUSEUM "})
        self.assertEqual("museum", tag["filters"]["tag"])
        self.assertGreater(tag["total"], 0)
        self.assertTrue(all("museum" in category_tags(i["category"]) for i in tag["items"]))
        self.assertEqual(tag["query_id"], self.search("places", {"tag": "museum"})["query_id"])
        self.assertNotEqual(tag["query_id"], self.search("places", {"tag": "museum"}, 3)["query_id"])
        self.assertIn("diagnostic", self.search("places", {"tag": "nonexistent"}))

