"""Continue an interrupted conditional session from saved provider citations, never model prose."""

import json, re
from .common import load, save, session
from .agent import KINDS, record
from .browser import snapshot, public_url, clean
from .draft import documents
from .offers import KINDS as groups
from .revisions import read, directory, commit, promote
from .core.contracts import digest


def collect(parent):
    kind = None
    seen = set()
    for line in (parent / "events.jsonl").read_text("utf8").splitlines():
        e = json.loads(line)
        if e["actor"] == "research" and e["kind"] == "llm_request":
            context = json.loads(e["input"][1]["content"])
            m = re.match(
                r"Find (food|places|stays) for ", context.get("requirements", "")
            )
            kind = m[1] if m else None
        if (
            not kind
            or e["actor"] != "discovery"
            or e["kind"] != "llm_response"
            or e["finish_reason"] != "stop"
        ):
            continue
        msg = e["raw"]["choices"][0]["message"]
        for ann in msg.get("annotations") or []:
            c = ann.get("url_citation", {})
            try:
                url = public_url(c.get("url", ""))
            except ValueError:
                continue
            if not c.get("content") or (kind, url) in seen:
                continue
            seen.add((kind, url))
            yield kind, indexed_page(c, url, e["at"], parent.name, e["seq"])


def indexed_page(c, url, at, run, seq):
    lines = [clean(c.get("title", ""))]
    for s in c["content"].splitlines():
        s = clean(re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", s)).strip(" \t*#|+")
        if s and not re.search(r"https?://", s):
            lines.append(s[:550])
    return dict(
        url=url,
        checked_at=at,
        lines=lines,
        error="",
        blocked=False,
        channel="indexed_excerpt_not_live_inventory",
        run=run,
        seq=seq,
        citation_hash=digest(c),
    )


def archive(parent):
    folders = {}
    for kind, page in collect(parent):
        if kind not in folders:
            d = session()
            folders[kind] = d
            for key in KINDS:
                save(d / (key + ".json"), [])
        d = folders[kind]
        proof = snapshot(d, page)
        k = groups[kind]
        file = d / (k + ".json")
        rows = load(file)
        for start in range(1, len(page["lines"]) + 1, 16):
            rows.append(
                record(
                    d,
                    k,
                    page,
                    proof,
                    list(range(start, min(start + 16, len(page["lines"]) + 1))),
                    "Indexed public excerpt. Age unknown. Never infer availability.",
                )
            )
        save(file, rows)
    return folders


def hotel_rows(docs):
    # Standard structured room cards. Do not mix different properties or room types.
    from datetime import datetime

    def clock(m):
        t = m[1].lower().replace("noon", "12:00 pm")
        return datetime.strptime(t, "%I:%M %p" if ":" in t else "%I %p").strftime(
            "%H:%M"
        )

    for n, doc in enumerate(docs):
        lines = list(doc["lines"].values())
        text = "\n".join(lines)
        arrival = re.search(
            r"check-in (?:start time|time starts at):? (\d{1,2}(?::\d\d)? [ap]m)",
            text,
            re.I,
        )
        leave = re.search(
            r"check-out time is (noon|\d{1,2}(?::\d\d)? [ap]m)", text, re.I
        )
        name = next(
            (
                x
                for x in lines[1:]
                if len(x) > 4 and lines[0].casefold().startswith(x.casefold() + ",")
            ),
            None,
        )
        address = next(
            (
                x.split(",")[0]
                for x in lines
                if re.match(r"^\d+ [^,]+, .+,\s*\d{4,6}$", x)
            ),
            None,
        )
        if not (arrival and leave and name and address):
            continue
        for i, s in enumerate(lines):
            if not re.fullmatch(r"[\w -]{1,60}(?:double|twin) room", s, re.I):
                continue
            capacity = next(
                (
                    m[1]
                    for v in lines[i + 1 : i + 9]
                    if (m := re.fullmatch(r"Sleeps ([1-9])", v, re.I))
                ),
                None,
            )
            if not capacity:
                continue
            yield dict(
                document=n,
                name=name,
                address=address,
                price="",
                price_quote="",
                room_type=s,
                capacity=capacity,
                check_in_from=clock(arrival),
                check_out_until=clock(leave),
            )


def kitchen_rows(docs, pilot):
    from datetime import date, timedelta

    for n, doc in enumerate(docs):
        lines = list(doc["lines"].values())
        name = next(
            (
                x
                for x in lines[1:]
                if len(x) > 5 and lines[0].casefold().startswith(x.casefold() + " ")
            ),
            None,
        )
        text = "\n".join(lines)
        street = re.search(
            r"\b\d{1,4} (?:rue|avenue|boulevard|place|road|street) [^,\n]{2,45}?(?=,? \d{5})",
            text,
            re.I,
        )
        clock = r"(midi|minuit|(?:[01]?\d|2[0-3])[:h][0-5]\d)"
        daily = re.search(
            r"\b(?:tous les jours|daily|every day) (?:de |from )?"
            + clock
            + r"\s*(?:à|to|[-–])\s*"
            + clock
            + r"\b",
            text,
            re.I,
        )

        def local(t):
            t = t.casefold()
            return {"midi": "12:00", "minuit": "00:00"}.get(
                t, t.replace("h", ":").zfill(5)
            )

        if not (name and daily and street):
            continue
        hours = []
        day = date.fromisoformat(pilot["departure_date"])
        while str(day) <= pilot["return_date"]:
            hours.append(
                dict(
                    date=str(day),
                    start=local(daily[1]),
                    end=local(daily[2]),
                    quote=daily[0],
                )
            )
            day += timedelta(days=1)
        # Upper end of the published main dish range, one main per diner.
        rate = re.search(
            r"(?:plats (?:vont )?de|main (?:courses|dishes) (?:range )?from) (?:[£€])?\d+(?:[.,]\d+)?\s*[€£]? (?:à|to) ((?:[€£]\d+(?:[.,]\d+)?|\d+(?:[.,]\d+)?\s*[€£]))",
            text,
            re.I,
        )
        yield dict(
            document=n,
            name=name,
            address=street[0],
            price=rate[1] if rate else "",
            price_quote=rate[0] if rate else "",
            meal_types=",".join(
                m
                for m, t in (("lunch", "12:00"), ("dinner", "19:00"))
                if local(daily[1])
                <= t
                < (local(daily[2]) if local(daily[2]) != "00:00" else "24:00")
            ),
            hours=hours,
        )


def fork(parent):
    state = read(parent)
    job = session()
    request = load(parent / "input.json")
    if not state["manifest"]["pilot"].get("conditional"):
        raise ValueError("Not a conditional run")
    for direction in state["region"].get("rail", {}).values():
        if "hash" in direction:
            name = "rail-" + direction["hash"] + ".json"
            save(job / name, load(parent / name))
    state["recovery"] = dict(parent=parent.name, seal=state.pop("seal"))
    state["revision"] = -1
    save(job / "input.json", request)
    return job, commit(job, state)


def restore(key):
    parent = directory(key)
    job, state = fork(parent)
    print("Restoring", job.name, flush=True)
    folders = archive(parent)
    save(job / "folders.json", {k: d.name for k, d in folders.items()})
    for kind, d in folders.items():
        if kind in ("stays", "food"):
            offers = list(
                hotel_rows(documents(d))
                if kind == "stays"
                else kitchen_rows(documents(d), state["manifest"]["pilot"])
            )
            save(d / "cards.json", offers)
            state, result = promote(job, state, d, kind, offers)
            print(kind, result, flush=True)
    for k in ("food", "places"):
        for file in sorted(parent.glob("research-" + k + ".json")):
            for row in load(file):
                d = directory(row["session"])
                for name in ("extraction.json", "retry.json"):
                    if (d / name).exists():
                        offers = load(d / name)["offers"]
                        state, result = promote(job, state, d, k, offers)
                        print(k, result, flush=True)
    print("Recovery checkpoint", job.name)


if __name__ == "__main__":
    from . import common
    import sys

    common.HOME = common.ROOT / "live/.local/trial"
    from . import revisions

    revisions.HOME = common.HOME
    restore(sys.argv[1])
