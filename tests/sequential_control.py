"""Test choices only. No computed start times, transfer IDs or plan payloads."""
from src.contracts import jsonable
from src.llm import Reply
from tests.temporal_control import witness
from tests.test_task14_joint import search
from tests.test_workflow_decisions import response, tool


def replies():
    authored = witness()
    activities, meals = [], []
    for stop in authored.stops:
        row = {key: jsonable(getattr(stop, key)) for key in ("key", "day", "minutes", "mode")}
        if stop.kind == "meal":
            meals.append(dict(row, offer_id=stop.offer_id, meal_type=stop.meal_type, booking_id=None,
                              before_key="visit-" + str(stop.day.day), onward_mode=stop.mode))
        else:
            if stop.kind == "visit":
                row.update(offer_id=stop.offer_id, booking_id=None)
            activities.append(dict(row, kind=stop.kind))
    return [
        Reply(output=[search("search_transport", 1, direction="outbound"),
                      search("search_transport", 2, direction="return")]),
        Reply(output=[search("search_transport", 3, direction="return", departure_time_from="12:00")]),
        response(jsonable(authored.transport)),
        Reply(output=[search("search_stays", 1, city="Helsinki", min_capacity=2)]),
        Reply(output=[tool("get_route_matrix", {"origin_ids": ["station_helsinki_central"],
                      "destination_ids": ["hel_stay_loc_001", "hel_stay_loc_002", "hel_stay_loc_003"],
                      "mode": "walk"}, 2)]),
        response(jsonable(authored.stay)),
        Reply(output=[search("search_places", 1, city="Helsinki")]), Reply(text=""),
        response({"stops": activities, "return_mode": authored.return_mode}),
        Reply(output=[search("search_food", 1, city="Helsinki")]), Reply(text=""),
        response({"meals": meals}),
    ]
