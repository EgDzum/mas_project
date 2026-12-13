"""Run from the repository root with python -m live."""

import re
import shutil
from argparse import ArgumentParser

from .agent import KINDS, decide, obj, research
from .common import HOME, LimitExceeded, funded, load, save, session, utc
from .draft import documents, extract


def main():
    parser = ArgumentParser()
    parser.add_argument("--task")
    parser.add_argument("--kind", nargs="+", choices=KINDS)
    parser.add_argument("--steps", type=int, choices=range(1, 31), default=14)
    parser.add_argument("--budget-usd", default="0.04")
    parser.add_argument("--allow-api", action="store_true", required=True)
    parser.add_argument("--from-session")

    parser.add_argument("--research-only", action="store_true")

    args = parser.parse_args()
    parent = None
    if args.from_session:
        if not re.fullmatch("[a-f0-9]{16}", args.from_session) or args.kind:
            parser.error("Use a live session ID without --kind")
        parent = HOME / args.from_session
        documents(parent)
        args.task = args.task or load(parent / "manifest.json")["request"]["task"]
    task = args.task or input("Какую поездку спланировать? ").strip()
    if not task:
        parser.error("Empty request")
    args.task = task
    d = session()
    print(d, flush=True)
    manifest = {
        "id": d.name,
        "started": utc(),
        "request": vars(args),
        "status": "incomplete",
    }
    save(d / "manifest.json", manifest)
    for k in KINDS:
        save(d / f"{k}.json", load(parent / f"{k}.json") if parent else [])
    if parent and (parent / "evidence").is_dir():
        shutil.copytree(parent / "evidence", d / "evidence")
    try:
        with funded(d, args.budget_usd) as (llm, rt):
            if not parent:
                kinds = (
                    args.kind
                    or decide(
                        llm,
                        rt,
                        "Select only travel research categories needed by this request. "
                        "For overnight trips include transport, stays, places, foods as applicable.",
                        task,
                        obj(
                            kinds={
                                "type": "array",
                                "items": {"type": "string", "enum": list(KINDS)},
                            }
                        ),
                        "scope",
                    )["kinds"]
                )
                for k in dict.fromkeys(kinds):
                    if k not in KINDS:
                        raise ValueError("Invalid catalog")
                    if rt.counts["llm_attempts"] >= rt.limits.llm_attempts - 3:
                        print("Недостаточно вызовов для сбора", k)
                        continue
                    research(d, llm, rt, k, task, args.steps)
            if not args.research_only:
                print("Извлечено карточек", len(extract(d, llm, rt)))
        manifest["status"] = "finished"
    except LimitExceeded as exc:
        manifest.update(status="limit", reason=str(exc))
        print("Остановлено по лимиту", exc)
    except Exception as exc:  # noqa: BLE001 - keep provider bodies out of the terminal
        manifest.update(status="error", reason=type(exc).__name__)
        print("Остановлено", type(exc).__name__, d)
        return 1
    finally:
        manifest.update(
            finished=utc(),
            captures={k: len(load(d / f"{k}.json")) for k in KINDS},
            drafts=len(list(d.glob("dialog-*.json"))),
        )
        save(d / "manifest.json", manifest)
    return 0 if manifest["status"] == "finished" else 2


if __name__ == "__main__":
    raise SystemExit(main())
