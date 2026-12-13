"""Independent, offline verification of a live planner submission and its cost lines."""

import re
import sys
from collections import defaultdict
from datetime import datetime

from .common import HOME, load
from .draft import documents
from .helsinki import read_dataset
from .trip import replay


def check_inputs(d):
    # Verify the original browser evidence, not the model's notes.
    spec = load(
        d / "reviewed.json" if (d / "reviewed.json").exists() else d / "inputs.json"
    )
    for group in spec["sources"].values():
        for item in group:
            for field in ("page", "menu", "rules"):
                if field in item:
                    key, n = item[field]
                    source = load(d / (key + str(n) + ".json"))
                    if documents(HOME / key)[n]["proof"] != source["proof"]:
                        raise ValueError(f"{key}: evidence mismatch")
    dataset = read_dataset(d)
    if dataset.manifest["pilot"] != spec["pilot"]:
        raise ValueError("Wrong pilot")
    checked = load(d / "locate.json")
    if {r["id"] for r in checked} != {p["id"] for p in load(d / "locations.json")}:
        raise ValueError("Missing /locate evidence")
    for row in checked:
        loc = dataset.locations.resolve(row["id"])
        if (row["coordinates"]["latitude"], row["coordinates"]["longitude"]) != (
            loc.coordinates.latitude,
            loc.coordinates.longitude,
        ):
            raise ValueError("Wrong /locate evidence")
    if any(r["status"] != "matched" for r in checked):
        raise ValueError("Unmatched location")
    from .rail import services

    for direction in ("outbound", "return"):
        times = load(d / (direction + ".json"))
        estimate = spec["references"][direction]
        if any(
            t.price.price_kind != "estimated"
            or t.price.amount_minor != estimate["amount_minor"]
            or t.source.original_fields["price_reference"] != estimate
            for t in dataset.catalogs["transport"].items
            if t.direction == direction
        ):
            raise ValueError("Unsubstantiated fare estimate")
        available = set(services(times, dataset.manifest["pilot"]["timezone"]))
        for ticket in dataset.catalogs["transport"].items:
            if (
                ticket.direction == direction
                and (ticket.name, ticket.departure_at, ticket.arrival_at)
                not in available
            ):
                raise ValueError("Train missing in Fintraffic data")
    return dataset


def display(job):
    meta = load(job / "live.json")
    ds = check_inputs(HOME / meta["dataset"])
    items = {item.id: item for cat in ds.catalogs.values() for item in cat.items}
    submission = load(job / "submission.json")
    reviews = replay(job)
    if meta["architecture"] == "blackboard":
        state = load(job / "submission.json")["workflow_state"]
        if len(state["submitted_versions"]) != len(reviews) or any(
            v not in state["receipts"] for v in state["submitted_versions"]
        ):
            raise ValueError("Missing specialist receipt")
    if reviews != load(job / "checks.json"):
        raise ValueError("Replay differs from saved validation")
    print(meta["architecture"], submission["status"], "предложений", len(reviews))
    print("Ответы", load(job / "answers.json"))
    for i, (p, review) in enumerate(zip(submission["plans"], reviews, strict=True), 1):
        v = review["strict"]
        routes = {r["route_id"]: r for r in review["routes"]}
        print(
            "\nВариант", i, "strict exit", v["exit_code"], "нарушения", v["violations"]
        )
        print("Неподтверждено", sorted({x["code"] for x in v["incomplete_data"]}))
        walked = defaultdict(int)
        for e in p["items"]:
            key = e["reference_id"]
            start, end = (datetime.fromisoformat(e[k]) for k in ("start_at", "end_at"))
            text = f"{start:%d.%m %H:%M}–{end:%H:%M} {e['type']}"
            if key in routes:
                r = routes[key]
                text += f" {r['origin_id']} → {r['destination_id']} {r['actual_mode']} {r['distance_m']} m {key[:16]}"
                walked[start.date().isoformat()] += r["walking_distance_m"] or 0
            elif key in items:
                text += " " + items[key].name
                if e["type"] == "check_in":
                    text += " " + str(items[key].room_type)
            else:
                text += " " + key
            print(text)
        print("Пешком, м", dict(walked))
        if v["cost"]:
            costs = v["cost"]["lines"]
            for row in costs:
                item = items.get(row["reference_id"])
                print(
                    row["reference_id"],
                    row["cost_minor"] / 100,
                    "EUR",
                    item.source.source_url if item else "",
                )
            estimated = v["cost"]["estimate_minor"]
            if estimated is not None:
                if sum(x["cost_minor"] for x in costs) != estimated:
                    raise ValueError("Inconsistent line sum")
                print(
                    "Расчёт, евро",
                    estimated / 100,
                    "остаток от бюджета",
                    (meta["request"]["budget_minor"] - estimated) / 100,
                )
        print(
            "Цена поезда оценочная, гостиница от указанной суммы, питание по меню. Бронирования нет."
        )


if __name__ == "__main__":
    if not re.fullmatch("[a-f0-9]{16}", sys.argv[1]):
        raise ValueError("Expected planner run ID")
    display(HOME / sys.argv[1])
