"""Recheck decisions from the original four DeepSeek traces, without generation."""
from collections import Counter
import json
from types import SimpleNamespace
import unittest

from src.architectures.blackboard import Blackboard
from src.architectures.decisions import ArgumentIssue, require_shape
from src.architectures.joint_workflow import Evidence
from src.architectures.sequential import decide
from src.architectures.sequential_pool import BranchLimits, schema
from src.architectures.simple_mas import Team
from src.contracts import strict_json
from src.llm import Reply, ScriptedClient
from src.planning import INTENT_TOOLS, PlanningSession
from src.runtime import Runtime
from tests.test_task44 import archive, events


def recorded(role):
    path = archive(f"dsv4-{role}-01")
    if not path.exists():
        raise unittest.SkipTest("Local DeepSeek diagnostic unavailable")
    return events(path)


def requests(rows):
    for event in rows:
        if event["kind"] == "llm_response":
            incoming = rows[event["parent_id"]-1]["payload"]["messages"][1]["content"]
            message = event["raw"]["choices"][0]["message"]
            yield json.loads(incoming), message, event["actor"]


class RecordedDecisions(unittest.TestCase):
    def test_fixed_wrong_kind_and_missing_search(self):
        rows = recorded("workflow")
        invalid, structured = 0, 0
        for data, message, _ in requests(rows):
            stage = data["stage"]
            calls = message.get("tool_calls") or []
            batch = schema(stage, BranchLimits(), content=True)
            if not calls:
                require_shape(stage, strict_json(message["content"]), batch)
                structured += 1
            if stage != "activities" or not calls:
                continue
            rt = Runtime("recorded")
            reg = SimpleNamespace(runtime=rt, workflow_contract="sequential_pool_v2",
                                  definitions=[dict(name=k) for k in ("get_item", "search_places")])
            client = ScriptedClient([Reply(output=[
                dict(call_id=c["id"], type="function_call", **c["function"]) for c in calls])])
            choices, notes = decide(client, reg, stage, data, Evidence(reg), data["revision"], batch=batch)
            self.assertEqual([], choices)
            self.assertTrue(notes[0].startswith("not_searched"))
            self.assertEqual(rt.counts["llm_calls"], 1)
            self.assertEqual(rt.counts["invalid_tool_attempts"], len(calls))
            invalid += len(calls)
        self.assertEqual((invalid, structured), (8, 4))

    def test_single_and_logistics_first_failure(self):
        for role, expected in (("mas", (1, 1, 2)), ("single_agent", (6, 4, 2))):
            invalid = Counter()
            team = Team.__new__(Team)
            team.versions = set()
            single = PlanningSession.__new__(PlanningSession)
            single.versions = {"root": None}
            single.tools = INTENT_TOOLS
            single.runtime = Runtime("recorded")
            single.finished, single.cursor, single.facts = False, 0, Evidence(None)
            for data, message, _ in requests(recorded(role)):
                for call in message.get("tool_calls") or []:
                    f = call["function"]
                    if f["name"] != "submit_intent":
                        continue
                    try:
                        args = strict_json(f["arguments"])
                        require_shape("submit_intent", args, INTENT_TOOLS["submit_intent"][1])
                        if role == "mas":
                            team.admit("logistics", "submit_intent", args, data["handoffs"])
                        else:
                            single.execute("submit_intent", args, role)
                    except ArgumentIssue as err:
                        d = err.diagnostic
                        self.assertFalse(d["applied"])
                        self.assertTrue(d["path"])
                        invalid[d["code"]] += 1
                        if d["code"] == "unknown_version":
                            self.assertEqual(d["allowed"], ["root"])
                        if d["code"] == "schema_error" and role == "mas":
                            self.assertEqual(d["path"], ["program", "stops", 3, "mode"])
                    except json.JSONDecodeError as err:
                        self.assertGreater(err.pos, 0)
                        invalid["syntax"] += 1
                    else:
                        self.fail("An original invalid edit was accepted")
            self.assertEqual(tuple(invalid[k] for k in ("syntax", "schema_error", "unknown_version")), expected)

    def test_board_b1_b6(self):
        rows = recorded("blackboard")
        board = Blackboard.__new__(Blackboard)
        board.rt = SimpleNamespace(pricing={"model": next(e["model"] for e in rows if e["kind"] == "llm_request")})
        board.waiting_logistics = []
        board.versions, board.answers, board.conflicts, board.retries = set(), [], set(), set()
        board.offered, board.agenda, board.turns, board.receipts = {}, {}, Counter(), {}
        board.reg = SimpleNamespace(request=SimpleNamespace(constraints=SimpleNamespace(
            activities_on_both_dates=True, meals_on_both_dates=True)))
        for e in rows:
            if e["kind"] == "board_activation":
                board.turns[e["actor"]] += 1
                board.agenda.pop(e["actor"], None)
            if e["kind"] == "board_publication":
                board.notify(e["result"])
        self.assertEqual(board.missing(), {"places": ["places", "food"]})
        self.assertIn("places", board.agenda)
        self.assertNotIn("logistics", board.agenda)
        self.assertEqual(len(board.conflicts), 3)
        denied = 0
        for data, message, role in requests(rows):
            board.cards = {role: {k: row for table in data["seen"].values()
                                  for k, row in table["rows"].items()}}
            for call in message.get("tool_calls") or []:
                f = call["function"]
                if f["name"] != "return_proposal":
                    continue
                args = strict_json(f["arguments"])
                outside = [i for i, ref in enumerate(args["offer_ids"]) if ref not in board.cards[role]]
                if outside:
                    with self.assertRaises(ArgumentIssue) as err:
                        board.proposal(role, args)
                    self.assertEqual(err.exception.diagnostic["invalid_indices"], outside)
                    self.assertFalse(err.exception.diagnostic["applied"])
                    denied += 1
        self.assertEqual(denied, 3)
