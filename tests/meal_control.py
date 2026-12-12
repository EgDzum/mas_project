"""Separate development control with two long days and six explicit meals."""
from dataclasses import replace
from datetime import datetime

from src.temporal import Stop
from tests.temporal_control import witness


def meal_intent():
    intent = witness()
    stops = []
    for stop in intent.stops:
        stops.append(stop)
        day = stop.day
        if stop.kind == "visit":
            stops.append(Stop(f"lunch-{day.day}", "meal", day, 30, "walk", "hel_food_020", "lunch",
                              earliest=datetime.fromisoformat(f"{day}T12:30+02:00")))
        if stop.kind == "check_in" or (day.day == 20 and stop.kind == "visit"):
            stops.append(Stop(f"dinner-{day.day}", "meal", day, 45, "walk", "hel_food_012", "dinner",
                              earliest=datetime.fromisoformat(f"{day}T17:00+02:00")))
    return replace(intent, stops=tuple(stops), transport=replace(intent.transport, return_id="hel_transport_083"))
