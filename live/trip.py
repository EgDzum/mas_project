"""Run a frozen planner against a private, independently collected catalog."""

import json
import tomllib
from argparse import ArgumentParser

from src.architectures import PLANNERS
from src.architectures.blackboard import Blackboard
from src.architectures.sequential_pool import BranchLimits, Recovery
from src.checks.snapshot_feasibility import PILOT
from src.checks.trip import validate_trip
from src.contracts import jsonable
from src.experiment_contract import PlanningLimits
from src.profiles_v2 import QUESTIONS, AtomicSimulator, PublicProfile, disclose
from src.routing.evidence import RouteEvidence, open_routing
from src.routing.store import RouteStore
from src.schemas import parse_plan, parse_scenario
from src.temporal import ScheduleQuality
from src.tools import ToolRegistry

from .common import HOME, ROOT, funded, load, save, session
from .helsinki import LOCAL, read_dataset

ARCH = (*PLANNERS, "blackboard")


class Dialog(AtomicSimulator):
    def __init__(self, profile, answers):
        self.public = profile
        self.answers = answers
        self.cache = {}

    def ask(self, topic, runtime):
        if topic in self.cache:
            return dict(self.cache[topic], already_answered=True)
        runtime.consume("questions")
        question, key = QUESTIONS[topic]
        if self.answers is None:
            text = input(
                question + " (JSON number/list/boolean or text, Enter to skip) "
            ).strip()
            try:
                value = json.loads(text) if text else None
            except ValueError:
                value = text
        else:
            value = self.answers.get(topic)
        if key in ("breakfast", "free cancellation") and type(value) != bool:
            value = None
        try:
            self.public = disclose(self.public, topic, value)
        except (ValueError, TypeError):
            print(
                "Не удалось интерпретировать ответ. Оставляю предпочтение неизвестным."
            )
            value = None
        self.cache[topic] = {
            "topic": topic,
            "question": question,
            "answer": value,
            "status": "answered" if value is not None else "unknown",
        }
        return self.cache[topic]


def setup(d, job, arch, rt, request, sim):
    from .boarding import install_scheduler

    install_scheduler()
    ds = read_dataset(d)
    cfg = tomllib.loads(
        (ROOT / f"configs/helsinki.openrouter-{arch}-flash.toml").read_text()
    )
    rt.implementation_version = cfg["implementation_version"]
    rt.intent_submission = arch != "workflow"
    rt.reservation_policy = "full_wire_v1"
    rt.schedule_quality = ScheduleQuality(**cfg["schedule_quality"])
    rt.branch_limits = (BranchLimits if arch == "workflow" else PlanningLimits)(
        **cfg["branching"]
    )
    if arch == "workflow":
        rt.recovery = Recovery(**cfg["recovery"])
    routing, ev = open_routing(ds, LOCAL / "manifest.json", job / "routes.sqlite")
    return ToolRegistry(
        ds.catalogs,
        request,
        rt,
        sim,
        routing=routing,
        route_evidence=ev,
        alternative_limit=5,
        snapshot_policy=PILOT,
        workflow_contract=cfg["workflow_contract"],
    )


def replay(job):
    meta = load(job / "live.json")
    ds = read_dataset(HOME / meta["dataset"])
    if ds.manifest != meta["manifest"]:
        raise ValueError("Dataset changed")
    request = parse_scenario(meta["request"])
    ev = RouteEvidence(
        RouteStore(job / "routes.sqlite", read_only=True),
        ds.locations,
        ds.manifest,
        ds.fares,
    )
    submission = load(job / "submission.json")
    results = []
    for raw in submission["plans"]:
        plan = parse_plan(raw)
        strict = validate_trip(ds.catalogs, request, plan, route_evidence=ev).to_dict()
        routes = [
            jsonable(ev.resolve(e.reference_id))
            for e in plan.items
            if e.type == "transfer"
        ]
        results.append({"strict": strict, "routes": routes})
    return results


def replan(previous, change):
    old = load(previous / "live.json")
    request = old["request"].copy()
    oldplans = load(previous / "submission.json")["plans"]
    if not oldplans or not change.strip():
        raise ValueError("Missing previous plan or feedback")
    previous_stops = [
        (e["reference_id"], e["start_at"][11:16])
        for e in oldplans[0]["items"]
        if e["type"] != "transfer"
    ]
    request["notes"] = (
        request.get("notes") or ""
    ) + f" Previous itinerary: {previous_stops}. User feedback: {change}"
    return request


def run(d, arch, request, answers, share, previous=None):
    job = session()
    print(job, arch, flush=True)
    save(
        job / "live.json",
        {
            "dataset": d.name,
            "manifest": read_dataset(d).manifest,
            "request": request,
            "architecture": arch,
            "previous": previous,
        },
    )
    sim = Dialog(PublicProfile(), answers)
    pilot = read_dataset(d).manifest["pilot"]
    for field, name in [
        ("origin_city", "origin"),
        ("destination_city", "destination"),
        ("start_date", "departure_date"),
        ("end_date", "return_date"),
        ("adults", "adults"),
        ("timezone", "timezone"),
        ("currency", "currency"),
    ]:
        if request[field] != pilot[name]:
            raise ValueError(f"{field} changed, refresh live offers first")
    if any(v["status"] != "matched" for v in load(d / "locate.json")):
        raise ValueError("Not all points located")
    if previous:
        for topic, record in load(HOME / previous / "answers.json").items():
            sim.public = disclose(sim.public, topic, record["answer"])
            sim.cache[topic] = record
    from .report import check_inputs

    check_inputs(d)
    with funded(job, share, planning=True) as (client, rt):
        registry = setup(d, job, arch, rt, parse_scenario(request), sim)
        result = (
            Blackboard(client, registry).run()
            if arch == "blackboard"
            else PLANNERS[arch]().run(client, registry)
        )
        save(job / "submission.json", jsonable(result))
        save(job / "answers.json", sim.cache)
        print(result["status"], len(result["plans"]), str(result["explanation"])[:125])
    checks = replay(job)
    save(job / "checks.json", checks)
    for check in checks:
        strict = check["strict"]
        print(
            strict["exit_code"],
            [v["code"] for v in strict["violations"]],
            (strict.get("cost") or {}).get("estimate_minor"),
        )
    return job


def main():
    parser = ArgumentParser()
    parser.add_argument("dataset")
    parser.add_argument("--chat", action="store_true")
    parser.add_argument("--arch", choices=ARCH, default="blackboard")
    parser.add_argument("--request")
    parser.add_argument("--previous")
    parser.add_argument("--change")
    parser.add_argument("--answers")
    parser.add_argument("--budget-usd", default=".025")
    parser.add_argument("--allow-api", action="store_true", required=True)
    args = parser.parse_args()
    import re
    from pathlib import Path

    if not all(
        re.fullmatch("[a-f0-9]{16}", s)
        for s in (args.dataset, args.previous or args.dataset)
    ):
        parser.error("Expected live session id")
    if args.previous:
        parent = HOME / args.previous
        if load(parent / "live.json")["dataset"] != args.dataset:
            parser.error("Use the same session")
        request = replan(parent, args.change or input("Что изменить? "))
    elif args.request:
        request = load(Path(args.request))
    else:
        parser.error("--request or --previous required")
    previous = args.previous
    while True:
        job = run(
            HOME / args.dataset,
            args.arch,
            request,
            load(Path(args.answers)) if args.answers else None,
            args.budget_usd,
            previous,
        )
        from .report import display

        display(job)
        if not args.chat or not load(job / "submission.json")["plans"]:
            break
        change = input(
            "Что изменить? Enter завершает диалог. Новая версия расходует бюджет > "
        ).strip()
        if not change:
            break
        previous = job.name
        request = replan(job, change)


if __name__ == "__main__":
    main()
