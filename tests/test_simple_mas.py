"""Authored actions only. Same offline Valhalla evidence as sequential pool."""
import json
import unittest
from unittest.mock import patch

from src.contracts import read_json
from src.experiments import load_config
from src.helsinki_runs import persist_helsinki_run, replay_helsinki_run
from src.llm import ScriptedClient, load_tokenizer, validate_strict_schema
from src.runtime import LimitExceeded
from tests import test_openrouter_helsinki as wire, test_sequential_pool as pool
from tests.routing_support import ROOT
from tests.test_planning_contract import decisions, page
from tests.test_single_agent_v2 import turns
from tests.test_single_agent_v4 import submit


def delegate(role, *ids):
    return "delegate", dict(specialist=role, task="Perform "+role, handoff_ids=list(ids))


def proposal(*ids, versions=False):
    return "return_proposal", dict(summary="Evidence", uncertainties=[],
                                   **{"versions" if versions else "offer_ids": list(ids)})


def script(reverse=False):
    t, s, _, program, _ = decisions()
    roles = {
        "transport": [[page("transport", 6), page("transport", 75)], [proposal(*t.values())]],
        "stay": [[page("stays")], [proposal(s["offer_id"])]],
        "places": [[page("places"), page("food")],
                   [proposal(*(x["offer_id"] for x in program["stops"] if "offer_id" in x))]],
    }
    order = list(reversed(roles)) if reverse else list(roles)
    return [[delegate(r) for r in order], *(step for r in order for step in roles[r]),
            [delegate("logistics", "h1", "h2", "h3")], [submit(t, s, program)],
            [proposal("v1.3", versions=True)], [delegate("verification", "h4")],
            [("review_candidate", dict(version="v1.3"))], [proposal("v1.3", versions=True)],
            [("inspect_pool", {})], [("finish_search", {})]]


def replies(batches):
    return turns([v for batch in batches for v in batch], list(map(len, batches)))


class TeamTests(unittest.TestCase):
    def setUp(self):
        pool.PoolTests.setUp(self)
        self.cfg = load_config(ROOT/"configs/helsinki.openrouter-mas-v1-gpt54-27k.toml")

    def simulate(self, batches, name="run", client=None):
        root = self.home/name
        client = client or ScriptedClient(replies(batches))
        with patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph):
            result = persist_helsinki_run(root, self.cfg, "mas", self.req.id, client, self.profile,
                                          valhalla_client=self.http)
        events = [json.loads(line) for line in (root/"events.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertNotEqual("error", result["status"], str(events[-4:])[:500])
        self.assertEqual(read_json(root/"evaluation.json"), replay_helsinki_run(root, self.cfg, self.profile))
        return result, events, client

    def test_orders_and_visibility(self):
        first_route = None
        for reverse in (False, True):
            actions = script(reverse)
            if reverse:
                # The same recorded route must be readable from the second run's own store.
                actions[11][:0] = [("get_route_details", {"route_id": first_route}),
                                   ("calculate_transport_fare", {"route_ids": [first_route]})]
            result, events, client = self.simulate(actions, str(reverse))
            self.assertEqual(result["status"], "snapshot_feasible")
            self.assertEqual(len(result["snapshot_plans"]), 1)
            self.assertEqual(result["resources"]["verified_versions"], 1)
            self.assertEqual(result["resources"]["tools"], 21 if reverse else 19)
            self.assertEqual(result["resources"]["invalid_tool_attempts"], 0)
            if not reverse:
                first_route = next(e["reference_id"] for e in result["snapshot_plans"][0]["items"]
                                   if e["type"] == "transfer")
                http_attempts = result["resources"]["valhalla_http_attempts"]
            else:
                self.assertEqual(result["resources"]["valhalla_http_attempts"], http_attempts)
                reads = {e["name"]: e["result"] for e in events
                         if e["actor"] == "verification" and e["kind"] == "tool_result"}
                self.assertEqual(reads["get_route_details"]["route_id"], first_route)
                self.assertEqual(reads["calculate_transport_fare"]["total_minor"], 0)
            for request in client.requests:
                tools = {t["name"] for t in request["tools"]}
                for tool in request["tools"]:
                    validate_strict_schema(tool["parameters"])
                self.assertIsNone(request["schema"])
                data = json.loads(request["messages"][1]["content"])
                self.assertNotIn("target", data)
                if "delegate" in tools:
                    self.assertEqual(tools, {"delegate", "inspect_pool", "finish_search", "ask_user"})
                if "search_stays" in tools:
                    self.assertNotIn("hel_transport_008", str(request))
                if "review_candidate" in tools:
                    self.assertIn("route_", str(data["handoffs"]))
            self.assertEqual(sum(r.get("llm_calls", 0) for r in result["resources"]["mas_roles"].values()), 15)
            self.assertEqual(len([e for e in events if e["kind"] == "verification_receipt"]), 1)

    def test_denied_and_corrected(self):
        actions = script()
        actions[0][:0] = [("finish_search", {}), page("places"), delegate("stay", "ghost")]
        actions[2].insert(0, proposal("hel_transport_080"))
        actions.insert(7, [delegate("logistics", "h1", "h2")])
        actions.insert(8, [actions[9][0]])
        actions.insert(9, [proposal(versions=True)])
        actions[13] = [delegate("verification", "h5")]
        actions[14].insert(0, ("review_candidate", dict(version="v1.99")))
        result, events, _ = self.simulate(actions)
        self.assertEqual(len(result["snapshot_plans"]), 1)
        self.assertEqual(result["resources"]["invalid_tool_attempts"], 6)
        self.assertEqual(result["resources"]["redelegations"], 1)
        self.assertEqual(result["resources"]["content_attempts"], 3)
        self.assertEqual(len([e for e in events if e["kind"] == "verification_receipt"]), 1)

    def test_interruption(self):
        for n in (10, 11, 12):
            class Limited(ScriptedClient):
                def generate(self, *args):
                    if len(self.requests) == n:
                        raise LimitExceeded("token_reservation")
                    return super().generate(*args)
            result, events, _ = self.simulate([], str(n), Limited(replies(script())))
            self.assertEqual(result["status"], "resource_limit")
            self.assertEqual(result["resources"]["submitted_count"], int(n == 12))
            self.assertEqual(result["resources"]["unverified_drafts"], int(n < 12))
            report = read_json(self.home/str(n)/"evaluation.json")
            self.assertEqual(report["metrics"]["SnapshotFeasible@1"], n == 12)

    def test_batch_cannot_exceed_budget(self):
        result, events, _ = self.simulate([[delegate("stay", "invented")]*46])
        self.assertEqual(result["status"], "resource_limit")
        self.assertEqual(result["resources"]["tool_attempts"], 45)
        self.assertEqual(result["resources"]["submitted_count"], 0)
        self.assertFalse(any(e["kind"] == "delegation" for e in events))

    def test_addressed_repair_after_temporal_conflict(self):
        actions = script()
        actions[8][0][1]["program"]["stops"][1]["minutes"] = 1000  # Longer than the opening window.
        actions[10:13] = [
            [delegate("logistics", "h3", "h4")],
            [submit(program=decisions()[3], parent="v1.3")],
            [proposal("v1.4", versions=True)],
            [delegate("verification", "h5")],
            [("review_candidate", {"version": "v1.4"})],
            [proposal("v1.4", versions=True)],
        ]
        result, events, client = self.simulate(actions)
        self.assertIn("empty_window", str(client.requests[10]))
        self.assertEqual(result["resources"]["repaired_children"], 1)
        self.assertEqual(result["resources"]["published_stay"], 1)
        self.assertEqual(result["resources"]["submitted_count"], 1)
        self.assertEqual(result["status"], "snapshot_feasible")

    def test_child_without_second_verification_remains_draft(self):
        actions = script()
        actions.insert(13, [delegate("logistics", "h3", "h4")])
        actions.insert(14, [submit(program=decisions()[3], parent="v1.3")])
        actions.insert(15, [proposal("v1.4", versions=True)])
        result, events, client = self.simulate(actions)
        self.assertEqual(result["resources"]["submitted_count"], 1)
        self.assertEqual(result["resources"]["unverified_drafts"], 1)
        self.assertEqual(result["resources"]["verified_versions"], 1)

    def test_clarify_repair_preserve_and_reverify(self):
        actions = script()
        _, _, _, _, alt = decisions()
        actions[13:13] = [[("ask_user", {"topic": "breakfast"})],
                          [delegate("logistics", "h1", "h2", "h3", "h4")],
                          [submit(program=alt, parent="v1.3")], [proposal("v1.4", versions=True)],
                          [delegate("verification", "h6")], [("review_candidate", {"version": "v1.4"})],
                          [proposal("v1.4", versions=True)]]
        for x in alt["stops"]:
            if x["kind"] == "meal" and x["offer_id"] not in actions[6][0][1]["offer_ids"]:
                actions[6][0][1]["offer_ids"].append(x["offer_id"])
        actions[5].append(page("food", 6))
        result, events, client = self.simulate(actions)
        self.assertEqual(result["resources"]["questions"], 1)
        self.assertEqual(result["resources"]["submitted_count"], 2)
        self.assertEqual(result["resources"]["published_transport"], 1)
        self.assertEqual(result["resources"]["published_stay"], 1)
        self.assertEqual(result["resources"]["published_program"], 2)
        self.assertGreater(result["resources"]["compiler_route_reuses"], 0)
        self.assertTrue(json.loads(client.requests[15]["messages"][1]["content"])["answers"]["breakfast"])
        proofs = [e["binding"] for e in events if e["kind"] == "verification_receipt"]
        self.assertEqual(len(set(proofs)), 2)

    def test_receipt_tampering(self):
        from src.batch import seal_run
        self.simulate(script())
        root = self.home/"run"
        path = root/"events.jsonl"
        events = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()]
        next(e for e in events if e["kind"] == "verification_receipt")["binding"] = "forged"
        path.write_text("\n".join(map(json.dumps, events)), encoding="utf-8")
        seal_run(root)
        with self.assertRaisesRegex(ValueError, "verification receipt"):
            replay_helsinki_run(root, self.cfg, self.profile)

    def test_cap(self):
        runner = wire.runner
        runner.check_profile(self.cfg)
        runner._apply_cost_cap(self.cfg, runner.MAS54, runner.PROBE54, .60)
        for args in [(runner.RUN54_27K, runner.PROBE54, .60), (runner.MAS54, None, .60),
                     (runner.MAS54, runner.PROBE54, .61)]:
            with self.assertRaises(ValueError):
                runner._apply_cost_cap(self.cfg, *args)
        with patch.dict(self.cfg["limits"], output_tokens=20000), self.assertRaises(ValueError):
            runner.check_profile(self.cfg)

    @unittest.skipUnless(wire.import_sdk, "SDK required")
    def test_sdk(self):
        responses = []
        for i, reply in enumerate(replies(script())):
            calls = [dict(id=c["call_id"], type="function", function=dict(name=c["name"], arguments=c["arguments"]))
                     for c in reply.output]
            response = wire.completion(content=None, calls=calls, finish="tool_calls")
            response["model"] = wire.runner.GPT54
            response["usage"]["completion_tokens_details"] = {"reasoning_tokens": 5}
            response["choices"][0]["message"]["reasoning_details"] = [
                dict(type="reasoning.encrypted", format="openai-responses-v1", data=str(i)+"opaque"*80)]
            responses.append(response)
        params = dict(self.cfg["llm"])
        client, sent = wire.DiagnosticWireTests.client(self, *responses,
                                                      **{k: v for k, v in params.items() if k != "tokenizer"})
        client.encoder = load_tokenizer(params["tokenizer"])
        client.mode = "test"
        result, events, _ = self.simulate([], client=client)
        self.assertEqual(result["status"], "snapshot_feasible")
        self.assertEqual(len(sent), 15)
        self.assertEqual(result["resources"]["reasoning_tokens"], 75)
        last = {}
        requests = [x for x in events if x["kind"] == "llm_request"]
        for i, ((_, payload), e) in enumerate(zip(sent, requests, strict=True)):
            self.assertNotIn("response_format", payload)
            self.assertEqual(payload["reasoning"], {"effort": "medium"})
            for message in payload["messages"]:
                if message["role"] == "assistant":
                    self.assertEqual(message["reasoning_details"], last[e["actor"]])
            last[e["actor"]] = responses[i]["choices"][0]["message"]["reasoning_details"]
