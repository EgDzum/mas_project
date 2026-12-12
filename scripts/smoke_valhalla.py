"""Exercise the local Helsinki Valhalla HTTP API and save the requests and responses."""

import argparse
import json
import math
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener


ROOT = Path(__file__).resolve().parents[1]
LOCAL = ROOT / "infrastructure" / "valhalla" / ".local"
BASE_URL = "http://127.0.0.1:8002"
CENTRAL = {"lat": 60.1719, "lon": 24.9414}
# Entrance to Senate Square from Aleksanterinkatu.
SENATE_SQUARE = {"lat": 60.1692, "lon": 24.9525}
ITAKESKUS = {"lat": 60.21028, "lon": 25.07806}
KANNELMAKI = {"lat": 60.23972, "lon": 24.87639}
VUOSAARI = {"lat": 60.20734, "lon": 25.14449}


def require(condition, message):
    if not condition:
        raise ValueError(message)


def route_request(costing, start, end):
    return {"costing": costing, "locations": [start, end], "units": "kilometers"}


def transit_request(day, time, start=CENTRAL, end=ITAKESKUS):
    return {
        **route_request("multimodal", start, end),
        "date_time": {"type": 1, "value": f"{day}T{time}"},
        "costing_options": {"transit": {"use_transfers": 1.0, "use_rail": 0.9}},
    }


def positive(value):
    return type(value) in (float, int) and math.isfinite(value) and value > 0


def check_status(body, version):
    require(body["version"] == version, f"Unexpected Valhalla version: {body['version']}")
    require(body["has_tiles"] is True, "No loaded tiles")
    require(body["has_transit_tiles"] is True, "No loaded transit tiles")
    require(body["has_admins"] is True and body["has_timezones"] is True, "Missing admin/timezone DB")
    require(positive(body["tileset_last_modified"]), "Missing tileset timestamp")


def check_route(body, mode=None):
    trip = body["trip"]
    summary = trip["summary"]
    require(trip["status"] == 0 and trip["units"] == "kilometers", "Unexpected trip status or units")
    require(positive(summary["length"]) and positive(summary["time"]), "No positive route length or duration")
    maneuvers = [maneuver for leg in trip["legs"] for maneuver in leg["maneuvers"]]
    require(maneuvers, "No maneuvers")
    if mode:
        require(any(maneuver["travel_mode"] == mode for maneuver in maneuvers), f"Missing {mode} maneuvers")
    return maneuvers


def check_transit(body, departure, *, transfer=False):
    legs = []
    for maneuver in check_route(body):
        info = maneuver.get("transit_info", {})
        stops = info.get("transit_stops", [])
        if maneuver.get("travel_mode") != "transit" or not info.get("onestop_id") or len(stops) < 2:
            continue
        board = stops[0].get("departure_date_time")
        alight = stops[-1].get("arrival_date_time")
        if board and alight and all(stop.get("assumed_schedule") is False for stop in (stops[0], stops[-1])):
            legs.append((info["onestop_id"], board, alight))
    require(legs, "Missing a transit ride with a GTFS line and timed boarding/alighting stops")
    require(legs[0][1][:16] >= departure, f"Boarding precedes the requested time: {legs[0]}")
    if transfer:
        require(any(first[0] != second[0] and first[2][:16] <= second[1][:16]
                    for first, second in zip(legs, legs[1:])), "No transfer between distinct GTFS lines")
    return legs


def check_matrix(body):
    rows = body["sources_to_targets"]
    require(body["units"] == "kilometers", "Unexpected matrix units")
    require(len(rows) == 2 and all(len(row) == 2 for row in rows), "Expected a 2×2 matrix")
    for i, row in enumerate(rows):
        for j, cell in enumerate(row):
            require((cell["from_index"], cell["to_index"]) == (i, j), "Unexpected matrix cell indices")
            require(positive(cell["distance"]) and positive(cell["time"]), f"Unreachable matrix cell {i}, {j}")


def check_error(body):
    require(type(body["error_code"]) is int and body["error"], "Missing Valhalla error code or message")


class SmokeRun:
    def __init__(self):
        self.opener = build_opener(ProxyHandler({}))
        self.results = []

    def test(self, name, endpoint, payload, validate, *, status=200):
        case = {"name": name, "endpoint": endpoint, "request": payload, "passed": False}
        self.results.append(case)
        encoded = json.dumps(payload).encode("utf-8") if payload is not None else None
        request = Request(BASE_URL + endpoint, data=encoded, headers={"Content-Type": "application/json"})
        try:
            try:
                response = self.opener.open(request, timeout=30)
            except HTTPError as error:
                response = error
            with response:
                case["http_status"] = response.code
                raw = response.read().decode("utf-8", errors="replace")
            case["response"] = raw
            case["response"] = json.loads(raw)
            require(case["http_status"] == status, f"Expected HTTP {status}, received {case['http_status']}")
            result = validate(case["response"])
            case["passed"] = True
            print(f"PASS {name} (HTTP {status})")
            return result
        except (URLError, OSError, ValueError, KeyError, TypeError, IndexError) as error:
            case["diagnostic"] = str(error)
            print(f"FAIL {name}: {error}")
            return None


def smoke(manifest, day):
    run = SmokeRun()
    run.test("status", "/status", {"verbose": True}, lambda body: check_status(body, manifest["valhalla"]["version"]))
    run.test("route_pedestrian", "/route", route_request("pedestrian", CENTRAL, SENATE_SQUARE),
             lambda body: check_route(body, "pedestrian"))
    run.test("route_auto", "/route", route_request("auto", CENTRAL, ITAKESKUS),
             lambda body: check_route(body, "drive"))
    departures = {}
    for time in ("08:00", "13:00"):
        request = transit_request(day, time)
        departure = request["date_time"]["value"]
        departures[time] = run.test(f"route_multimodal_{time}", "/route", request,
                                    lambda body: check_transit(body, departure))
    morning, afternoon = departures.values()
    different = bool(morning and afternoon and morning[0][1] != afternoon[0][1])
    run.results.append({"name": "multimodal_departures_differ", "passed": different,
                        "morning": morning, "afternoon": afternoon})
    print(f"{'PASS' if different else 'FAIL'} multimodal_departures_differ")
    request = transit_request(day, "08:00", KANNELMAKI, VUOSAARI)
    run.test("route_multimodal_transfer", "/route", request,
             lambda body: check_transit(body, request["date_time"]["value"], transfer=True))
    for mode in ("pedestrian", "auto"):
        run.test(f"matrix_{mode}", "/sources_to_targets",
                 {"costing": mode, "sources": [CENTRAL, SENATE_SQUARE],
                  "targets": [ITAKESKUS, VUOSAARI], "units": "kilometers", "verbose": True}, check_matrix)
    run.test("invalid_costing", "/route", route_request("invalid", CENTRAL, ITAKESKUS), check_error, status=400)
    request = transit_request(day, "invalid")
    run.test("invalid_departure", "/route", request, check_error, status=400)
    return run.results


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--date", type=date.fromisoformat, help="Override the departure date (YYYY-MM-DD, Helsinki local time)")
    parser.add_argument("--report", type=Path, default=LOCAL / "smoke_valhalla.json")
    args = parser.parse_args()
    report = {"base_url": BASE_URL, "started_at_utc": datetime.now(timezone.utc).isoformat(), "tests": []}
    try:
        manifest = json.loads((LOCAL / "manifest.json").read_text(encoding="utf-8"))
        service_dates = [date.fromisoformat(day) for day in manifest["gtfs"]["imported_service_dates"]]
        tomorrow = date.today() + timedelta(days=1)
        day = args.date or next((day for day in service_dates if day >= tomorrow and day.weekday() < 5), None)
        require(day in service_dates, "No matching date in the imported HSL schedule. Refresh GTFS or choose --date.")
        report["departure_date_helsinki"] = day.isoformat()
        report["input_manifest"] = manifest
        report["tests"] = smoke(manifest, day)
    except (OSError, ValueError, KeyError) as error:
        report["setup_error"] = str(error)
        print(f"FAIL setup: {error}")
    args.report.parent.mkdir(parents=True, exist_ok=True)
    args.report.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Report: {args.report}")
    return 0 if report["tests"] and all(case["passed"] for case in report["tests"]) else 1


if __name__ == "__main__":
    raise SystemExit(main())
