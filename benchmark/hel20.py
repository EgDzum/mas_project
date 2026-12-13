"""HEL20. Default action is offline. No API client is created during rehearsal."""
import argparse
from concurrent.futures import ProcessPoolExecutor
import csv
import json
from decimal import Decimal
from hashlib import sha256
from pathlib import Path
import random
from statistics import mean
import sys
from uuid import uuid4

from src.contracts import digest, read_json, write_json
from src.experiment_contract import HEL20, hel20_config, settings
from src.experiments import ROOT, load_config, version_hash
from src.helsinki_runs import load_pilot_case, persist_helsinki_run, replay_helsinki_run
from src.profiles_v2 import parse_private
from src.runtime import LimitExceeded

ARCH = ("workflow", "single_agent", "mas", "blackboard")
CASES = tuple(f"hel_test_{i:02}" for i in range(1, 21))
FREEZE = read_json(ROOT/"docs/benchmark_architectures_freeze.json")
CODE = "32f7b6b81fa4545dd91b25a76915be41196ec2c7ea18ba37b5bfaec761b1e7a3"
SHARE = Decimal("0.05")
TOTAL = SHARE * 80
LIVE = ROOT/"runs/hel20/final-v1"


def jobs():
    # 5 repeats of a cyclic Latin square over randomised scenario blocks.
    ids = list(CASES)
    random.Random(20261219).shuffle(ids)
    return [(sid, ARCH[(j+i) % 4]) for i, sid in enumerate(ids) for j in range(4)]


def base(arch):
    entry = FREEZE["configs"][arch]
    path = ROOT/entry["file"]
    if sha256(path.read_bytes()).hexdigest() != entry["sha256"]:
        raise ValueError(f"Frozen file changed: {path}")
    return load_config(path)


def inputs(sid, arch):
    cfg = hel20_config(base(arch), sid)
    settings(cfg, arch)
    profile = parse_private(read_json(ROOT/"evaluation/benchmark/hel20.json")[sid])
    return cfg, profile


def protocol():
    if version_hash() != CODE:
        raise ValueError("Frozen experiment code differs. Check checkout and line endings.")
    public = read_json(ROOT/"data/benchmark/hel20.json")
    private = read_json(ROOT/"evaluation/benchmark/hel20.json")
    pins = read_json(ROOT/"data/benchmark/hel20_pins.json")
    if set(public) != set(CASES) or set(private) != set(CASES):
        raise ValueError("HEL20 membership changed")
    for arch in ARCH:
        cfg, _ = inputs(CASES[0], arch)
        if cfg["limits"] != FREEZE["limits"] or cfg["llm"]["generation"] != {"reasoning":{"enabled":False}}:
            raise ValueError("Different generation or caps")
    for sid in CASES:
        cfg, p = inputs(sid, ARCH[0])
        ds, req = load_pilot_case(cfg, sid)
        p.public.check(req)
        p.target.check(req)
        if pins[sid] != [digest(req), digest(p)]:
            raise ValueError(f"Unregistered request/profile: {sid}")
    if (digest(ds.catalogs) != FREEZE["snapshot_hash"] or digest(ds.manifest) != FREEZE["snapshot_manifest_hash"]
            or ds.manifest["routing"] != FREEZE["graph"] or
            digest(read_json(ROOT/cfg["routing_access"])) != "8909faa08e5098af2484c56323b92258ae4c060623a4b34e44bfdb93d321af0c"):
        raise ValueError("Frozen data changed")
    return dict(split=HEL20, code=CODE, freeze=FREEZE, pins=pins, jobs=[list(x) for x in jobs()],
                runner=digest(Path(__file__).read_text(encoding="utf8")),
                share_usd=str(SHARE), cap_usd=str(TOTAL))


def preflight(require_key=False):
    # Only the existing interface controls run on development inputs, never a generation.
    sys.path.insert(0, str(ROOT/"scripts"))
    import run_openrouter_helsinki as control
    checks = {}
    for arch in ARCH:
        cfg = base(arch)
        _, req, _, ready = control.preflight(cfg)
        ready["probe"] = control._reuse_probes(cfg, req, ready, "flash-probe-2f4be237b12c")
        if not ready["sdk_installed"] or (require_key and not ready["key_present"]):
            raise ValueError("SDK or key missing")
        checks[arch] = ready
    return checks


class OfflineBoundary:
    mode = "test"
    batch_share = float(SHARE)
    reached = False

    def generate(self, *args, **kwargs):
        self.reached = True
        raise LimitExceeded("offline_boundary")


def inspect(root, sid, arch, paid):
    cfg, profile = inputs(sid, arch)
    target = root/f"{sid}-{arch}"/"full"
    manifest = read_json(target/"manifest.json")
    expected = dict(scenario_id=sid, architecture=arch, run_id=target.parent.name,
                    mode="real" if paid else "test", experiment_contract=HEL20, code_hash=CODE,
                    batch_share_usd=float(SHARE), scoring_version=FREEZE["scoring_version"],
                    quality_version=FREEZE["quality_version"], pareto_version=FREEZE["pareto_version"])
    if any(manifest.get(k) != v for k,v in expected.items()):
        raise ValueError(f"Unexpected receipt: {target}")
    ev = replay_helsinki_run(target, cfg, profile)
    if ev != read_json(target/"evaluation.json"):
        raise ValueError(f"Independent replay differs: {target}")
    resources = ev["resources"]
    if paid and (not resources["usage_complete"] or not resources["token_usage_complete"]
                 or resources["cost_usd"] is None or Decimal(str(resources["cost_usd"])) > SHARE):
        raise ValueError(f"Incomplete or excessive usage: {target}")
    return ev


def run_job(root, sid, arch, paid):
    cfg, profile = inputs(sid, arch)
    job = root/f"{sid}-{arch}"
    job.mkdir(exist_ok=False)  # Durable reservation before even constructing a real client.
    if paid:
        from src.llm import OpenAIClient
        client = OpenAIClient(cfg["llm"], allow_api=True)
        client.batch_share = float(SHARE)
    else:
        client = OfflineBoundary()
    persist_helsinki_run(job/"full", cfg, arch, sid, client, profile,
                         pricing=read_json(ROOT/cfg["pricing"]), run_id=job.name)
    if not paid and not client.reached:
        raise RuntimeError(f"No planner activation: {job}")
    ev = inspect(root, sid, arch, paid)
    return job.name, ev["status"], ev["resources"]["cost_usd"]


def collect(root, paid):
    rows = []
    for sid, arch in jobs():
        ev = inspect(root, sid, arch, paid)
        stats = {k:v for k,v in ev["resources"].items() if not isinstance(v, (list, dict))}
        rows.append(dict(scenario=sid, architecture=arch, mode=ev["mode"], status=ev["status"],
                         clarifications=json.dumps(read_json(root/f"{sid}-{arch}"/"full/candidates.json")["revealed"]),
                         **ev["process"], **ev["metrics"], **stats))
    if not paid:
        write_json(root/"summary.json", dict(is_benchmark=False, jobs=len(rows), replayed=len(rows),
                                              stop="offline_boundary", total_usd=0))
        return len(rows)
    summary = {}
    for arch in ARCH:
        group = [r for r in rows if r["architecture"] == arch]
        hits = sum(r["SnapshotSuccess@10"] for r in group)
        aggregate = {}
        for k in ("SnapshotFeasible@10","SnapshotSuccess@1","SnapshotSuccess@5",
                  "SnapshotUtility@10","SnapshotQuality@10","SnapshotDiversity@10",
                  "SnapshotDistinct@10","questions","input_tokens","output_tokens",
                  "llm_attempts","tool_attempts","valhalla_http_attempts","seconds"):
            xs = [r[k] for r in group if r.get(k) is not None]
            aggregate[k] = dict(n=len(xs), mean=mean(xs) if xs else None)
        summary[arch] = dict(successes=hits, n=len(group), rate=hits/20, target=hits>=16,
                             cost_usd=sum(r["cost_usd"] for r in group), secondary=aggregate)
    with (root/"paired.csv").open("w", newline="", encoding="utf-8-sig") as f:
        writer = csv.DictWriter(f, fieldnames=sorted(set().union(*(r.keys() for r in rows))))
        writer.writeheader()
        writer.writerows(rows)
    write_json(root/"summary.json", dict(is_benchmark=paid, architectures=summary,
               total_usd=sum(r["cost_usd"] for r in rows)))
    return len(rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("action", choices=["plan","rehearse","preflight","run","collect"], nargs="?", default="plan")
    parser.add_argument("--workers", type=int, choices=(4,8), default=4)
    parser.add_argument("--allow-api", action="store_true")
    parser.add_argument("--budget-usd", type=Decimal)
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    protocol_data = protocol()
    if protocol_data != read_json(ROOT/"data/benchmark/hel20_protocol.json"):
        raise ValueError("Different pre-registered HEL20 protocol")
    paid = args.action == "run"
    if paid and (not args.allow_api or args.budget_usd != TOTAL):
        parser.error("Real runs require --allow-api --budget-usd 4.00")
    if not paid and (args.allow_api or args.budget_usd is not None or args.resume):
        parser.error("Payment and resume flags are only valid for run")
    print(f"HEL20 | 20 x 4 | {args.workers} processes | token ceiling USD 2.24 | reserved USD {TOTAL}", flush=True)
    if args.action == "plan":
        return
    if args.action == "preflight":
        checks = preflight()
        print("No generation, controls passed:", list(checks), "key_present:", checks[ARCH[0]]["key_present"])
        return
    if args.action == "collect":
        if read_json(LIVE/"protocol.json") != protocol_data:
            raise ValueError("Different protocol")
        print(collect(LIVE, True), "replayed")
        return
    root = LIVE if paid else LIVE.parent/("offline-"+uuid4().hex)
    print(root, flush=True)
    ready = preflight(require_key=True) if paid else {}
    if args.resume:
        if (read_json(root/"protocol.json") != protocol_data or
                read_json(root/"workers.json") != args.workers):
            raise ValueError("Cannot mix protocol versions or parallelism")
    else:
        root.mkdir(parents=True, exist_ok=False)
        write_json(root/"protocol.json", protocol_data)
        write_json(root/"workers.json", args.workers)
    write_json(root/("preflight-"+uuid4().hex+".json"), ready)
    pending = []
    for sid, arch in jobs():
        if (root/f"{sid}-{arch}").exists():
            inspect(root, sid, arch, paid)  # Never repay or skip a damaged/partial run.
        else:
            pending.append((sid, arch))
    with ProcessPoolExecutor(max_workers=args.workers) as executor:
        for i in range(0,len(pending),args.workers):
            batch = [executor.submit(run_job, root, s, a, paid) for s,a in pending[i:i+args.workers]]
            for f in batch:
                print(*f.result(), flush=True)
    print(collect(root, paid), "replayed", "REAL" if paid else "OFFLINE ONLY")


if __name__ == "__main__":
    main()
