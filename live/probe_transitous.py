"""Small explicit prototype checks, no LLM."""

from argparse import ArgumentParser
from datetime import datetime
import json
from .transitous import Transitous, ROOT, CREDIT

CASES = {
    "london-walk": ("51.5308,-0.1238", "51.5194,-0.1270", "WALK"),
    "paris-walk": ("48.8809,2.3553", "48.8768,2.3594", "WALK"),
    "berlin-walk": ("52.5251,13.3694", "52.5163,13.3777", "WALK"),
    "london": ("51.5308,-0.1238", "51.5010,-0.1416", "TRANSIT"),
    "paris": ("48.8809,2.3553", "48.8584,2.2945", "TRANSIT"),
    "berlin": ("52.5251,13.3694", "52.5010,13.2766", "TRANSIT"),
    "london-paris": ("51.5308,-0.1238", "48.8809,2.3553", "RAIL"),
    "paris-brussels": ("48.8809,2.3553", "50.8358,4.3365", "RAIL"),
    "vienna": ("48.1853,16.3765", "48.2082,16.3738", "TRANSIT"),
}


def main():
    import sys

    sys.stdout.reconfigure(errors="backslashreplace")
    parser = ArgumentParser()
    parser.add_argument("case", nargs="+", choices=[*CASES, "geocode", "matrix"])
    parser.add_argument("--time", required=True, type=datetime.fromisoformat)
    parser.add_argument("--online", action="store_true")
    args = parser.parse_args()
    client = Transitous(online=args.online)
    print(CREDIT)
    for name in args.case:
        if name == "geocode":
            result = client.get(
                "v1/geocode", dict(text="Musée du Louvre, Paris", language="fr")
            )
        elif name == "matrix":
            result = client.get(
                "v1/one-to-many",
                dict(
                    one="48.8809;2.3553",
                    many="48.8768;2.3594",
                    arriveBy="false",
                    withDistance="true",
                    mode="WALK",
                    max=3600,
                    maxMatchingDistance=50,
                ),
            )
        else:
            a, b, m = CASES[name]
            result = client.plan(a, b, args.time, m)
        file = ROOT / (name + "-" + str(int(args.time.timestamp())) + ".json")
        file.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
        v = result["body"]
        print(
            name,
            str(v)[:200]
            if isinstance(v, list)
            else [
                (it["duration"], [leg["mode"] for leg in it["legs"]])
                for it in v.get("direct", []) + v.get("itineraries", [])
            ][:3],
            flush=True,
        )


if __name__ == "__main__":
    main()
