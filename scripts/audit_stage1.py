r"""Read-only stage-one audit on isolated copies; never invokes an LLM client.

Usage: .\.venv\Scripts\python.exe -B scripts/audit_stage1.py --output reports/stage1_audit_20261023
Add --tests to run the existing offline suite in the isolated workspace.
"""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from copy import deepcopy
import csv
from hashlib import sha256
import json
from pathlib import Path
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from src.offline import deny_network
from src.assumptions import load_context
from src.catalog import load_catalogs, load_public_scenario
from src.checks import validate_trip
from src.contracts import jsonable
from src.evidence import supported_fields, valid_url
from src.runtime import Limits, Runtime
from src.selection import identity
from src.tools import ToolRegistry


def read(path):
    return json.loads(path.read_text(encoding="utf-8"))


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def inventory(excluded):
    result = {}
    for name in ("data", "evaluation", "runs", "reports", "src", "tests", "scripts", "docs", "configs", "prompts"):
        for p in (ROOT / name).rglob("*"):
            if p.is_file() and not p.is_relative_to(excluded) and "__pycache__" not in p.parts:
                result[p.relative_to(ROOT).as_posix()] = sha256(p.read_bytes()).hexdigest()
    for name in ("README.md", "pyproject.toml", "requirements.lock.txt", ".env.example", "TASK.txt"):
        p = ROOT / name
        if p.exists():
            result[name] = sha256(p.read_bytes()).hexdigest()
    return result


def summarize(report):
    return {k: report[k] for k in ("overall_status", "exit_code", "evaluation_mode", "event_count",
                                  "violations", "incomplete_data", "input_errors", "cost")}


def catalog_summary(catalogs, request):
    result = {}
    for kind, document in catalogs.items():
        rows = document.items
        result[kind] = {
            "count": len(rows), "ids": [r.id for r in rows],
            "price_kinds": dict(Counter(r.price.price_kind for r in rows)),
            "numeric_full_fee_prices": [r.id for r in rows if r.price.amount_kopecks is not None and r.price.includes_mandatory_fees is True],
            "price_supported_by_dated_evidence": [r.id for r in rows if "price" in supported_fields(r.source)],
            "availability": dict(Counter(getattr(r, "availability_status", "not_in_schema") for r in rows)),
            "source_url_and_checked_at": sum(bool(valid_url(r.source.source_url) and r.source.checked_at) for r in rows),
            "searchable_fields": sorted(ToolRegistry._row(rows[0])) if rows else [],
        }
    transports = []
    for r in catalogs["transport"].items:
        expected = (request.origin_city, request.destination_city) if r.direction == "outbound" else (request.destination_city, request.origin_city)
        transports.append({"id": r.id, "mode": r.mode, "direction": r.direction,
            "date": r.service_date.isoformat(), "departure": jsonable(r.departure_at), "arrival": jsonable(r.arrival_at),
            "price": jsonable(r.price), "availability": r.availability_status,
            "matches_dev01_cities_date": (r.from_station.city, r.to_station.city) == expected and
                r.service_date == (request.start_date if r.direction == "outbound" else request.end_date)})
    result["transport"]["offers"] = transports
    stays = []
    for r in catalogs["stays"].items:
        stays.append({"id": r.id, "name": r.name, "city": r.city, "price": jsonable(r.price),
            "dates_match": (r.check_in_date, r.check_out_date) == (request.start_date, request.end_date),
            "city_match": r.city == request.destination_city,
            "capacity": r.room_capacity_adults, "quoted_adults": r.requested_adults, "quoted_rooms": r.requested_rooms,
            "availability": r.availability_status, "check_in_from": r.check_in_from, "check_out_until": r.check_out_until})
    result["stays"]["offers"] = stays
    for kind in ("places", "food"):
        result[kind]["offers"] = [{"id": r.id, "name": r.name, "city": r.city,
            "category": getattr(r, "category", None), "price": jsonable(r.price),
            "booking_required": getattr(r, "booking_required", getattr(r, "reservation_required", None)),
            "booking_confirmations": jsonable(r.booking_confirmations), "opening_hours": jsonable(r.opening_hours)}
            for r in catalogs[kind].items]
    # Structured latitude/longitude only. Coordinates embedded in map URLs are not an object coordinate schema.
    result["coordinates"] = {"objects_with_structured_latitude_longitude": [],
        "note": "Station/Stay/Place/Food schemas contain no coordinate fields; design coordinates are a synthetic grid."}
    return result


def coverage(catalogs, request, out, name):
    nodes = {r.id for kind in ("stays", "places", "food") for r in catalogs[kind].items
             if r.city == request.destination_city}
    for r in catalogs["transport"].items:
        for station in (r.from_station, r.to_station):
            if station.id and station.city == request.destination_city:
                nodes.add(station.id)
    nodes = sorted(nodes)
    rows = catalogs["transfers"].items
    days = [request.start_date.isoformat(), request.end_date.isoformat()]
    output = {"nodes": nodes, "node_count": len(nodes), "directed_pairs": len(nodes)*(len(nodes)-1),
              "modes": dict(Counter(r.mode for r in rows)), "by_date": {},
              "saved_edges": [{"id": r.id, "from_id": r.from_id, "to_id": r.to_id,
                               "date": r.applicable_date.isoformat(), "mode": r.mode,
                               "duration_minutes": r.duration_minutes, "distance_meters": r.distance_meters,
                               "price": jsonable(r.price), "walking_minutes": r.walking_minutes,
                               "departure_windows": jsonable(r.departure_windows)} for r in rows]}
    missing = []
    for day in days:
        edges = [r for r in rows if r.applicable_date.isoformat() == day and r.from_id in nodes and r.to_id in nodes]
        pairs = {(r.from_id, r.to_id) for r in edges}
        adjacency = defaultdict(set)
        for a, b in pairs:
            adjacency[a].add(b)
        reachable_pairs = set()
        for origin in nodes:
            seen, pending = {origin}, [origin]
            while pending:
                for target in adjacency[pending.pop()]:
                    if target not in seen:
                        seen.add(target)
                        pending.append(target)
            reachable_pairs.update((origin, target) for target in seen if target != origin)
        for a in nodes:
            for b in nodes:
                if a != b and (a, b) not in pairs:
                    missing.append({"date": day, "from_id": a, "to_id": b,
                                    "graph_path_exists_ignoring_time": (a, b) in reachable_pairs})
        output["by_date"][day] = {"edge_records": len(edges), "direct_pairs": len(pairs),
            "reachable_pairs_ignoring_time": len(reachable_pairs),
            "missing_direct_pairs": len(nodes)*(len(nodes)-1)-len(pairs),
            "unreachable_in_saved_graph": len(nodes)*(len(nodes)-1)-len(reachable_pairs),
            "pairs_per_mode": {str(mode): len({(r.from_id, r.to_id) for r in edges if r.mode == mode})
                               for mode in sorted({r.mode for r in edges})}}
    path = out / f"missing_routes_{name}.csv"
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=["date", "from_id", "to_id", "graph_path_exists_ignoring_time"])
        writer.writeheader()
        writer.writerows(missing)
    output["missing_pairs_file"] = path.name
    output["note"] = "Graph reachability is an upper bound: ignores departure windows and duration. Missing evidence is not geographic unreachability."
    return output


def search_probes(registry):
    calls = []
    def invoke(name, args, label):
        result = registry.execute(name, args)
        calls.append({"case": label, "tool": name, "arguments": args, "result": result})
        return result
    def search(kind, filters, label, offset=0, limit=2):
        return invoke("search_"+kind, {"filters_json": json.dumps(filters, ensure_ascii=False), "offset": offset, "limit": limit}, label)
    good = {
        "transport": {"direction": "outbound", "service_date": "2026-10-17"},
        "stays": {"city": registry.request.destination_city, "check_in_date": "2026-10-17", "check_out_date": "2026-10-18"},
        "places": {"city": registry.request.destination_city, "category": "museum"},
        "food": {"city": registry.request.destination_city, "reservation_required": False},
        "transfers": {"from_id": "station_nn_01", "to_id": "stay_01", "applicable_date": "2026-10-17"},
    }
    for kind, filters in good.items():
        search(kind, filters, kind+"_valid", limit=20)
        search(kind, filters, kind+"_page_1", limit=1)
        search(kind, filters, kind+"_page_2", offset=1, limit=1)
        search(kind, filters, kind+"_past_end", offset=99999)
        search(kind, {"id": "__missing__"}, kind+"_empty")
        search(kind, {"invented_field": True}, kind+"_unknown_filter")
        search(kind, {"id": ["stay_01"]}, kind+"_wrong_filter_type")
        search(kind, filters, kind+"_negative_offset", offset=-1)
        search(kind, filters, kind+"_oversized_limit", limit=21)
        page = search(kind, filters, kind+"_all_pages_0", limit=20)
        ids = [r["id"] for r in page["items"]]
        for offset in range(20, page["total"], 20):
            ids.extend(r["id"] for r in search(kind, filters, kind+"_all_pages_"+str(offset), offset=offset, limit=20)["items"])
        assert len(ids) == len(set(ids)) == page["total"], (kind, "pagination lost or duplicated records")
    search("transport", {"direction": "return", "service_date": "2026-10-18"}, "return_valid", limit=20)
    search("transport", {"direction": "Москва → Нижний Новгород"}, "wrong_direction_value")
    search("transport", {"service_date": "17.10.2026"}, "wrong_date_format")
    search("stays", {"service_date": "2026-10-17"}, "stay_wrong_date_field")
    search("stays", {"availability_status": "available"}, "availability_only", limit=20)
    search("places", {"category": "local_food"}, "wrong_category_value")
    search("places", {"booking_required": 0}, "bool_compares_equal_to_int", limit=20)
    search("places", {"price": {"amount_kopecks": 30000}}, "partial_nested_price")
    station = next(r["to_station"] for r in registry.rows["transport"] if r["id"] == "train_out_01")
    search("transport", {"direction": "outbound", "service_date": "2026-10-17", "to_station": station}, "outbound_exact_destination", limit=20)
    search("transfers", {"availability_status": "available"}, "documented_but_absent_transfer_availability")
    search("transfers", {"departure_at": "2026-10-17T10:35:00+03:00"}, "unsupported_departure_time_filter")
    search("food", {"meal_types": ["lunch"]}, "list_exact_equality")
    for text in ("{bad", "[]"):
        invoke("search_food", {"filters_json": text, "offset": 0, "limit": 2}, "invalid_filters_json")
    for item_id in ("stay_01", "place_01", "__missing__", "station_nn_01"):
        invoke("get_item", {"id": item_id}, "details_"+item_id)
    invoke("get_item", {"id": "stay_01", "extra": True}, "details_extra_arg")
    invoke("get_reviews", {"id": "stay_01"}, "saved_reviews")
    for a, b in (("station_nn_01", "stay_01"), ("stay_01", "place_01"),
                 ("place_01", "food_01"), ("food_01", "station_nn_01")):
        for day in ("2026-10-17", "2026-10-18"):
            search("transfers", {"from_id": a, "to_id": b, "applicable_date": day}, "pair_"+a+"_"+b+"_"+day, limit=20)
    return calls


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--tests", action="store_true")
    parser.add_argument("--test-log", type=Path, help="Attach an existing isolated offline suite log instead of rerunning it")
    args = parser.parse_args()
    if args.tests and args.test_log:
        parser.error("Choose --tests or --test-log")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    deny_network()
    out = args.output.resolve()
    if not out.is_relative_to(ROOT) or out.exists():
        parser.error("--output must be a NEW directory within the project")
    before = inventory(out)
    out.mkdir(parents=True)
    write(out / "integrity_before.json", before)
    workspace = out / "workspace"
    for name in ("src", "scripts", "tests", "data", "evaluation", "docs", "configs", "prompts"):
        shutil.copytree(ROOT / name, workspace / name, ignore=shutil.ignore_patterns("__pycache__", "audit_stage1.py"))
    for name in ("README.md", "pyproject.toml", "requirements.lock.txt", ".env.example", ".gitignore"):
        shutil.copy2(ROOT / name, workspace / name)
    summary = {"network": "denied via src.offline.deny_network", "llm_calls": 0, "catalogs": {}, "coverage": {}}
    pairs = {}
    for name, data in (("original", workspace / "data"), ("benchmark", workspace / "data/benchmark")):
        catalogs = load_catalogs(data / "snapshot")
        request = load_public_scenario(data / "scenarios/dev/dev_01.json")
        context = load_context(data, catalogs, "benchmark_assumptions" if name == "benchmark" else "strict")
        pairs[name] = (catalogs, request, context)
        summary["catalogs"][name] = catalog_summary(catalogs, request)
        summary["coverage"][name] = coverage(catalogs, request, out, name)
        runtime = Runtime("stage1_"+name, limits=Limits(tools=200, seconds=600, llm_attempts=0))
        registry = ToolRegistry(catalogs, request, runtime, context=context)
        write(out / f"search_calls_{name}.json", search_probes(registry))
        write(out / f"tool_definitions_{name}.json", registry.definitions)
        summary[name+"_tool_counts"] = runtime.summary()
    catalogs, request, context = pairs["original"]
    original_plan = read(workspace / "data/reference_plans/dev_01.json")
    report = validate_trip(catalogs, request, deepcopy(original_plan))
    write(out / "A_original_strict.report.json", report.to_dict())
    summary["A_original_strict"] = summarize(report.to_dict())
    catalogs, request, context = pairs["benchmark"]
    plan = read(workspace / "evaluation/benchmark/reference_plans/dev_01.json")
    summary["canonical_copy_diff"] = {"top_level_changed": [k for k in plan if plan[k] != original_plan.get(k)],
        "events": len(plan["items"]), "event_changes_excluding_notes": [i for i, (a, b) in enumerate(zip(plan["items"], original_plan["items"]))
             if {k:v for k,v in a.items() if k != "notes"} != {k:v for k,v in b.items() if k != "notes"}]}
    summary["transport_tests"] = {}
    for label, direction, alternative in (("A", None, None), ("B", "outbound", "train_out_02"), ("C", "return", "train_return_05")):
        changed = deepcopy(plan)
        changes = []
        if direction:
            item = next(r for r in catalogs["transport"].items if r.id == alternative)
            for event in changed["items"]:
                old = next((r for r in catalogs["transport"].items if r.id == event["reference_id"]), None)
                if event["type"] == "transport" and old and old.direction == direction:
                    assert item.id != old.id, "Replacement must be a different train"
                    assert (item.departure_at, item.arrival_at) != (old.departure_at, old.arrival_at)
                    for key, value in {"reference_id": item.id, "start_at": item.departure_at.isoformat(), "end_at": item.arrival_at.isoformat()}.items():
                        changes.append({"event_id": event["id"], "field": key, "before": event[key], "after": value})
                        event[key] = value
        write(out / "plans" / f"{label}.json", changed)
        report = validate_trip(catalogs, request, changed, context=context).to_dict()
        write(out / f"{label}.report.json", report)
        summary["transport_tests"][label] = {"changes": changes, **summarize(report)}
    strict = validate_trip(catalogs, request, deepcopy(plan)).to_dict()
    write(out / "A_benchmark_strict.report.json", strict)
    summary["A_benchmark_strict"] = summarize(strict)
    # Validate existing alternatives independently; do not call the reference constructor or private profiles.
    alternatives = read(workspace / "evaluation/benchmark/alternatives/dev_01.json")["plans"]
    selected, identities = [], set()
    # Economic, balanced and comfortable witnesses differ in both lodging and dining.
    representatives = []
    for hotel, food in (("stay_04", "food_01"), ("stay_01", "food_02"), ("stay_03", "food_04")):
        representatives.append(next(p for p in alternatives if p["selected_stay"]["reference_id"] == hotel
            and any(e["type"] == "meal" and e["reference_id"] == food for e in p["items"])))
    for candidate in representatives:
        signature = identity(candidate)
        if signature in identities:
            continue
        result = validate_trip(catalogs, request, deepcopy(candidate), context=context).to_dict()
        number = len(selected) + 1
        if result["exit_code"] == 0:
            identities.add(signature)
            write(out / "plans" / f"alternative_{number}.json", candidate)
            write(out / f"alternative_{number}.report.json", result)
            selected.append({"plan_id": candidate["id"], "identity": signature,
                             "total_kopecks": result["cost"]["total_kopecks"], "exit_code": result["exit_code"]})
        if len(selected) == 3:
            break
    summary["distinct_valid_plans"] = selected
    if args.tests:
        with (out / "existing_tests.log").open("w", encoding="utf-8") as log:
            process = subprocess.run([sys.executable, "-B", "scripts/test_offline.py"], cwd=workspace,
                                     stdout=log, stderr=subprocess.STDOUT, encoding="utf-8")
        summary["existing_tests"] = {"exit_code": process.returncode, "log": "existing_tests.log", "isolated_workspace": True}
    elif args.test_log:
        source_log = args.test_log.resolve()
        shutil.copy2(source_log, out / "existing_tests.log")
        content = source_log.read_text(encoding="utf-8")
        assert "Ran 112 tests" in content and "FAILED (failures=1)" in content, "Review a changed suite result before attaching"
        summary["existing_tests"] = {"exit_code": 1, "log": "existing_tests.log", "tests": 112, "failures": 1,
                                     "isolated_workspace": True, "reused_log_from": str(source_log)}
    after = inventory(out)
    write(out / "integrity_after.json", after)
    integrity = {"files_before": len(before), "files_after": len(after),
        "changed": [p for p in before if before[p] != after.get(p)],
        "added_outside_output": sorted(set(after)-set(before)), "unchanged": before == after}
    write(out / "integrity.json", integrity)
    summary["integrity"] = integrity
    write(out / "audit.json", summary)
    print(json.dumps({"output": str(out), "integrity": integrity,
        "transport_tests": {k: {"exit_code": v["exit_code"], "violations": dict(Counter(p["code"] for p in v["violations"])),
                                 "total_kopecks": v["cost"]["total_kopecks"]} for k,v in summary["transport_tests"].items()},
        "distinct_valid_plans": len(selected), "existing_tests": summary.get("existing_tests")}, ensure_ascii=False, indent=2))
    return 0 if integrity["unchanged"] and len(selected) >= 3 else 1


if __name__ == "__main__":
    raise SystemExit(main())
