"""Authored controls. Never imported by production planning code."""
from dataclasses import replace
from datetime import date, datetime

from src.architectures.decisions import StayDecision, TransportDecision
from src.contracts import read_json
from src.temporal import PlanningIntent, Stop
from tests.routing_support import FIXTURES


def witness():
    source = read_json(FIXTURES / "task14_witness_decisions.json")["witness"]
    stops = []
    mode = None
    for event in source["itinerary"]["events"]:
        kind = event["kind"]
        if kind == "transfer":
            mode = event["mode"]
        elif kind not in {"outbound", "return", "buffer"}:
            idx = event["activity_index"]
            activity = source["activities"]["activities"][idx] if idx is not None else {}
            day = date.fromisoformat(activity["date"]) if activity else date(2026, 12, 20 if kind == "check_out" else 19)
            stops.append(Stop(f"{kind}-{day.day}", kind, day, event["duration_minutes"], mode,
                              activity.get("offer_id"), activity.get("meal_type"), activity.get("booking_id")))
    return PlanningIntent(TransportDecision(**source["transport"]), StayDecision(**source["stay"]), tuple(stops), mode)


def stages():
    full = witness()
    return (PlanningIntent(full.transport), PlanningIntent(full.transport, full.stay),
            replace(full, stops=tuple(x for x in full.stops if x.kind != "meal")), full)


def sunday(clock):
    return datetime.fromisoformat("2026-12-20T" + clock + "+02:00")


def remote(fixed):
    a = witness()
    breakfast = sunday("10:15") if fixed else None
    stops = tuple(replace(x, earliest=breakfast, latest=breakfast, depart_at=sunday("10:10"))
                  if x.key == "meal-20" else x for x in a.stops)
    changes = {"check_in-19": {"minutes": 20}, "rest-19": {"minutes": 420},
               "visit-20": {"offer_id": "hel_place_002"}}
    return replace(a, stay=StayDecision("hel_stay_001", 1),
                   stops=tuple(replace(x, **changes.get(x.key, {})) for x in stops),
                   transport=replace(a.transport, return_id="hel_transport_069"))
