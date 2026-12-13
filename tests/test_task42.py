"""No network. Reproduce the TASK_41 failure and exercise both MAS protocols."""
from base64 import b64decode
from hashlib import sha256
import json
import unittest
from unittest.mock import patch

from src.contracts import read_json
from src.helsinki_runs import persist_helsinki_run, replay_helsinki_run
from src.llm import load_tokenizer
from tests import test_blackboard as board, test_simple_mas as simple
from tests.helsinki_smoke import key
from tests.test_task39 import config
from tests.routing_support import ROOT


def fixture_replies(turns):
    for reply in board.responses(turns):
        yield completion(reply)


def completion(reply):
    calls = [dict(id=c["call_id"], type="function", function=dict(name=c["name"], arguments=c["arguments"]))
             for c in reply.output if c.get("type") == "function_call"]
    row = board.wire.completion(content=reply.text or None, calls=calls, finish="tool_calls" if calls else "stop")
    row["model"] = board.wire.runner.GPT54
    row["usage"]["completion_tokens_details"] = {"reasoning_tokens": 5}
    return row


class AccountingTests(unittest.TestCase):
    def test_run_id(self):
        runner = board.wire.runner
        runner._apply_cost_cap(config("blackboard-v1"), runner.BOARD42_RETRY, runner.PROBE54, 1.20)
        for label in ("pool-v2", "single-v4", "mas-v2"):
            with self.assertRaises(ValueError):
                runner._apply_cost_cap(config(label), runner.BOARD42_RETRY, runner.PROBE54, 1.20)


@unittest.skipUnless(board.wire.import_sdk, "SDK required")
class RetryTests(unittest.TestCase):
    simulate = board.BoardTests.simulate

    def setUp(self):
        board.pool.PoolTests.setUp(self)
        self.cfg = config("blackboard-v1")
        self.sleep = self.enterContext(patch("src.llm.time.sleep"))

    def client(self, sequence):
        import httpx
        params = dict(self.cfg["llm"])
        encoder = load_tokenizer(params.pop("tokenizer"))
        client, _ = board.wire.DiagnosticWireTests.client(self, **params)
        client.encoder = encoder
        client.mode = "test"
        self.sent = []
        responses = iter(sequence)
        def handle(request):
            self.sent.append(request.content)
            row = next(responses)
            if row == 402:
                meta = dict(limit_source="openrouter_in_flight_budget", reason="in_flight_budget_exhausted")
                return httpx.Response(402, headers={"Retry-After": "120"},
                                      json={"error": dict(code=402, metadata=meta)})
            return httpx.Response(200, json=row)
        http = self.enterContext(httpx.Client(transport=httpx.MockTransport(handle)))
        client.client = client.sdk.OpenAI(api_key="offline", http_client=http, max_retries=0,
                                         base_url=params["base_url"])
        return client

    def test_two_retries_on_final_logical_turn(self):
        actions = board.actions()
        actions.insert(-1, [("read_state", {"version": "v1.3"})])
        rows = list(fixture_replies(actions))
        rows[-1:-1] = [402, 402]
        result, events, _ = self.simulate([], client=self.client(rows))
        self.assertEqual(result["status"], "snapshot_feasible")
        self.assertEqual(self.sent[-3:], [self.sent[-1]]*3)
        requests = [e for e in events if e["kind"] == "llm_request"]
        self.assertEqual([e["logical_call"] for e in requests[-3:]], [11]*3)
        self.assertEqual([e["physical_attempt"] for e in requests[-3:]], [11, 12, 13])
        self.assertEqual(result["resources"]["mas_roles"]["verification"]["llm_attempts"], 5)
        post = [e for e in events if e["kind"] == "board_publication"][-1]
        self.assertEqual(post["used"]["llm_calls"], 3)
        self.assertEqual(post["physical_attempts"], 5)
        self.assertEqual(self.sleep.call_count, 2)

    def test_local_stop_preserves_only_receipts(self):
        for reviewed in (True, False):
            a = board.actions()[:8]
            read = [("read_state", {"version": "v1.3"})]
            a.extend([board.actions()[8] if reviewed else read, read, read])
            if not reviewed:
                a += board.actions()[8:]
            rows = list(fixture_replies(a))
            rows.insert(8, 402)
            result, events, _ = self.simulate([], name=str(reviewed), client=self.client(rows))
            posts = [e["result"] for e in events if e["kind"] == "board_publication"
                     and e["actor"] == "verification"]
            self.assertTrue(posts[0]["partial"])
            self.assertEqual(posts[0]["new_reviews"], ["v1.3"] if reviewed else [])
            self.assertEqual(list(posts[0]["versions"]), posts[0]["new_reviews"])
            self.assertEqual(len(posts), 1 if reviewed else 2)
            self.assertEqual(result["resources"]["local_stops"], 1)
            self.assertEqual(result["status"], "snapshot_feasible")

    def test_physical_reserve_returns_partial_instead_of_agent_error(self):
        rows = list(fixture_replies(board.actions()))
        rows[-1] = 402
        client = self.client(rows)
        generate = client.generate
        def near_deadline(messages, tools, rt, actor, schema=None):
            if actor == "verification" and rt.counts.get("candidate_checks") == 2:
                # Only one send plus the protected closing slot remains.
                rt.counts["llm_attempts"] = rt.limits.llm_attempts - 2
            return generate(messages, tools, rt, actor, schema)
        client.generate = near_deadline
        result, events, _ = self.simulate([], client=client)
        self.assertEqual(result["status"], "snapshot_feasible")
        self.assertEqual(result["resources"]["verified_versions"], 1)
        self.assertEqual(result["resources"]["llm_attempts"], 39)
        post = [e for e in events if e["kind"] == "board_publication"][-1]
        self.assertEqual(post["result"]["stop_reason"], "assignment_reserve")
        self.assertEqual(post["used"]["llm_calls"], 1)
        self.sleep.assert_not_called()

    def test_single_and_fixed_same_accounting(self):
        from tests.test_single_agent_v4 import granularity
        from tests.test_recovery_pool import RecoveryTests, repair_script
        RecoveryTests.setUp(self)
        for label, turns in (("single-v4", granularity("C")), ("pool-v2", repair_script())):
            self.cfg = config(label)
            path = self.home/label
            rows = [completion(reply) for reply in turns]
            i = next((i for i, r in enumerate(rows) if r["choices"][0]["finish_reason"] == "stop"), 0)
            rows.insert(i, 402)
            client = self.client(rows)
            with patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph):
                result = persist_helsinki_run(path, self.cfg, self.cfg["architecture"], self.req.id, client,
                                              self.profile, valhalla_client=self.http)
            self.assertEqual(result["status"], "snapshot_feasible")
            self.assertEqual(result["resources"]["llm_attempts"], len(rows))
            self.assertEqual(result["resources"]["llm_calls"], len(rows)-1)
            self.assertEqual(self.sent[i], self.sent[i+1])
            self.assertEqual(read_json(path/"evaluation.json"), replay_helsinki_run(path, self.cfg, self.profile))

    def test_simple_mas_same_accounting(self):
        self.cfg = config("mas-v2")
        rows = [completion(reply) for reply in simple.replies(simple.script())]
        rows[11:13] = [402, rows[11], 402, rows[12]]
        result, events, _ = simple.TeamTests.simulate(self, [], client=self.client(rows))
        self.assertEqual(result["status"], "snapshot_feasible")
        end = next(e for e in events if e["kind"] == "assignment_end" and e["actor"] == "verification")
        self.assertEqual((end["used"]["llm_calls"], end["physical_attempts"]), (2, 4))
        self.assertEqual(result["resources"]["llm_attempts"], 17)
        self.assertEqual(result["resources"]["llm_calls"], 15)

    def test_task41_archived_prefix_then_authored_continuation(self):
        root = ROOT/self.cfg["runs_dir"]/board.wire.runner.BOARD41_RETRY/"full"
        if not root.exists():
            self.skipTest("Local TASK_41 archive unavailable")
        self.assertEqual(replay_helsinki_run(root, self.cfg, self.profile), read_json(root/"evaluation.json"))
        events = [json.loads(line) for line in (root/"events.jsonl").read_bytes().splitlines()]
        self.assertEqual(read_json(root/"result.json")["status"], "error")
        rows = []
        for e in events:
            if e["kind"] == "llm_response":
                rows.append(e["raw"])
            if e["kind"] == "llm_http_outcome":
                self.assertEqual(e["http_status"], 402)
                self.assertTrue(e["payment"]["confirmed_in_flight"])
                self.assertEqual(e["payment"]["retry_after_seconds"], 120)
                rows.append(402)
            if e["kind"] == "valhalla_http_response":
                raw = b64decode(e["response_b64"])
                self.assertEqual(sha256(raw).hexdigest(), e["response_sha256"])
                self.http.records[key(e["action"], e["request"])] = dict(status=e["http_status"], body=json.loads(raw))
        self.assertEqual(len(rows), 16)
        self.assertEqual(events[395]["retry_decision"], "assignment_reserve")
        # No model output exists after the failed request. Reuse the selected
        # offers for pending stay and transport, without inventing new evidence.
        posts = {e["actor"]: e["result"] for e in events if e["kind"] == "board_publication"}
        versions = [e["version"] for e in events if e["kind"] == "verification_receipt"]
        rows.extend(fixture_replies([[simple.proposal(*versions, versions=True)],
                                     [simple.proposal(*posts["stay"]["offers"])],
                                     [simple.proposal(*posts["transport"]["offers"])]]))
        result, trace, _ = self.simulate([], client=self.client(rows))
        self.assertEqual(result["status"], "snapshot_feasible")
        self.assertEqual(result["snapshot_plans"], read_json(root/"result.json")["snapshot_plans"])
        self.assertEqual([c.args[0] for c in self.sleep.call_args_list], [120]*4)
        self.assertEqual(self.sent[15], self.sent[16])
        self.assertEqual(result["resources"]["verified_versions"], 4)
        self.assertEqual(result["resources"]["llm_attempts"], 19)
        self.assertEqual(result["resources"]["llm_calls"], 15)
        self.assertEqual(next(e["reason"] for e in trace if e["kind"] == "agent_stop"), "board_quiescent")
