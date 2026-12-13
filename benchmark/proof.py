"""Hand-authored feasibility certificates. Never imported by the batch runner."""
from datetime import datetime
import gzip
import json
from pathlib import Path
from uuid import uuid4

from src.architectures.decisions import StayDecision, TransportDecision
from src.contracts import jsonable, read_json
from src.evaluator_v2 import EvaluatorV2
from src.experiments import ROOT, load_config
from src.helsinki_runs import load_pilot_case
from src.profiles_v2 import parse_private
from src.routing.evidence import RouteEvidence, open_routing
from src.routing.locations import LocationCatalog
from src.routing.store import RouteStore, _decode
from src.runtime import Runtime, Limits
from src.temporal import PlanningIntent, Stop, ScheduleQuality, TemporalScheduler
from src.tools import ToolRegistry

# Out, return, room, Saturday visits, lunch, dinner, Sunday visits, lunch.
TRIPS = [
    (13,78,56,[(1,90)],3,4,[(5,85)],2),
    (97,120,55,[(3,85)],11,4,[(2,85)],12),
    (97,119,133,[(6,85)],3,21,[(9,80)],5),
    (14,78,3,[(16,45),(32,35)],3,4,[(21,100)],3),
    (13,75,56,[(14,85)],3,4,[(17,60)],4),
    (9,80,55,[(10,95),(26,60)],3,12,[(30,90),(14,65)],4),
    (97,120,56,[(13,85)],9,21,[(30,100)],8),
    (14,78,55,[(32,60)],28,4,[(28,90)],18),
    (97,119,133,[(33,105)],20,21,[(16,85)],20),
    (13,76,55,[(19,110)],12,4,[(14,95)],11),
    (9,75,56,[(9,70)],4,12,[(6,80)],3),
    (97,120,56,[(3,80),(4,70)],3,4,[(2,95),(27,50)],2),
    (13,78,55,[(8,95)],27,4,[(7,85)],3),
    (97,120,56,[(17,55),(27,40)],8,4,[(29,85)],9),
    (9,80,44,[(11,85),(22,70)],14,12,[(5,80),(19,75)],14),
    (13,75,55,[(14,70)],3,4,[(1,90)],3),
    (97,120,55,[(22,100)],14,4,[(7,95)],9),
    (13,78,56,[(10,110)],3,4,[(29,90)],5),
    (9,80,55,[(1,90),(2,75)],12,4,[(3,80),(4,75)],11),
    (97,119,55,[(24,55)],3,4,[(14,75)],3),
]
FILE = ROOT / 'evaluation/benchmark/hel20_proof.json.gz'


def intent(row, request, city):
    out, back, stay, sat, l1, dinner, sun, l2 = row
    stops = []
    def add(kind, minutes, n=None, meal=None, clock=None):
        ref = None if not n else f"hel_{'place' if kind == 'visit' else 'food'}_{n:03}"
        stamp = datetime.fromisoformat(f"{day}T{clock}+02:00") if clock else None
        stops.append(Stop(f"s{len(stops)}", kind, day, minutes, "walk" if kind in ("rest","check_out") else city, ref, meal, earliest=stamp))

    day = request.start_date
    add("visit", *reversed(sat[0]))
    add("meal", 45, l1, "lunch", "12:00")
    for v in sat[1:]:
        add("visit", *reversed(v))
    add("check_in", 15)
    add("meal", 50, dinner, "dinner", "17:15")
    add("rest", 480)
    day = request.end_date
    add("check_out", 15)
    add("visit", *reversed(sun[0]))
    add("meal", 45, l2, "lunch", "12:00")
    for v in sun[1:]:
        add("visit", *reversed(v))
    return PlanningIntent(TransportDecision(f"hel_transport_{out:03}", f"hel_transport_{back:03}"),
                          StayDecision(f"hel_stay_{stay:03}", 1), tuple(stops), city)


def verify(build=False):
    cfg = load_config(ROOT / "configs/helsinki.openrouter-workflow-flash.toml")
    cfg["cases"] = "data/benchmark/hel20.json"
    private = read_json(ROOT / "evaluation/benchmark/hel20.json")
    policy = cfg["snapshot_feasibility_policy"]
    ds, _ = load_pilot_case(cfg, "hel_test_01")
    plans, routes, results = {}, {}, {}
    access = ROOT / cfg["routing_access"]
    path = ROOT/'runs'/f'proof-{uuid4().hex}.sqlite'
    try:
        if build:
            routing, evidence = open_routing(ds, ROOT/cfg["graph_manifest"], path, access_path=access)
        else:
            plans, routes = json.loads(gzip.decompress(FILE.read_bytes()))
            store = RouteStore(path)
            for record in routes.values():
                store.save(_decode(json.dumps(record)))
            evidence = RouteEvidence(store, ds.locations.with_additional(LocationCatalog.load(access)),
                                     ds.manifest, ds.fares)
        for i, trip in enumerate(TRIPS, 1):
            key = f"hel_test_{i:02}"
            _, request = load_pilot_case(cfg, key)
            profile = parse_private(private[key])
            if build:
                rt = Runtime(key, limits=Limits(**cfg["limits"]))
                reg = ToolRegistry(dict(ds.catalogs), request, rt, routing=routing,
                                   route_evidence=evidence, snapshot_policy=policy)
                scheduler = TemporalScheduler(reg, quality=ScheduleQuality(**cfg["schedule_quality"]))
                state = scheduler.schedule(intent(trip, request, "public_transport" if i in (7,13,16)
                                                  else "walk"), complete=True)
                if not state.candidate:
                    print(key, str(state.diagnostic)[:350], flush=True)
                    continue
                plans[key] = state.candidate.payload
                for item in plans[key]["items"]:
                    if item["type"] == "transfer":
                        ref = item["reference_id"]
                        routes[ref] = jsonable(evidence.resolve(ref))
            ev = EvaluatorV2(ds.catalogs, request, evidence, policy=policy)
            report = ev.evaluate([plans[key]], profile)
            row = report["rows"][0]
            m = report["metrics"]
            if not m["SnapshotSuccess@10"]:
                print(key, str(row.get("snapshot_utility",row.get("snapshot_check")))[:480])
                continue
            results[key] = (row["cost"]/100, round(row["walking"],1), m["SnapshotUtility@10"],
                            row["strict"], len(row["facts"]["legs"]))
            print(key, results[key], flush=True)
        if len(results) != 20 or len(plans) != 20:
            raise ValueError("Incomplete witness set")
        if build:
            FILE.write_bytes(gzip.compress(json.dumps([plans, routes], sort_keys=True).encode(), mtime=0))
        return results
    finally:
        path.unlink(missing_ok=True)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser()
    parser.add_argument("--rebuild-local", action="store_true")
    verify(parser.parse_args().rebuild_local)
