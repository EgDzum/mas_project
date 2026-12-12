"""Deterministic pilot controls and recording of actual local Valhalla responses."""

import argparse
import json
from pathlib import Path
from urllib.error import HTTPError

from src.checks import validate_trip
from src.contracts import read_json, write_json
from src.experiments import load_config
from src.helsinki_runs import load_pilot_case
from src.routing import ValhallaClient
from src.routing.evidence import RouteEvidence, open_routing
from src.routing.exceptions import ValhallaError
from src.routing.store import RouteStore
from src.runtime import Runtime
from src.tools import ToolRegistry
from tests.routing_support import FIXTURES, ROOT, scratch


CONFIG = ROOT / "configs/helsinki.experiment.toml"
RECORDING = FIXTURES / "helsinki_pilot_routes.json"
PROFILE = {"weights": {"culture": 0.6, "economy": 0.4}, "answers": {"comfort": "high", "interests": ["culture"]}}
STATION, HOTEL, STAY = "station_helsinki_central", "hel_stay_loc_003", "hel_stay_003"
OUTBOUND, RETURN = "hel_transport_015", "hel_transport_080"


def at(day, hour):
    return f"2026-12-{day}T{hour}+02:00"


def edge(day, start, end, hour, mode="walk"):
    return {"origin_id": start, "destination_id": end, "mode": mode,
            "departure_datetime": at(day, hour), "options": None}


def city_requests(case):
    if case == "helsinki_c":
        return [edge(19, "hel_place_032", "hel_place_018", "12:45", "public_transport")]
    morning = ([edge(19, STATION, "hel_food_003", "11:00"), edge(19, "hel_food_003", "hel_place_001", "12:05"),
                edge(19, "hel_place_001", HOTEL, "13:50")] if case == "helsinki_a" else
               [edge(19, STATION, "hel_food_022", "11:00", "public_transport"),
                edge(19, "hel_food_022", STATION, "12:40", "public_transport"),
                edge(19, STATION, "hel_place_001", "13:30"), edge(19, "hel_place_001", HOTEL, "15:45")])
    return [*morning, edge(20, HOTEL, "hel_place_017", "10:20"),
            edge(20, "hel_place_017", "hel_food_004", "11:25"), edge(20, "hel_food_004", STATION, "12:35")]


def control_plan(case, dataset, routes):
    """Fixed engineering witness, never called by a production planner."""
    route_iter = iter(routes)
    events = []

    def add(day, kind, id, start, end, **extra):
        events.append({"id": f"event-{len(events) + 1}", "day": day - 18, "type": kind, "reference_id": id,
                       "label": kind, "start_at": start, "end_at": end, **extra})

    def fixed(day, kind, id, start, end, **extra):
        add(day, kind, id, at(day, start), at(day, end), **extra)

    def move(day):
        route = next(route_iter)
        if route["status"] not in {"ok", "walk_only", "schedule_unverified"}:
            raise ValueError(f"Control route cannot support a plan: {route}")
        add(day, "transfer", route["route_id"], route["departure_datetime"], route["arrival_datetime"],
            origin_id=route["origin_id"], destination_id=route["destination_id"], mode=route["requested_mode"], quantity=2)

    def train(day, id):
        offer = next(i for i in dataset.catalogs["transport"].items if i.id == id)
        add(day, "transport", id, offer.departure_at.isoformat(), offer.arrival_at.isoformat(), quantity=2)

    train(19, OUTBOUND)
    if case == "helsinki_a":
        move(19)
        fixed(19, "meal", "hel_food_003", "11:15", "12:00", quantity=2, meal_type="lunch")
        move(19)
        fixed(19, "visit", "hel_place_001", "12:15", "13:45", quantity=2)
        move(19)
        fixed(19, "check_in", STAY, "14:15", "14:30")
    else:
        move(19)
        fixed(19, "meal", "hel_food_022", "11:50", "12:35", quantity=2, meal_type="lunch")
        move(19)
        move(19)
        fixed(19, "visit", "hel_place_001", "14:00", "15:30", quantity=2)
        move(19)
        fixed(19, "check_in", STAY, "16:05", "16:20")
    add(19, "rest", STAY, at(19, "22:30"), at(20, "08:00"))
    fixed(20, "check_out", STAY, "10:00", "10:15")
    move(20)
    fixed(20, "visit", "hel_place_017", "10:35", "11:20", quantity=2)
    move(20)
    fixed(20, "meal", "hel_food_004", "11:45", "12:30", quantity=2, meal_type="lunch")
    move(20)
    fixed(20, "buffer", STATION, "18:25", "19:00")
    train(20, RETURN)
    assert next(route_iter, None) is None
    return {"id": f"{case}-control", "schema_version": "0.2.0", "is_template": False,
            "snapshot_id": dataset.manifest["dataset_id"], "scenario_id": case, "timezone": "Europe/Helsinki",
            "selected_stay": {"reference_id": STAY, "rooms": 1, "nights": 1}, "items": events,
            "total_cost_minor": None, "validation_status": "not_checked", "unresolved_items": []}


def key(action, payload):
    return action + ":" + json.dumps(payload, sort_keys=True, ensure_ascii=False)


class RecordingClient(ValhallaClient):
    def __init__(self):
        super().__init__()
        self.records = {}

    def request(self, action, payload):
        try:
            result = super().request(action, payload)
        except ValhallaError as exc:
            self.records[key(action, payload)] = {"status": exc.http_status, "body": {"error_code": exc.error_code,
                                                    "error": str(exc).removeprefix(f"/{action}: ")}}
            raise
        self.records[key(action, payload)] = {"status": 200, "body": result}
        return result


class RecordedClient(ValhallaClient):
    """Replay exact recorded request bodies via the production HTTP retry/accounting path."""
    def __init__(self, path=RECORDING):
        super().__init__(retries=0)
        self.records = read_json(path)
        self._opener = self

    def open(self, request, timeout):
        import io
        record = self.records[key(request.full_url.rsplit("/", 1)[-1], json.loads(request.data))]
        stream = io.BytesIO(json.dumps(record["body"]).encode())
        if record["status"] != 200:
            raise HTTPError(request.full_url, record["status"], "Recorded Valhalla error", {}, stream)
        return stream


def controls(config, client, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    results = {}
    for case in ("helsinki_a", "helsinki_b", "helsinki_c"):
        dataset, request = load_pilot_case(config, case)
        service, evidence = open_routing(dataset, ROOT / config["graph_manifest"], output / f"{case}.sqlite",
                                         access_path=ROOT / config["routing_access"], client=client)
        registry = ToolRegistry(dataset.catalogs, request, Runtime(case), routing=service, route_evidence=evidence)
        routes = [registry.execute("get_route", args) for args in city_requests(case)]
        if case == "helsinki_c":
            report = routes[0]
            assert report["error_code"] == 442, report
            plan = None
        else:
            plan = control_plan(case, dataset, routes)
            reopened = RouteEvidence(RouteStore(evidence.store.path, read_only=True), evidence.locations, evidence.manifest, evidence.fares)
            report = validate_trip(dataset.catalogs, request, plan, route_evidence=reopened).to_dict()
            assert report["exit_code"] == 3, (case, report["violations"], report["input_errors"])
            if case == "helsinki_b":
                assert any(r["transit_segments"] for r in routes), routes
        write_json(output / f"{case}.json", {"mode": "deterministic_control", "request": request,
                    "routes": routes, "plan": plan, "report": report})
        results[case] = plan
    return results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    parser.add_argument("--record", type=Path, help="Use live local Valhalla and save raw response evidence to a new file")
    args = parser.parse_args()
    if args.record and args.record.exists():
        parser.error("recording path must be new")
    client = RecordingClient() if args.record else RecordedClient()
    controls(load_config(CONFIG), client, args.output)
    if args.record:
        write_json(args.record, client.records)


if __name__ == "__main__":
    main()
