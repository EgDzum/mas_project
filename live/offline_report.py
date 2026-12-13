"""Print verified live candidates without opening a browser, Valhalla or an API."""

from .common import load
from .revisions import read
from .core.routing.store import RouteStore


def report(job):
    from .loop import replay

    checks = replay(job)
    state = read(job)
    if state["region"].get("provider") == "transitous":
        from .transitous import CREDIT

        print(CREDIT)
    sub = load(job / "final.json")
    currency = sub["request"]["currency"]

    def money(minor):
        if minor is None:
            return "неизвестно"
        return f"{minor // 100}.{minor % 100:02d} {currency}"

    offers = {
        item["id"]: item for doc in state["catalogs"].values() for item in doc["items"]
    }
    locations = {p["id"]: p["name"] for p in state["locations"]}
    store = RouteStore(job / "routes.sqlite", read_only=True)
    print(
        sub["architecture"],
        sub["result"]["status"],
        sub["result"]["explanation"],
        "планов",
        len(checks),
    )
    for update in sub["history"]:
        print(
            update["actor"],
            update["status"],
            update.get("ids", []),
            update.get("errors", []),
        )
    for plan, check in zip(sub["plans"], checks, strict=True):
        strict, live = check["strict"], check["live"]
        print(
            "\n",
            plan["id"],
            "strict",
            strict["exit_code"],
            "live",
            live["status"],
            "оценка",
            money(live["experimental_total_minor"]),
        )
        print(
            "Ограничения",
            sorted(
                {i["code"] for i in strict["incomplete_data"] + strict["violations"]}
            ),
        )
        for result in strict.get("checks", []):
            if result.get("name") == "boarding":
                print(result["message"])
        if "decision" in live:
            print(
                "Итог",
                live["decision"],
                "Логистика",
                live["logistics"],
                "Бюджет",
                live["budget"],
                "Наличие",
                live["commercial"],
            )
            print(
                "Учтённая часть расходов",
                money(live["known_subtotal_minor"]),
                "из",
                money(sub["request"]["budget_minor"]),
            )
            for evidence in live["evidence"]:
                print(
                    "Проверить",
                    evidence["id"],
                    evidence["price_kind"],
                    evidence["source"],
                    evidence["checked_at"],
                )
        charges = {c["label"]: money(c["cost_minor"]) for c in live["lines"]}
        print("Проживание", charges.get("stay"))
        sources = {}
        for e in plan["items"]:
            key = e["reference_id"]
            label = e.get("label") or ""
            if e["type"] == "transfer":
                r = store.get(key)
                label = f"{locations[r.origin_id]} → {locations[r.destination_id]} {e['mode']} {r.walking_distance_m} м пешком"
            elif key in offers:
                row = offers[key]
                label = row["name"]
                if e["type"] == "transport":
                    label += (
                        f" {row['mode']} [{row['departure_at']} → {row['arrival_at']}]"
                    )
                    label += " " + (
                        row["original_fields"].get("boarding_conditions")
                        or "Условия посадки не подтверждены"
                    )
                sources[key] = (
                    row["source_url"],
                    row["checked_at"],
                    row["original_fields"].get("price_basis", ""),
                )
            print(
                e["start_at"][:16],
                e["end_at"][11:19],
                e["type"],
                label,
                charges.get(e["id"], ""),
            )
        for key, source in sources.items():
            print(key, *source)
    if (job / "usage.json").exists():
        u = load(job / "usage.json")
        print("Секунды", u["seconds"], "USD с резервом поиска", u["cost_usd"])
