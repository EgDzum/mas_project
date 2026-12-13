"""Light manual geocoder diagnostic, explicit public queries only."""

import sys, json
from .transitous import Transitous, ROOT, CREDIT
from .core.contracts import digest

if __name__ == "__main__":
    sys.stdout.reconfigure(errors="backslashreplace")
    print(CREDIT)
    api = Transitous(online=True)
    for text in sys.argv[1:]:
        r = api.get("v1/geocode", dict(text=text, language="en"))
        (ROOT / ("geo-" + digest(text)[:10] + ".json")).write_text(
            json.dumps(r), encoding="utf-8"
        )
        print(
            text,
            [
                (p["type"], p["name"], p.get("houseNumber"), p.get("tz"))
                for p in r["body"][:5]
            ],
        )
