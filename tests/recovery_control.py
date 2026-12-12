"""Historical replies and explicitly scripted extensions for TASK_24, never planner input."""
from copy import deepcopy
import json

from src.contracts import read_json
from src.intent_adapter import bind, project
from src.llm import Reply
from tests.routing_support import ROOT
from tests.test_task14_joint import search


def archive():
    result = []
    for call in read_json(ROOT/"docs/task_23_trace.json"):
        msg = call["answer"]["message"]
        calls = [dict(type="function_call", call_id=item["id"], **item["function"])
                 for item in msg.get("tool_calls") or []]
        result.append(Reply(text=msg.get("content") or "", output=calls or [msg]))
    return result


def batch(*branches):
    return Reply(text=json.dumps(dict(branches=branches, unresolved=[])))


def proposal(name, parent, value):
    return dict(id=name, parent_id=parent, decision=value, change="Development variation", tradeoff="More time")


def historic_content():
    replies = archive()
    choices = json.loads(replies[8].text)["branches"]
    for row in choices:
        row["decision"] = project(row["decision"])
    # The new non-transport discovery has a single turn. #5 was a recap,
    # #8 returned no additional cards.
    return replies[:4]+[replies[5], replies[6], batch(*choices)]


def repair_script():
    replies = historic_content()
    rejected = deepcopy(json.loads(replies[-1].text)["branches"][-1])
    replies.append(batch(rejected))  # deliberately repeat the failure
    replies += [Reply(output=[search("search_transport", 1, direction="return", departure_time_from="15:00")]),
                batch(proposal("late", "root", dict(outbound_id="hel_transport_004", return_id="hel_transport_069"))),
                batch(proposal("hotel", "v1.0r2.transport.late", dict(offer_id="hel_stay_003", rooms=1))),
                batch(proposal("day", "v1.0r2.accommodation.hotel", rejected["decision"]))]
    parent = "v1.0r2.activities.day"
    before = bind(rejected["decision"], parent)["stops"][1]["key"]
    meals = [dict(day=f"2026-12-{day}", minutes=45, mode="walk", offer_id="hel_food_002",
                  meal_type="lunch", booking_id=None, before_key=anchor, onward_mode="walk")
             for day, anchor in ((19, before), (20, "return"))]
    return replies + [Reply(output=[search("search_food", 1, city="Helsinki")]),
                      batch(proposal("lunch", parent, dict(meals=meals)))]
