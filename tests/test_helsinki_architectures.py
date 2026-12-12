import json
import unittest
from copy import deepcopy
from unittest.mock import patch

from src.batch import verify_run
from src.architectures.workflow import shortlist
from src.contracts import parse_submission, read_json
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case, persist_helsinki_run, replay_helsinki_run
from src.llm import Reply, ScriptedClient
from src.selection import conditional_candidates, select
from tests.helsinki_smoke import (CONFIG, OUTBOUND, PROFILE, RETURN, STAY, RecordedClient,
                                 city_requests, controls)
from tests.mock_clients import summary
from tests.routing_support import scratch
from tests.test_architectures import tool_reply
from tests.test_routing import helsinki_available


ARCHITECTURES = ("workflow", "single_agent", "mas")
CASES = ("helsinki_a", "helsinki_b", "helsinki_c")


def proposal(objects=(), ids=(), plan=None):
    return Reply(text=json.dumps({"summary": "Replay of selected saved evidence", "object_ids": objects,
                                  "route_ids": ids, "plans_json": json.dumps([plan] if plan else []), "uncertainties": []}))


def final(plan):
    return Reply(text=json.dumps({"status": "completed" if plan else "no_feasible_plan", "plans_json": json.dumps([plan] if plan else []),
                                  "explanation": "Engineering replay", "unresolved": [] if plan else ["Valhalla 442 for the requested link"]}))


def conversation(architecture, case, plan):
    requests = city_requests(case)
    ids = [e["reference_id"] for e in plan["items"] if e["type"] == "transfer"] if plan else []
    route_calls = [tool_reply("get_route", args, i+30) for i, args in enumerate(requests)]
    if plan:
        route_calls.append(tool_reply("get_route", requests[0], 50))  # cache is local to this run
    ask = tool_reply("ask_user", {"topic": "interests", "text": "Your interests?", "options": []}, 21)
    validate = tool_reply("validate_plan", {"plan_json": json.dumps(plan)}, 90) if plan else None
    domains = (("transport", "search_transport", [OUTBOUND, RETURN]), ("stay", "search_stays", [STAY]),
               ("places", "search_food", ["hel_food_022" if case == "helsinki_b" else "hel_food_003"]))

    def search(tool, ids):
        return tool_reply(tool, {"filters_json": json.dumps({"id": ids[0]}), "offset": 0, "limit": 1})

    def replies():
        if architecture == "workflow":
            yield summary()
            yield ask
            yield summary()
            for _, tool, ids_ in domains:
                yield search(tool, ids_)
                yield proposal(ids_)
            yield from route_calls
            if validate:
                yield validate
            yield proposal(ids=ids, plan=plan)
            yield final(plan)
        elif architecture == "single_agent":
            # Starts with routing, then probes and validates its own search results.
            yield from route_calls
            yield ask
            for _, tool, ids_ in reversed(domains):
                yield search(tool, ids_)
            if validate:
                yield validate
            yield final(plan)
        else:
            sent = []
            for role, tool, ids_ in (*domains, ("logistics", None, []), ("verification", None, [])):
                chosen = list(sent[-3:]) if role in {"logistics", "verification"} else []
                yield tool_reply("delegate", {"specialist": role, "task": "Use relevant addressed evidence", "handoff_ids": chosen})
                if role == "transport":
                    yield ask
                if tool:
                    yield search(tool, ids_)
                    yield proposal(ids_)
                elif role == "logistics":
                    yield from route_calls
                    yield proposal(ids=ids, plan=plan)
                else:
                    if plan:
                        yield tool_reply("get_route_details", {"route_id": ids[0]}, 91)
                        yield validate
                    yield proposal(ids=ids[:1])
                message = client.requests[-1]["messages"][-1]
                sent.append(json.loads(message["output"])["handoff_id"])
            yield final(plan)

    client = ScriptedClient(replies())
    return client


@unittest.skipUnless(helsinki_available(), "Helsinki timezone data required")
class HelsinkiArchitectureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.path = cls.enterClassContext(scratch())
        cls.config = load_config(CONFIG)
        # Offline suites need the real recorded responses, not the bulky local GTFS archive.
        from src.routing import RoutingDataset
        from src.routing.evidence import RouteEvidence
        from src.routing.locations import LocationCatalog
        from src.routing.service import RoutingService
        from src.routing.store import RouteStore
        from datetime import date

        def replay_routing(dataset, graph_manifest, path, *, access_path, client):
            assert isinstance(client, RecordedClient)
            pinned = dataset.manifest["routing"]
            types = {"hsl_31M2": 1, "hsl_31M1": 1, "hsl_1019": 4}
            graph = RoutingDataset(pinned["valhalla_version"], pinned["osm_sha256"], pinned["gtfs_sha256"],
                                   frozenset(date(2026, 12, day) for day in range(10, 24)), types)
            locations = dataset.locations.with_additional(LocationCatalog.load(access_path))
            store = RouteStore(path)
            return (RoutingService(locations, graph, store, client=client, tileset_last_modified=pinned["tileset_last_modified"]),
                    RouteEvidence(store, locations, dataset.manifest, dataset.fares))

        cls.enterClassContext(patch("tests.helsinki_smoke.open_routing", side_effect=replay_routing))
        cls.enterClassContext(patch("src.helsinki_runs.open_routing", side_effect=replay_routing))
        cls.plans = controls(cls.config, RecordedClient(), cls.path / "controls")

    def test_three_scenarios_three_architectures_route_handoffs_and_sealed_replay(self):
        shared = {}
        for case in CASES:
            for architecture in ARCHITECTURES:
                with self.subTest(case=case, architecture=architecture):
                    target = self.path / f"{case}-{architecture}"
                    client = conversation(architecture, case, self.plans[case])
                    result = persist_helsinki_run(target, self.config, architecture, case, client, PROFILE,
                                                  valhalla_client=RecordedClient())
                    self.assertTrue(verify_run(target))
                    manifest = read_json(target / "manifest.json")
                    keys = tuple(manifest[k] for k in ("request_hash", "snapshot_hash", "model", "limits", "cache_policy"))
                    self.assertEqual(keys, shared.setdefault(case, keys))
                    evaluation = read_json(target / "evaluation.json")
                    self.assertEqual(evaluation, replay_helsinki_run(target, self.config, PROFILE))
                    self.assertEqual(("insufficient_data", []), (result["status"], result["plans"]))
                    self.assertFalse(evaluation["metrics"]["success_at_5"])
                    resources = result["resources"]
                    self.assertEqual(1, resources["questions"])
                    requests = json.dumps(client.requests)
                    self.assertNotIn('"weights"', requests)
                    self.assertNotIn('"comfort": "high"', requests)
                    events = [json.loads(line) for line in (target / "events.jsonl").read_text(encoding="utf-8").splitlines()]
                    if architecture == "workflow":
                        stages = [e["stage"] for e in events if e["kind"] == "stage"]
                        self.assertEqual(["analysis", "clarification", "transport", "stay", "places", "logistics", "generation"], stages[:7])
                    elif architecture == "mas":
                        self.assertEqual(["transport", "stay", "places", "logistics", "verification"],
                                         [e["specialist"] for e in events if e["kind"] == "delegation"])
                        self.assertTrue(any(e.get("handoff_ids") for e in events))
                        if self.plans[case]:
                            self.assertTrue(any(e.get("actor") == "verification" and e.get("name") == "get_route_details" for e in events))
                            self.assertIn(self.plans[case]["items"][1]["reference_id"], requests)
                    else:
                        self.assertFalse(any(e["kind"] in {"stage", "delegation"} for e in events))
                    index = read_json(target / "route_index.json")
                    if case == "helsinki_c":
                        self.assertFalse(result["conditional_plans"])
                        self.assertFalse(index["route_ids"])
                        self.assertTrue(any("cannot certify" in issue for issue in result["unresolved"]))
                        self.assertTrue(any(e.get("result", {}).get("error_code") == 442 for e in events if isinstance(e.get("result"), dict)))
                    else:
                        self.assertEqual(1, resources["route_cache_hits"])
                        self.assertEqual(3 * len(city_requests(case)) + 1, resources["valhalla_http_attempts"])
                        self.assertEqual(1, len(result["conditional_plans"]))
                        conditional = evaluation["conditional_plans"][0]
                        self.assertTrue(conditional["conditional"])
                        codes = {i["code"] for i in conditional["conditions"]}
                        self.assertTrue({"UNKNOWN_AVAILABILITY", "UNKNOWN_FULL_PRICE"} <= codes)
                        if case == "helsinki_b":
                            self.assertIn("UNKNOWN_HSL_FARE", codes)
                        self.assertEqual(len(city_requests(case)), len(index["final_route_ids"]))
                    (target / "route_index.json").write_text("{}", encoding="utf-8")
                    self.assertFalse(verify_run(target))
                    with self.assertRaisesRegex(ValueError, "incomplete or changed"):
                        replay_helsinki_run(target, self.config, PROFILE)

    def test_limits_and_independent_deduplication(self):
        plan = self.plans["helsinki_a"]
        duplicate = deepcopy(plan)
        duplicate["id"] = "different-title"
        duplicate["items"][1]["label"] = "same movement, different wording"
        report = read_json(self.path / "controls/helsinki_a.json")["report"]
        rejected = [{"plan": p, "report": report} for p in (plan, duplicate)]
        self.assertEqual(1, len(conditional_candidates(rejected, 10)))
        submission = {"status": "completed", "explanation": "", "unresolved": [], "plans_json": json.dumps([plan] * 10)}
        self.assertEqual(10, len(parse_submission(submission, limit=10)["plans"]))
        with self.assertRaises(ValueError):
            parse_submission(submission)
        limited = {**self.config, "limits": {**self.config["limits"], "valhalla_http_attempts": 2}}
        result = persist_helsinki_run(self.path / "limit", limited, "single_agent", "helsinki_a",
                                      conversation("single_agent", "helsinki_a", plan), PROFILE, valhalla_client=RecordedClient())
        self.assertEqual(("budget_exhausted", 2), (result["status"], result["resources"]["valhalla_http_attempts"]))

    def test_workflow_prunes_incompatible_offers_but_keeps_unknown_availability(self):
        _, request = load_pilot_case(self.config, "helsinki_a")
        stay = {"id": "unknown", "check_in_date": "2026-12-19", "check_out_date": "2026-12-20", "city": "Helsinki",
                "room_capacity_adults": 2, "requested_adults": 2, "requested_rooms": 1, "availability_status": "unknown"}
        kept = shortlist("stay", {"objects": [stay, {**stay, "id": "sold-out", "availability_status": "unavailable"},
                                              {**stay, "id": "bad-date", "check_out_date": "2026-12-21"}]}, request)
        self.assertEqual([stay], kept["objects"])
        self.assertEqual(["sold-out", "bad-date"], kept["pruned_object_ids"])

    def test_strict_filter_keeps_up_to_ten_nondominated_materially_distinct_plans(self):
        dataset, request = load_pilot_case(self.config, "helsinki_a")
        plans = [deepcopy(self.plans["helsinki_a"]) for _ in range(10)]
        for i, p in enumerate(plans):
            p["id"] = str(i)
            p["selected_stay"]["reference_id"] = str(i)
        def evidence(c, r, p, **kwargs):
            i = int(p["id"])
            return {"valid": True, "cost": 100+i, "walking": 100-i, "travel": 10,
                    "utility": {k: 0.0 for k in ("culture", "food", "comfort", "pace", "economy", "quiet", "location")}, "modes": ()}
        with patch("src.selection.features", side_effect=evidence):
            selected, _ = select(dataset.catalogs, request, [*plans, deepcopy(plans[0])], limit=10)
        self.assertEqual(10, len(selected))
