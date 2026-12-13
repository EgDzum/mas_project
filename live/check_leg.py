"""Isolated manual check between unique live observations. Does not publish a plan."""

from datetime import datetime
import argparse
from . import common
from .transitous import CREDIT


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("session")
    parser.add_argument("--online", action="store_true")
    args = parser.parse_args()
    common.HOME = common.ROOT / "live/.local/trial"
    from .revisions import directory, read, dataset
    from .region import routing, Evidence
    from .core.routing.models import RouteRequest, RoutingMode
    from .core.routing.tools import compact
    from .core.routing.hsl import calculate_fares

    import sys

    sys.stdout.reconfigure(errors="backslashreplace")
    print(CREDIT)
    job = directory(args.session)
    state = read(job)
    ds = dataset(state)
    (place,) = state["catalogs"]["places"]["items"]
    (meal,) = state["catalogs"]["food"]["items"]
    start = datetime.fromisoformat(place["opening_hours"][0]["intervals"][-1]["end_at"])
    proof = job / "diagnostic"
    proof.mkdir(exist_ok=True)
    service = routing(
        ds, dict(state["region"], online=args.online), proof / "routes.sqlite"
    )
    service.client.session = str(job)
    evidence = Evidence(service.store, ds.locations, ds.manifest, ds.fares)
    req = RouteRequest(place["id"], meal["id"], RoutingMode.MULTIMODAL, start)
    route = evidence.resolve(service.get_route(req).route_id)
    print(compact(route))
    print(calculate_fares([route], ds.fares, state["manifest"]["pilot"]["adults"]))


if __name__ == "__main__":
    main()
