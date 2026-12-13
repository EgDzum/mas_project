"""Metered, public MOTIS 2 client. Raw request receipts stay local."""

import json
import sqlite3
import time
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import urlencode
from urllib.request import build_opener, HTTPRedirectHandler, Request
from urllib.error import HTTPError, URLError
from email.utils import parsedate_to_datetime

from .core.routing.client import routing_meter
from .core.routing.exceptions import InvalidResponse, ServerUnavailable, InvalidRequest

ROOT = Path(__file__).parent / ".local"
API = "https://api.transitous.org/api/"
AGENT = "mas-project-live/1.0 (+https://github.com/kamawwanai/mas_project)"
CREDIT = "Transitous https://transitous.org/sources/ | © OpenStreetMap contributors https://www.openstreetmap.org/copyright"


def reject_nonfinite(value):
    raise ValueError("Non-finite measurement")


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


class Transitous:
    def __init__(self, root=ROOT, budget=None, online=False, session=None):
        self.root = Path(root)
        self.root.mkdir(exist_ok=True, parents=True)
        self.calls = self.hits = 0
        self.budget = budget
        self.online = online
        self.session = str(session or "prototype")

    def get(self, path, params):
        if path not in {"v6/plan", "v1/geocode", "v1/one-to-many"}:
            raise InvalidRequest("Unsupported MOTIS endpoint")
        meter = routing_meter.get()
        if meter:
            meter.check()
        url = API + path + "?" + urlencode(sorted(params.items()))
        with closing(
            sqlite3.connect(
                self.root / "transitous.sqlite", timeout=30, isolation_level=None
            )
        ) as db:
            db.execute(
                "CREATE TABLE IF NOT EXISTS calls (url TEXT, ts REAL, until_ts REAL, receipt TEXT)"
            )
            db.execute("CREATE TABLE IF NOT EXISTS usage (job TEXT,ts REAL)")
            db.execute("BEGIN IMMEDIATE")
            now = time.time()
            row = db.execute(
                "SELECT receipt FROM calls WHERE url=? AND receipt IS NOT NULL AND ts>? ORDER BY ts DESC LIMIT 1",
                (url, now - (86400 if path == "v1/geocode" else 600)),
            ).fetchone()
            if row:
                self.hits += 1
                if meter:
                    with meter.lock:
                        meter.counts["transitous_cache_hits"] = (
                            meter.counts.get("transitous_cache_hits", 0) + 1
                        )
                return json.loads(row[0])
            used = db.execute(
                "SELECT COUNT(*) FROM usage WHERE job=? AND ts>?",
                (self.session, now - 86400),
            ).fetchone()[0]
            if not self.online or (self.budget is not None and max(used,self.calls)>=self.budget):
                raise ServerUnavailable(
                    "Transitous offline or local request cap reached"
                )
            count, last = db.execute(
                "SELECT count(*),max(until_ts) FROM calls WHERE ts>?", (now - 86400,)
            ).fetchone()
            delay = (last or 0) - now
            blocked = db.execute("SELECT max(until_ts) FROM calls").fetchone()[0]
            if delay > 4 or (blocked or 0) > now + 4:
                raise ServerUnavailable("Transitous cooldown")
            if delay > 0:
                time.sleep(delay)
            timeout = 22
            if meter:
                with meter.lock:
                    meter.check()
                    timeout = min(
                        timeout,
                        max(
                            0.01,
                            meter.started + meter.limits.seconds - time.monotonic(),
                        ),
                    )
                    meter.counts["transitous_http_attempts"] = (
                        meter.counts.get("transitous_http_attempts", 0) + 1
                    )
                meter.event("routing", "transitous_request", endpoint=path)
            self.calls += 1
            ts = time.time()
            key = db.execute(
                "INSERT INTO calls VALUES (?,?,?,NULL)", (url, ts, ts + 2)
            ).lastrowid
            db.execute("INSERT INTO usage VALUES (?,?)", (self.session, ts))
            db.commit()
            try:
                req = Request(
                    url, headers={"User-Agent": AGENT, "Accept": "application/json"}
                )
                with build_opener(NoRedirect()).open(req, timeout=timeout) as response:
                    raw = response.read(5_000_001)
                    if len(raw) > 5_000_000:
                        raise InvalidResponse("Oversized MOTIS reply")
                    body = json.loads(raw, parse_constant=reject_nonfinite)
                    receipt = dict(
                        url=url,
                        checked_at=datetime.now(timezone.utc).isoformat(),
                        status=response.status,
                        body=body,
                    )
            except HTTPError as exc:
                retry = exc.headers.get("Retry-After")
                wait = 300 if exc.code in (403, 429, 503) else 2
                if retry:
                    try:
                        wait = max(
                            wait,
                            float(retry)
                            if retry.isdecimal()
                            else parsedate_to_datetime(retry).timestamp() - time.time(),
                        )
                    except (ValueError, TypeError, OverflowError):
                        wait = max(wait, 300)
                db.execute(
                    "UPDATE calls SET until_ts=? WHERE rowid=?",
                    (time.time() + wait, key),
                )
                raise ServerUnavailable(
                    f"Transitous HTTP {exc.code}, Retry-After={retry}"
                ) from exc
            except (URLError, TimeoutError, OSError) as exc:
                raise ServerUnavailable(str(exc)) from exc
            except (ValueError, UnicodeError) as exc:
                raise InvalidResponse("Malformed MOTIS JSON") from exc
            db.execute(
                "UPDATE calls SET receipt=? WHERE rowid=?", (json.dumps(receipt), key)
            )
            return receipt

    def plan(self, start, end, when, mode):
        return self.get("v6/plan", plan_params(start, end, when, mode))


def plan_params(start, end, when, mode):
    if not when.tzinfo:
        raise InvalidRequest("Timezone required")
    direct = mode in ("WALK", "CAR")
    return dict(
        fromPlace=start,
        toPlace=end,
        time=when.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        directModes=mode if direct else "",
        transitModes="" if direct else mode,
        numItineraries=3 if mode == "RAIL" else 1,
        maxItineraries=3,
        **({"maxDirectTime": 5400} if mode == "WALK" else {}),
    )


