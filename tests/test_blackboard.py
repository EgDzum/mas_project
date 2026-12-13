"""Offline agent actions, archived Valhalla evidence and independent replay."""
import json
import unittest
from unittest.mock import Mock, patch

from src.architectures.blackboard import Blackboard, early_question, question
from src.experiments import load_config
from src.helsinki_runs import persist_helsinki_run, replay_helsinki_run
from src.llm import ScriptedClient, validate_strict_schema, load_tokenizer
from src.profiles_v2 import Topic, development_profile
from src.runtime import LimitExceeded, Runtime
from tests.routing_support import ROOT
from tests.test_simple_mas import pool, read_json, replies, script, wire, proposal
from tests.test_planning_contract import decisions, page
from tests.test_single_agent_v4 import submit


def actions():
    batches = script(reverse=True)
    return [batches[i] for i in (1, 2, 3, 4, 5, 6, 8, 9, 11, 12)]


def responses(batches):
    for batch in batches:
        for name, args in batch:
            if name == "return_proposal":
                args.setdefault("conflicts", [])
                args.setdefault("topics", [])
    return replies(batches)


class BoardTests(unittest.TestCase):
    def setUp(self):
        pool.PoolTests.setUp(self)
        self.cfg = load_config(ROOT/"configs/helsinki.openrouter-blackboard-v1-gpt54-27k.toml")

    def simulate(self, batches, name="run", client=None):
        root = self.home/name
        client = client or ScriptedClient(responses(batches))
        with patch("src.routing.evidence.RoutingDataset.load", return_value=self.graph):
            result = persist_helsinki_run(root, self.cfg, "blackboard", self.req.id, client, self.profile,
                                          valhalla_client=self.http)
        events = [json.loads(line) for line in (root/"events.jsonl").read_bytes().splitlines()]
        self.assertNotEqual(result["status"], "error", str(events[-6:])[:700])
        self.assertEqual(read_json(root/"evaluation.json"), replay_helsinki_run(root, self.cfg, self.profile))
        return result, events, client

    def test_public_board(self):
        runner = wire.runner
        runner.check_profile(self.cfg)
        runner._apply_cost_cap(self.cfg, runner.BOARD54, runner.PROBE54, .60)
        with self.assertRaises(ValueError):
            runner._apply_cost_cap(self.cfg, runner.MAS54_V2, runner.PROBE54, .60)
        result, events, client = self.simulate(actions())
        self.assertEqual(result["status"], "snapshot_feasible")
        self.assertEqual(result["resources"]["board_publications"], 5)
        self.assertEqual(result["resources"]["questions"], 0)
        self.assertFalse(any(e["actor"] == "coordinator" for e in events))
        for i, req in enumerate(client.requests):
            data = json.loads(req["messages"][1]["content"])
            self.assertNotIn("target", data)
            self.assertEqual(len(data["board"]), i//2)
            for tool in req["tools"]:
                self.assertNotIn(tool["name"], ("delegate", "ask_user", "finish_search"))
                validate_strict_schema(tool["parameters"])
        self.assertIn("route_", str(data["board"]))

    def test_interrupt(self):
        for n in (8, 9):
            class Limited(ScriptedClient):
                def generate(self, *args):
                    if len(self.requests) == n:
                        raise LimitExceeded("token_reservation")
                    return super().generate(*args)
            result, _, _ = self.simulate([], str(n), Limited(responses(actions())))
            self.assertEqual(result["status"], "resource_limit")
            self.assertEqual(result["resources"]["submitted_count"], int(n == 9))

    def test_repair(self):
        a = actions()
        a[6][0][1]["program"]["stops"][1]["minutes"] = 1000  # Longer than the opening window.
        a[7][0][1]["conflicts"] = [dict(subject="logistics", issue="duration", change="restore duration")]
        a[8:] = [[submit(program=decisions()[3], parent="v1.3")], [proposal("v1.4", versions=True)],
                 [("review_candidate", {"version": "v1.4"})], [proposal("v1.4", versions=True)]]
        result, events, _ = self.simulate(a)
        self.assertEqual(result["status"], "snapshot_feasible")
        self.assertEqual(result["resources"]["board_conflicts"], 1)
        self.assertEqual([e["version"] for e in events if e["kind"] == "verification_receipt"], ["v1.4"])

    def test_multiple_candidates_published_even_if_omitted_from_summary(self):
        a = actions()
        alt = decisions()[4]
        a[0].append(page("food", 6))
        ids = a[1][0][1]["offer_ids"]
        for stop in alt["stops"]:
            if stop["kind"] == "meal" and stop["offer_id"] not in ids:
                ids.append(stop["offer_id"])
        a.insert(7, [submit(program=alt, parent="v1.3")])
        a[9].append(("review_candidate", {"version": "v1.4"}))
        result, events, client = self.simulate(a)
        self.assertEqual(result["resources"]["submitted_count"], 2)
        self.assertEqual(result["resources"]["verified_versions"], 2)
        self.assertEqual(len({e["binding"] for e in events if e["kind"] == "verification_receipt"}), 2)
        self.assertEqual(json.loads(client.requests[9]["messages"][1]["content"])["pending_verification"],
                         ["v1.3", "v1.4"])

    def test_empty_selection_wakes_only_missing_domain(self):
        a = actions()
        a.insert(3, [proposal()])
        a.insert(6, a.pop(4))
        result, events, _ = self.simulate(a)
        self.assertEqual(result["status"], "snapshot_feasible")
        roles = [e["actor"] for e in events if e["kind"] == "board_activation"]
        self.assertEqual(roles, ["places", "stay", "transport", "stay", "logistics", "verification"])

    def test_reject_modified_publication(self):
        from src.batch import seal_run
        _, events, _ = self.simulate(actions())
        root = self.home/"run"
        posts = [e for e in events if e["kind"] == "board_publication"]
        posts[-1]["result"]["parents"] = []
        (root/"events.jsonl").write_text("\n".join(map(json.dumps, events)), encoding="utf-8")
        seal_run(root)
        with self.assertRaisesRegex(ValueError, "blackboard publication"):
            replay_helsinki_run(root, self.cfg, self.profile)

    @unittest.skipUnless(wire.import_sdk, "SDK required")
    def test_sdk(self):
        recorded = []
        for i, reply in enumerate(responses(actions())):
            calls = [dict(id=c["call_id"], type="function", function=dict(name=c["name"], arguments=c["arguments"]))
                     for c in reply.output]
            row = wire.completion(content=None, calls=calls, finish="tool_calls")
            row["model"] = wire.runner.GPT54
            row["usage"]["completion_tokens_details"] = {"reasoning_tokens": 5}
            row["choices"][0]["message"]["reasoning_details"] = [
                dict(type="reasoning.encrypted", format="openai-responses-v1", data=str(i)+"opaque"*80)]
            recorded.append(row)
        params = dict(self.cfg["llm"])
        encoder = load_tokenizer(params.pop("tokenizer"))
        client, sent = wire.DiagnosticWireTests.client(self, *recorded, **params)
        client.encoder = encoder
        client.mode = "test"
        result, _, _ = self.simulate([], client=client)
        self.assertEqual(result["status"], "snapshot_feasible")
        self.assertEqual(len(sent), 10)
        self.assertEqual(result["resources"]["reasoning_tokens"], 50)

    def test_early_nomination_evidence_and_unknown(self):
        public = development_profile().public
        ev = Mock(request=self.req)
        stay = dict(role="stay", topics=[], offers=dict(
            a=dict(breakfast_included=False), b=dict(breakfast_included=True)))
        places = dict(role="places", topics=["pace"], blocks=[
            dict(label="day", stops=[dict(day="d", kind="visit", minutes=90)])])
        self.assertIsNone(early_question(ev, public, [stay], [], set())[0])
        stay["topics"] = ["breakfast"]
        self.assertEqual(early_question(ev, public, [stay, places], [], set())[0], Topic.BREAKFAST)
        self.assertEqual(early_question(ev, public, [stay, places], [], {"breakfast"})[0], Topic.PACE)
        stay["offers"]["b"]["breakfast_included"] = None
        self.assertIsNone(early_question(ev, public, [stay], [], set())[0])

    def test_early_answer_before_logistics_and_budget(self):
        board = Blackboard.__new__(Blackboard)
        board.reg, board.session = Mock(), Mock()
        board.rt = Runtime("early")
        board.rt.counts.update(llm_attempts=0, questions=0, tool_attempts=0)
        board.rt.limits = Mock(questions=3, llm_attempts=40, tools=70)
        board.answers, board.receipts, board.agenda = [], {}, {}
        board.session.pool = {}
        board.missing = lambda: {}
        board.reg.public_profile = development_profile().public
        board.session.evaluator.request = self.req
        board.session.evaluator.select.return_value = dict(checks=[], selected=[], rejected=[])
        board.handoffs = {"b1": dict(role="stay", topics=["breakfast"], offers=dict(
            a=dict(breakfast_included=True), b=dict(breakfast_included=False)))}
        board.reg.execute.return_value = dict(topic="breakfast", status="answered", answer=True)
        for calls, questions in ((32, 0), (0, 3)):
            board.rt.counts.update(llm_attempts=calls, questions=questions)
            self.assertFalse(board.clarify(early=True))
        board.rt.counts.update(llm_attempts=0, questions=0)
        self.assertTrue(board.clarify(early=True))
        self.assertEqual(board.agenda["logistics"], board.answers)
        self.assertFalse(board.clarify(early=True))
        board.reg.execute.assert_called_once_with("ask_user", {"topic": "breakfast"}, actor="blackboard")

    def test_questions_only_after_filtering(self):
        public = development_profile().public
        class Scores:
            request = self.req
            def public_score(self, facts, cost, p):
                return None, int(("breakfast included" in p.lodging) == facts)
        rows = [dict(snapshot=True, signature=i, cost=100, facts=bool(i%2)) for i in range(12)]
        s = dict(checks=rows, selected=list(range(10)), rejected=[dict(index=11, reason="duplicate")])
        proposed = {Topic.BREAKFAST}
        self.assertIsNone(question(Scores(), s, public, proposed, [])[0])
        s["rejected"].append(dict(index=10, reason="limit"))
        self.assertEqual(question(Scores(), s, public, proposed, [])[0], Topic.BREAKFAST)
        self.assertIsNone(question(Scores(), s, public, proposed, proposed)[0])
        self.assertIsNone(question(Scores(), s, public, set(), [])[0])

        # Isolate the agenda and question mechanism from route construction.
        board = Blackboard.__new__(Blackboard)
        board.reg, board.session = Mock(), Mock()
        board.rt = Runtime("board-topic")
        board.agenda, board.answers = {}, []
        board.receipts = dict.fromkeys(range(11))
        board.session.pool = board.receipts
        board.handoffs = {"b1": dict(role="stay", topics=["breakfast"])}
        board.reg.public_profile = public
        board.session.evaluator = Scores()
        board.session.evaluator.select = Mock(return_value=s)
        board.reg.execute.return_value = dict(topic="breakfast", status="unknown", answer=None)
        self.assertTrue(board.clarify())
        self.assertEqual(set(board.agenda), {"stay", "logistics"})
        self.assertFalse(board.clarify())
        board.reg.execute.assert_called_once_with("ask_user", {"topic": "breakfast"}, actor="blackboard")
