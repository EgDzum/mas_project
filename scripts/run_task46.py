"""Balanced DeepSeek batches. Default mode is entirely offline."""
import argparse
from concurrent.futures import ProcessPoolExecutor, as_completed
from decimal import Decimal
import json

from _bootstrap import ROOT
import run_openrouter_helsinki as runner
from src.experiment_contract import low_profile

LABELS = ("single-v4", "pool-v2", "mas-v2", "blackboard-v1")
FLASH_PROBE = "flash-probe-2f4be237b12c"


def config(label):
    if label.endswith("-flash"):
        cfg = runner.load_config(ROOT/f"configs/helsinki.openrouter-{label}.toml")
    else:
        cfg = low_profile(runner.load_config(ROOT/f"configs/helsinki.openrouter-{label}-dsv4-40k.toml"))
    runner.check_profile(cfg)
    return cfg


def jobs(first, count, budget, flash=False):
    if flash:
        if not 1 <= first <= 99 or count != 4 or budget != Decimal("0.20"):
            raise ValueError("Flash comparison requires four runs with $0.05 each")
        for arch in ("workflow", "single_agent", "mas", "blackboard"):
            label = arch + "-flash"
            cfg = config(label)
            run = f"helsinki_smoke_01-flash-{arch}-{first:02}"
            runner._apply_cost_cap(cfg, run, FLASH_PROBE, .05)
            if (ROOT/cfg["runs_dir"]/run).exists():
                raise FileExistsError(run)
            yield label, run, .05
        return
    if count not in (4, 8) or not 1 <= first <= 100-count//4:
        raise ValueError("Expected 4 or 8 runs and fresh repetition numbers 01..99")
    if not budget.is_finite() or not 0 < budget <= Decimal("1.20")*count:
        raise ValueError("Explicit positive batch cap required, at most $1.20 per run")
    share = (budget * 1000000 // count) / 1000000
    if share < Decimal("0.001"):
        raise ValueError("Insufficient allocation")
    for label in LABELS:
        cfg = config(label)
        for i in range(first, first+count//4):
            run = f"helsinki_smoke_01-dsv4-low-{cfg['architecture']}-{i:02}"
            runner._apply_cost_cap(cfg, run, runner.PROBE_LOW, 1.20)
            if (ROOT/cfg["runs_dir"]/run).exists():
                raise FileExistsError(run)
            yield label, run, float(share)


def execute(job):
    label, run, share = job
    cfg = config(label)
    flash = cfg["llm"]["model"] == runner.FLASH
    result = runner.authorized_run(cfg, *runner.preflight(cfg), run_id=run,
        reuse_probes_from=FLASH_PROBE if flash else runner.PROBE_LOW,
        cost_usd=share if flash else 1.20, batch_share=share)
    resources = result["resources"]
    return dict(run=run, status=result["status"], plans=len(result["snapshot_plans"]),
                seconds=resources["seconds"], usd=resources["cost_usd"] if resources["usage_complete"] else None)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--allow-api", action="store_true")
    parser.add_argument("--flash", action="store_true")
    parser.add_argument("--probes-only", action="store_true")
    parser.add_argument("--runs", type=int, choices=(4, 8), default=4)
    parser.add_argument("--first", type=int, default=None)
    parser.add_argument("--budget", type=Decimal)
    args = parser.parse_args()
    if args.probes_only:
        if args.flash:
            parser.error("Flash uses existing probes only")
        cfg = config("single-v4")
        if args.allow_api:
            print(runner.probes_only(cfg, *runner.preflight(cfg)))
        else:
            print(runner.PROBE_LOW, cfg["probe_limits"])
        return 0
    if args.budget is None:
        parser.error("--budget is the cap for the entire batch in USD")
    batch = list(jobs(args.first if args.first is not None else (9 if args.flash else 1), args.runs, args.budget, args.flash))
    print(json.dumps(batch), flush=True)
    if not args.allow_api:
        return 0
    # Reserve every slot before launch. Never redistribute unconfirmed spend.
    root = ROOT/config(batch[0][0])["runs_dir"]/("batch-"+batch[0][1])
    root.mkdir(parents=True, exist_ok=False)
    runner.write_json(root/"allocation.json", dict(cap=str(args.budget), jobs=batch))
    rows = []
    with ProcessPoolExecutor(max_workers=args.runs) as pool:
        futures = {pool.submit(execute, job): job for job in batch}
        for future in as_completed(futures):
            _, run, share = futures[future]
            try:
                row = future.result()
            except Exception as exc:
                row = dict(run=run, status="failed", error=type(exc).__name__, usd=None)
            row["reserved_usd"] = share
            rows.append(row)
            runner.write_json(root/(run+".json"), row)
            print(json.dumps(row), flush=True)
    total = sum(Decimal(str(r["usd"] if r["usd"] is not None else r["reserved_usd"])) for r in rows)
    print("Accounted USD (unknowns at full allocation)", total)
    return int(any(r["usd"] is None or r["status"] == "error" for r in rows))


if __name__ == "__main__":
    raise SystemExit(main())
