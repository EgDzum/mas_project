from copy import deepcopy
from datetime import datetime
from types import SimpleNamespace
import unittest

from src.event_contract import comfort_view
from src.experiment_contract import COMMON_IMPLEMENTATIONS, FLASH_LIMITS, FLASH
from src.experiments import load_config
from tests.test_deepseek import runner


class FlashTests(unittest.TestCase):
    def test_board_can_lower_but_not_raise_flash_reservation(self):
        cfg = load_config("configs/helsinki.openrouter-blackboard-flash.toml")
        args = cfg, "helsinki_smoke_01-flash-blackboard-22", "flash-probe-2f4be237b12c"
        self.assertEqual(runner._apply_cost_cap(*args, .02215)["limits"], FLASH_LIMITS)
        for cap in (None, 0, -.01, .051, float("nan")):
            with self.assertRaises(ValueError):
                runner._apply_cost_cap(*args, cap)

    def test_common_profiles(self):
        for arch, version in COMMON_IMPLEMENTATIONS.items():
            cfg = load_config(f"configs/helsinki.openrouter-{arch}-flash.toml")
            runner.check_profile(cfg)
            self.assertEqual(cfg["implementation_version"], version)
            self.assertEqual(cfg["limits"], FLASH_LIMITS)
            self.assertEqual(cfg["llm"]["model"], FLASH)
            self.assertEqual(cfg["llm"]["generation"], {"reasoning": {"enabled": False}})
            bad = deepcopy(cfg)
            bad["llm"]["generation"]["reasoning"]["enabled"] = True
            with self.assertRaises(ValueError):
                runner.check_profile(bad)

    def test_working_copy_has_inherited_stops_and_local_edit_target(self):
        from src.event_contract import working_copy, design_tools
        from src.planning import Draft
        from src.temporal import Stop
        from datetime import date
        stop = Stop(key="event", day=date(2027, 2, 1), kind="visit", minutes=30,
                    mode="walk", offer_id="museum")
        issue = dict(code="budget", keys=["stop:event"], deficit_minor=500)
        state = dict(status="conflict", diagnostic=issue)
        session = SimpleNamespace(versions={"root": Draft(), "edited": Draft(stops=(stop,))},
                                  states={"edited": state}, feedback={}, pool={})
        tools = [dict(name=name) for name in ("schedule_state", "edit_program", "submit_intent")]
        self.assertEqual([x["name"] for x in design_tools(tools, session)], ["edit_program", "submit_intent"])
        view = working_copy(session)
        self.assertEqual(view["parent"], "edited")
        self.assertEqual(view["stops"][0][3], "museum")
        self.assertEqual(view["conflict"], dict(code="budget", positions=[1], deficit_minor=500))
        self.assertNotIn("positions", issue)
        session.states.clear()
        self.assertEqual(design_tools(tools, session), tools)

    def test_flash_full_submission_and_replay(self):
        from tests import flat_control, test_single_agent_v4 as single
        single.IntentTests.setUp(self)
        self.cfg = load_config("configs/helsinki.openrouter-single_agent-flash.toml")
        from tests.routing_support import FIXTURES
        from src.contracts import read_json
        # The pilot places the final walk closer to departure than TASK_22.
        self.http.records.update(read_json(FIXTURES / "flash_return_http.json"))
        result, _, requests = single.IntentTests.simulate(self, flat_control.replies(single.granularity("C")))
        names = {t["name"] for t in requests[-1]["tools"]}
        self.assertIn("edit_program", names)
        self.assertNotIn("review_candidate", names)
        self.assertEqual(result["resources"]["submitted_snapshot_feasible_count"], 1)
        self.assertEqual(result["resources"]["limits"]["input_tokens"], 400000)

    def test_read_remains_accessible_until_edit_or_reschedule(self):
        from src.architectures.single_agent_v4 import Progress
        state = dict(status="conflict", events=[], route_ids=[])
        result = dict(version="v1", content={}, schedule=state)
        events = [dict(kind="tool_result", name="read_state", result=result)]
        session = SimpleNamespace(states={"v1": state})
        reg = SimpleNamespace(runtime=SimpleNamespace(events=events), planning=session)
        self.assertEqual(Progress.pinned_read(reg),
                         dict(version="v1", content={}, schedule=dict(status="conflict", events=[])))
        self.assertEqual(state["route_ids"], [])
        session.states["v1"] = dict(state, status="scheduled")
        self.assertIsNone(Progress.pinned_read(reg))
        session.states["v1"] = state
        events.append(dict(kind="state_published"))
        self.assertIsNone(Progress.pinned_read(reg))

    def test_board_data_and_verification_survive_projection(self):
        import json
        from src.contracts import read_json
        from tests import test_blackboard as board, flat_control
        from tests.routing_support import FIXTURES
        board.BoardTests.setUp(self)
        self.cfg = load_config("configs/helsinki.openrouter-blackboard-flash.toml")
        self.http.records.update(read_json(FIXTURES / "flash_return_http.json"))
        batches = flat_control.actions(board.actions())
        batches[7][0][1]["after_review"] = "done"
        batches[1][0][1]["conflicts"] = [dict(subject="places", issue="tradeoff", change="compare")]
        result, events, client = board.BoardTests.simulate(self, batches)
        self.assertEqual(result["resources"]["verified_versions"], 1)
        self.assertEqual(result["resources"]["submitted_snapshot_feasible_count"], 1)
        self.assertEqual(result["resources"]["mas_roles"]["places"]["activations"], 1)
        data = json.loads(client.requests[6]["messages"][1]["content"])
        self.assertTrue(all("facts" in post for post in data["board"]))
        self.assertIn("route_", client.requests[-1]["messages"][1]["content"])

    def test_room_time_is_not_station_wait(self):
        rest = SimpleNamespace(kind="rest", start_at=datetime.fromisoformat("2026-03-01T22:30+02:00"),
                               duration_minutes=480)
        state = SimpleNamespace(events=[rest], walking_minutes={"2026-03-01": 41.03},
                                waits=[dict(kind="occupied_room", seconds=12000),
                                       dict(kind="before_terminal_buffer", seconds=4200, location_id="station")])
        before = deepcopy(state)
        facts = comfort_view(state)
        self.assertEqual(state, before)
        self.assertEqual(facts["longest_wait_outside_room"]["minutes"], 70)
        self.assertEqual(facts["local_rest"][0][1], "2026-03-02T06:30+02:00")
