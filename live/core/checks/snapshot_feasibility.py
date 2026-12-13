"""An explicit experiment over saved quotes, with the strict report as input."""

from ..evidence import synthetic_source, valid_url
from ..schemas import PILOT_CATALOG_VERSION, DynamicTransferEvent, parse_plan


POLICY = "live_quote_v1"
PILOT = "live_quote_v2"
POLICIES = (POLICY, PILOT)


def assess_snapshot(catalogs, request, plan, strict, policy=POLICY):
    if policy not in POLICIES or any(
        doc.snapshot_id != request.snapshot_id
        or doc.schema_version != PILOT_CATALOG_VERSION
        for doc in catalogs.values()
    ):
        raise ValueError(
            "Snapshot feasibility is restricted to the current live revision"
        )
    if strict["exit_code"] == 2 or not strict["full_trip_feasibility_evaluated"]:
        return {
            "policy": policy,
            "status": "input_error",
            "strict_exit_code": strict["exit_code"],
            "experimental_total_minor": None,
            "currency": request.currency,
            "violations": strict["violations"],
            "input_errors": strict["input_errors"],
            "blockers": [],
            "assumptions": [],
            "lines": [],
        }
    plan = parse_plan(plan) if isinstance(plan, dict) else plan
    rows = {
        item.id: (kind, item) for kind, doc in catalogs.items() for item in doc.items
    }
    events = {event.id: event for event in plan.items}
    charged = (strict["cost"] or {}).get("lines", [])
    covered = {
        row["reference_id"] for row in charged if type(row.get("cost_minor")) is int
    }
    allowed = {"transport", "stays", "places", "food"}
    quoted = {
        id
        for id, (kind, item) in rows.items()
        if kind in allowed
        and item.price.amount_minor is not None
        and item.price.currency == request.currency
        and item.price.price_kind in {"listed", "free", "estimated"}
        and valid_url(item.source.source_url)
        and not synthetic_source(item.source)
    }

    def item_id(issue):
        if issue["code"] in {"MISSING_SOURCE", "UNSUPPORTED_FACTS"}:
            tail = (
                issue["message"]
                .removeprefix("Missing source URL/check timestamp: ")
                .removeprefix("Unconfirmed fields for ")
            )
            return tail.split(":", 1)[0]
        value = issue["object_id"]
        return events[value].reference_id if value in events else value

    conditional = policy == PILOT and any(
        item.source.original_fields.get("conditional") for _, item in rows.values()
    )
    if conditional:
        quoted.update(
            key
            for key, (_, item) in rows.items()
            if item.source.original_fields.get("conditional")
            and item.price.price_kind == "unknown"
            and valid_url(item.source.source_url)
            and not synthetic_source(item.source)
        )
    assumptions, blockers = [], []
    optional_storage = policy == PILOT and not request.constraints.luggage_required
    unpriced_storage = False
    for issue in strict["incomplete_data"]:
        code = issue["code"]
        id = item_id(issue)
        event = events.get(issue["object_id"])
        kind = rows[id][0] if id in rows else None
        basis = None
        if (
            conditional
            and code == "UNKNOWN_CITY_FARE"
            and ((strict["cost"] or {}).get("city_fares") or {}).get("diagnostic")
            == "missing_or_ambiguous_regional_fare"
        ):
            basis = "regional_fare_unknown"
        elif (
            conditional
            and id in quoted
            and code
            in {
                "UNKNOWN_BOARDING_CONDITIONS",
                "UNKNOWN_INTERCHANGE_REQUIREMENTS",
                "UNKNOWN_FULL_PRICE",
            }
        ):
            basis = "must_verify_before_travel"
        elif (
            code == "ESTIMATED_CITY_FARE"
            and policy == PILOT
            and ((strict["cost"] or {}).get("city_fares") or {}).get("status")
            == "estimated"
        ):
            basis = "estimated_city_fare"
        elif id in quoted:
            if code == "UNKNOWN_AVAILABILITY" and kind in {
                "transport",
                "stays",
                "places",
            }:
                basis = (
                    "listed_offer_available_in_snapshot"
                    if kind != "places"
                    else "catalogued_visit_open_during_saved_hours"
                )
            elif (
                code == "BOOKING_UNCONFIRMED"
                and kind == "food"
                and event
                and event.type == "meal"
            ):
                basis = "cafes_modelled_as_walk_in"
            elif (
                policy == PILOT
                and code == "BOOKING_UNCONFIRMED"
                and kind == "places"
                and event
                and not event.booking_id
                and rows[id][1].booking_required is None
            ):
                basis = "visit_reservation_requirement_unconfirmed"
            elif (
                optional_storage
                and kind == "stays"
                and event
                and event.type in {"luggage_drop", "luggage_pickup"}
                and id == plan.selected_stay.reference_id
                and rows[id][1].luggage_storage_available is not False
            ):
                if code == "UNKNOWN_STORAGE":
                    basis = "optional_hotel_storage_assumed_available"
                elif (
                    code == "UNKNOWN_STORAGE_PRICE"
                    and rows[id][1].luggage_price is None
                ):
                    basis = "possible_storage_surcharge_excluded_from_snapshot_total"
                    unpriced_storage = True
            elif code in {"MISSING_SOURCE", "UNSUPPORTED_FACTS"}:
                basis = "observed_live_fields"
            elif code == "UNKNOWN_FULL_PRICE" and id in covered:
                basis = (
                    "food_catalog_estimate" if kind == "food" else "live_observation"
                )
        if basis:
            assumptions.append(
                {"rule": basis, "reference_id": id, "strict_issue": issue}
            )
        else:
            blockers.append(issue)

    violations = list(strict["violations"])
    used = {plan.selected_stay.reference_id}
    for event in plan.items:
        if event.type in {"transport", "visit", "meal"}:
            used.add(event.reference_id)
    for id in sorted(used):
        if id not in quoted:
            blockers.append({"code": "SNAPSHOT_QUOTE_MISSING", "reference_id": id})
        if id not in rows:
            continue
        kind, item = rows[id]
        fields = item.source.original_fields
        keys = (
            ("available_rooms", "reported_available_rooms")
            if kind == "stays"
            else (
                ("available_seats", "reported_available_seats")
                if kind == "transport"
                else ()
            )
        )
        amount = plan.selected_stay.rooms if kind == "stays" else request.adults
        if any(type(fields.get(key)) is int and fields[key] < amount for key in keys):
            violations.append(
                {
                    "code": "SNAPSHOT_INSUFFICIENT_INVENTORY",
                    "reference_id": id,
                    "required": amount,
                }
            )

    cost = strict["cost"] or {}
    value = cost.get("estimate_minor")
    if (
        value is None
        and unpriced_storage
        and not cost.get("violations")
        and used <= covered
        and not blockers
        and all(
            i["code"]
            in {"UNKNOWN_STORAGE_PRICE", "UNKNOWN_FULL_PRICE", "ESTIMATED_CITY_FARE"}
            for i in cost.get("incomplete_data", [])
        )
    ):
        # Sum the proven components only. No fabricated zero-price storage line.
        value = sum(line["cost_minor"] for line in charged)
    has_transfers = any(isinstance(event, DynamicTransferEvent) for event in plan.items)
    if (
        not conditional
        and has_transfers
        and (cost.get("city_fares") or {}).get("total_minor") is None
    ):
        blockers.append({"code": "SNAPSHOT_CITY_PRICE_UNKNOWN"})
    if type(value) is not int:
        if not conditional:
            blockers.append({"code": "SNAPSHOT_TOTAL_UNKNOWN"})
    elif request.budget_minor is None:
        blockers.append({"code": "SNAPSHOT_BUDGET_UNKNOWN"})
    elif value > request.budget_minor:
        violations.append(
            {
                "code": "SNAPSHOT_BUDGET_EXCEEDED",
                "total_minor": value,
                "budget_minor": request.budget_minor,
            }
        )
    if (
        isinstance(value, int)
        and plan.total_cost_minor is not None
        and plan.total_cost_minor != value
    ):
        violations.append(
            {
                "code": "SNAPSHOT_TOTAL_COST_MISMATCH",
                "total_minor": value,
                "declared_minor": plan.total_cost_minor,
            }
        )
    result = {
        "policy": policy,
        "status": "failed" if violations else ("incomplete" if blockers else "passed"),
        "strict_exit_code": strict["exit_code"],
        "experimental_total_minor": value,
        "currency": request.currency,
        "violations": violations,
        "blockers": blockers,
        "assumptions": assumptions,
        "input_errors": [],
        **({"unpriced_extras": ["optional_hotel_storage"]} if unpriced_storage else {}),
        "lines": [
            {
                **line,
                "snapshot_price_basis": "estimated_food"
                if rows.get(line["reference_id"], (None,))[0] == "food"
                else "estimated_city_fare"
                if line["label"] == "CITY ticket" and not line["full_price_confirmed"]
                else "saved_tariff"
                if line["label"] == "CITY ticket"
                else "live_observation",
            }
            for line in charged
        ],
    }
    if conditional:
        from ...conditional import dimensions

        return dimensions(result, strict, request, rows, used)
    return result
