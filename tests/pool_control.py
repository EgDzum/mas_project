"""Hand-authored decisions for engineering measurements only. No planner imports this module."""
import json
from src.llm import Reply
from tests.sequential_control import replies
from tests.test_workflow_decisions import tool


def script(n):
    def page(kind, offset, i, **filters):
        return tool("search_"+kind, dict(offset=offset, limit=6, filters_json=json.dumps(filters)), i)

    def branch(i, parent, decision, change, tradeoff):
        return dict(id=str(i), parent_id=parent, decision=decision, change=change, tradeoff=tradeoff)

    def stage(calls, branches):
        return [Reply(output=calls), Reply(text=""),
                Reply(text=json.dumps(dict(branches=branches, unresolved=[])))]

    tickets = [branch(1, "root", dict(outbound_id="hel_transport_008", return_id="hel_transport_076"),
                      "06:35 outbound", "Earlier return, more evening time at home"),
               branch(2, "root", dict(outbound_id="hel_transport_009", return_id="hel_transport_080"),
                      "07:04 outbound", "More time on Sunday, later arrival home")]
    lodging = [branch(1, "v1.0.transport.1", dict(offer_id="hel_stay_003", rooms=1),
                      "Hotel F6", "Breakfast included, less flexible"),
               branch(2, "v1.0.transport.2", dict(offer_id="hel_stay_133", rooms=1),
                      "Citybox", "Cancellation flexibility without breakfast")]
    activities, meals = [], []
    # Each row specifies its own parent and both days. No product of catalogs.
    variants = [(1, 1, 2, 2, 3), (2, 6, 7, 4, 3), (1, 7, 1, 2, 4),
                (2, 2, 3, 3, 4), (1, 6, 1, 4, 2), (2, 3, 1, 2, 3),
                (1, 1, 2, 3, 4), (2, 6, 7, 2, 4), (1, 7, 1, 4, 3), (2, 2, 3, 4, 2)]
    base = replies()
    for i, (h, first, second, cafe, other) in enumerate(variants[:n], 1):
        parent = (i-1) % 6 + 1
        if i <= 6:
            visits = json.loads(base[8].text)["decision"]
            for stop, ref in zip((s for s in visits["stops"] if s["kind"] == "visit"), (first, second)):
                stop.update(offer_id=f"hel_place_{ref:03}", minutes={6: 75, 7: 60}.get(ref, 90))
            activities.append(branch(i, f"v1.0.accommodation.{h}", visits, f"Visits {first}, {second}",
                                     "Short historic visit" if 7 in (first, second) else "Museum focus"))
        food = json.loads(base[11].text)["decision"]
        for stop, ref in zip(food["meals"], (cafe, other)):
            stop.update(offer_id=f"hel_food_{ref:03}", meal_type="snack" if ref == 3 else "breakfast")
        meals.append(branch(i, f"v1.0.activities.{parent}", food, f"Cafes {cafe}, {other}",
                            "Light snack" if 3 in (cafe, other) else "Higher food allowance"))
    return (stage([page("transport", 6, 1), page("transport", 75, 2)], tickets[:n]) +
            stage([page("stays", 0, 1), page("stays", 132, 2)], lodging[:n]) +
            stage([page("places", 0, 1), page("places", 6, 2)], activities) +
            stage([page("food", 0, 1)], meals))
