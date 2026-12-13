"""Soft discovery targets. Only normalized offers count."""

from concurrent.futures import ThreadPoolExecutor
from datetime import date
from .common import save, session
from .agent import KINDS
from .offers import KINDS as groups
from .scan import scan



def targets(request):
    days = (
        date.fromisoformat(request["end_date"])
        - date.fromisoformat(request["start_date"])
    ).days + 1
    return dict(
        outbound=3,
        **{"return": 3},
        stays=days + 2 if days > 1 else 0,
        places=4 * days,
        food=4 * days,
    )


def counts(state):
    items = state["catalogs"]
    result = {}
    for direction in ("outbound", "return"):
        result[direction] = len(
            {
                (i["mode"], i["departure_at"], i["arrival_at"])
                for i in items["transport"]["items"]
                if i["direction"] == direction
            }
        )
    for k in ("stays", "places", "food"):
        result[k] = len(
            {
                (
                    " ".join(i["name"].casefold().split()),
                    (i.get("address") or "").casefold(),
                )
                for i in items[k]["items"]
            }
        )
    return result


def gather(job, state, request, llm, rt, steps):
    from .loop import finish_capture, refresh

    goal = targets(request)
    pilot = state["manifest"]["pilot"]
    prefs = (
        str(request.get("preferences", {}))[:400]
        + " "
        + str(request.get("notes") or "")[:350]
    )
    tasks = dict(
        stays="Different hotels with room capacity, address and check-in/out hours.",
        places="Different attractions covering requested interests, address and weekly hours.",
        food="Different local restaurants for breakfast, lunch and dinner near sights, address, hours and menus.",
    )
    seen = {k: set() for k in tasks}
    history = []

    def report():
        save(
            job / "coverage.json",
            dict(targets=goal, actual=counts(state), waves=history),
        )

    def capture(k):
        d = session()
        for key in KINDS:
            save(d / (key + ".json"), [])
        rows = state["catalogs"][k]["items"]
        avoid = [i["name"] for i in rows]
        focus = [
            "central options",
            "different districts",
            "independent local venues",
            "near transit",
            "less crowded alternatives",
            "weekend options",
        ][wave % 6]
        task = f"Find {k} for {pilot['destination']} {pilot['departure_date']} to {pilot['return_date']}. {tasks[k]} Focus on {focus}. Preferences {prefs}. Exclude {avoid}. Public facts only, no booking or inventory searches."
        need = dict(kind=k, actor="bootstrap", reason="no_match", need=task)
        save(d / "request.json", need)
        save(d / "queries.json", sorted(seen[k]))
        scan(d, llm, rt, groups[k], task, steps)
        return d, need

    report()

    def room():
        return (
            rt.counts["cost_usd"] + 0.026 <= rt.limits.cost_usd
            and rt.counts["tools"] + 6 < rt.limits.tools
            and rt.counts["llm_attempts"] + 6 < rt.limits.llm_attempts
        )

    stalled = False
    with ThreadPoolExecutor(max_workers=3) as pool:
        for wave in range(max(goal.values()) + 1):
            if not room():
                break
            before = counts(state)
            # One bounded transport search when schedules alone lack choices.
            if wave == 0 and any(before[k] < 3 for k in ("outbound", "return")):
                missing = [k for k in ("outbound", "return") if before[k] < 3]
                need = dict(
                    kind="transport",
                    reason="no_match",
                    actor="bootstrap",
                    need=f"Additional distinct dated services for {missing}, different times. {prefs}",
                )
                state, update = refresh(job, state, need, llm, rt, steps)
                save(job / "initial-transport.json", update)
                report()
            kinds = [k for k in tasks if before[k] < goal[k]]
            if not kinds or not room():
                break
            futures = {k: pool.submit(capture, k) for k in kinds}
            # Publication is sequential and deterministic. No lost catalog revisions.
            from concurrent.futures import wait

            wait(futures.values())
            for k, future in futures.items():
                try:
                    d, need = future.result()
                except (TimeoutError, OSError, ValueError) as exc:
                    history.append(dict(kind=k, error=type(exc).__name__))
                    continue
                from .common import load

                seen[k].update(
                    a["value"]
                    for a in load(d / (groups[k] + "-actions.json"))
                    if a["action"] == "search"
                )
                state, update = finish_capture(job, state, need, d, llm, rt)
                history.append(update)
                save(job / ("initial-" + k + ".json"), update)
                report()
            report()
            if before == counts(state) and stalled:
                break
            stalled = before == counts(state)
    return state


def complete_catalog(job, state, request, llm, rt):
    """Same missing-category policy in interactive and batch sessions."""
    from .common import LimitExceeded, save
    from .revisions import read
    actual = counts(state)
    if any(actual[k] < goal for k, goal in targets(request).items()):
        try:
            with rt.research():
                gather(job, state, request, llm, rt, 16)
        except LimitExceeded as exc:
            save(job/"stop.json",str(exc))
    return read(job)
