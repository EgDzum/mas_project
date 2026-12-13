"""Direct scheduled services from Fintraffic, no inference of ticket stock."""

import gzip
import json
from datetime import datetime
from urllib.request import Request, urlopen
from zoneinfo import ZoneInfo

from .common import save, utc


def collect(d, origin, destination, start, end):
    for direction, a, b, day in [
        ("outbound", origin, destination, start),
        ("return", destination, origin, end),
    ]:
        if not (a.isalpha() and b.isalpha()):
            raise ValueError("Station codes required")
        url = f"https://rata.digitraffic.fi/api/v1/live-trains/station/{a}/{b}?departure_date={day}"
        req = Request(
            url,
            headers={
                "Digitraffic-User": "mas-project/live-demo",
                "Accept-Encoding": "gzip", "Accept":"application/json",
            },
        )
        with urlopen(req, timeout=30) as resp:
            body = resp.read()
            if resp.headers.get("Content-Encoding") == "gzip":
                body = gzip.decompress(body)
        data = json.loads(body)
        if not isinstance(data, list) or not data:
            raise ValueError(str(data)[:180])
        save(
            d / (direction + ".json"),
            {"url": url, "checked": utc(), "a": a, "b": b, "day": day, "data": data},
        )


def services(data, zone):
    for train in data["data"]:
        if train["cancelled"] or train["trainCategory"] not in (
            "Long-distance",
            "Commuter",
        ):
            continue

        def stop(code, kind, train=train):
            return next(
                (
                    datetime.fromisoformat(r["scheduledTime"]).astimezone(
                        ZoneInfo(zone)
                    )
                    for r in train["timeTableRows"]
                    if r["stationShortCode"] == code
                    and r["type"] == kind
                    and r.get("commercialStop")
                    and not r["cancelled"]
                ),
                None,
            )

        a, b = stop(data["a"], "DEPARTURE"), stop(data["b"], "ARRIVAL")
        if a and b and a < b and a.date().isoformat() == data["day"]:
            yield train["trainType"] + str(train["trainNumber"]), a, b
