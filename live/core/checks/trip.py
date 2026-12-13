"""Deterministic validation. Unknown evidence never becomes a zero or a pass."""

from __future__ import annotations

from math import ceil
from pathlib import Path

from ..catalog import LoadedDataset
from ..schemas import DynamicTransferEvent, Problem
from ..validator import _build_indexes
from ..routing.hsl import calculate_fares
from .dynamic_routes import check_route, resolve_routes


def calculate_cost(catalogs, request, plan, *, context=None, route_evidence=None):
    """Account every charge once; unknown charge => total is null."""
    if context:
        context.verify(catalogs)
    index = _build_indexes(LoadedDataset(Path("."), request.id, catalogs=catalogs))
    lines, violations, unknown = [], [], []
    suffix = "minor"
    line_cost_key = f"cost_{suffix}"
    dynamic_routes, route_errors = resolve_routes(
        catalogs, request, plan, route_evidence
    )
    violations.extend(route_errors)

    def charge(item, quantity, expected, label, price=None):
        price = price or item.price
        if price.price_unit not in expected or price.currency != request.currency:
            violations.append(
                Problem(
                    "INVALID_PRICE_UNIT",
                    f"Invalid price unit/currency: {label}",
                    object_id=item.id,
                )
            )
            return
        synthetic = price.price_kind == "synthetic_assumption"
        confirmed = (
            price.amount_minor is not None
            and price.includes_mandatory_fees is True
            and (
                price.price_kind
                not in {"unknown", "indicative_test_value", "synthetic_assumption"}
                and (price.price_kind != "estimated")
                or (
                    synthetic
                    and context is not None
                    and context.supports(item, "price")
                )
            )
        )
        if not confirmed:
            unknown.append(
                Problem(
                    "UNKNOWN_FULL_PRICE",
                    f"Full price not confirmed: {label}",
                    object_id=item.id,
                )
            )
        if price.amount_minor is None:
            return
        lines.append(
            {
                "label": label,
                "reference_id": item.id,
                "quantity": quantity,
                f"unit_{suffix}": price.amount_minor,
                line_cost_key: price.amount_minor * quantity,
                "full_price_confirmed": confirmed and not synthetic,
                "synthetic_assumption": synthetic,
                "condition_price_defined": confirmed,
            }
        )

    stay = index.unique("stays").get(plan.selected_stay.reference_id)
    if stay:
        if stay.price.price_unit == "stay_offer":
            if (
                plan.selected_stay.nights != request.nights
                or not stay.matches_occupancy(
                    request.adults,
                    plan.selected_stay.rooms,
                    request.start_date,
                    request.end_date,
                )
            ):
                violations.append(
                    Problem(
                        "STAY_OFFER_SCOPE",
                        "Stay quote does not cover the occupancy or dates",
                        object_id=stay.id,
                    )
                )
            else:
                charge(stay, 1, {"stay_offer"}, "stay")
        else:
            charge(
                stay,
                plan.selected_stay.rooms * plan.selected_stay.nights,
                {"room_night"},
                "stay",
            )
    else:
        unknown.append(Problem("UNKNOWN_STAY_PRICE", "Selected stay is missing"))
    kinds = {
        "transport": "transport",
        "transfer": "transfers",
        "visit": "places",
        "meal": "food",
    }
    for event in plan.items:
        if isinstance(event, DynamicTransferEvent):
            route = dynamic_routes.get(event.id)
            if route is not None:
                if event.start_at is None or event.end_at is None:
                    unknown.append(
                        Problem(
                            "UNKNOWN_ROUTE_TIME",
                            "Transfer event has no complete interval",
                            object_id=event.id,
                        )
                    )
                else:
                    errs, unconfirmed = check_route(
                        event, route, event.start_at, event.end_at, request
                    )
                    violations.extend(errs)
                    unknown.extend(unconfirmed)
            continue
        if event.type in kinds:
            item = index.unique(kinds[event.type]).get(event.reference_id)
            if not item:
                unknown.append(
                    Problem(
                        "UNKNOWN_EVENT_PRICE",
                        "Referenced object missing",
                        object_id=event.id,
                    )
                )
                continue
            units = {
                "transport": {"adult_ticket"},
                "visit": {"adult_visit"},
                "meal": {"adult_meal"},
                "transfer": {"person_trip", "vehicle_trip", "group_trip"},
            }
            quantity = request.adults
            if event.type == "transfer" and item.price.price_unit == "group_trip":
                quantity = 1
                if item.price.group_size_adults is None:
                    unknown.append(
                        Problem(
                            "UNKNOWN_GROUP_SIZE",
                            "Group fare occupancy not specified",
                            object_id=event.id,
                        )
                    )
                elif item.price.group_size_adults != request.adults:
                    violations.append(
                        Problem(
                            "GROUP_SIZE_MISMATCH",
                            "Group fare is for a different number of adults",
                            object_id=event.id,
                        )
                    )
            elif event.type == "transfer" and item.price.price_unit == "vehicle_trip":
                if item.vehicle_capacity_adults is None:
                    unknown.append(
                        Problem(
                            "UNKNOWN_VEHICLE_CAPACITY",
                            "Vehicle capacity missing",
                            object_id=item.id,
                        )
                    )
                    continue
                quantity = ceil(request.adults / item.vehicle_capacity_adults)
            if event.quantity != quantity:
                violations.append(
                    Problem(
                        "WRONG_QUANTITY",
                        f"Expected quantity {quantity}",
                        object_id=event.id,
                    )
                )
            charge(item, quantity, units[event.type], event.id)
        elif event.type == "luggage_drop" and stay:
            if stay.luggage_price is None:
                unknown.append(
                    Problem(
                        "UNKNOWN_STORAGE_PRICE",
                        "Luggage storage price missing",
                        object_id=event.id,
                    )
                )
            else:
                charge(stay, 1, {"group_storage"}, event.id, stay.luggage_price)
    fare_quote = None
    if dynamic_routes and route_evidence.fares["currency"] != request.currency:
        violations.append(
            Problem(
                "INVALID_PRICE_UNIT", "CITY fare calculation requires matching currency"
            )
        )
    elif dynamic_routes and not violations:
        fare_quote = calculate_fares(
            tuple(dynamic_routes.values()), route_evidence.fares, request.adults
        )
        if fare_quote["total_minor"] is None:
            unknown.append(
                Problem(
                    "UNKNOWN_CITY_FARE",
                    f"City fare is unconfirmed: {fare_quote['diagnostic']}",
                )
            )
        else:
            estimated = fare_quote["status"] == "estimated"
            if estimated:
                unknown.append(
                    Problem(
                        "ESTIMATED_CITY_FARE",
                        "CITY conditions unconfirmed. Budget uses regional fare estimate.",
                    )
                )
            for number, ticket in enumerate(fare_quote["tickets"], start=1):
                lines.append(
                    {
                        "label": "CITY ticket",
                        "reference_id": f"{ticket['fare_id']}:{number}",
                        "quantity": ticket["adults"],
                        "unit_minor": ticket["unit_minor"],
                        "cost_minor": ticket["cost_minor"],
                        "route_ids": ticket["route_ids"],
                        "full_price_confirmed": not estimated,
                        "synthetic_assumption": False,
                        "condition_price_defined": not estimated,
                    }
                )
    total = None if unknown or violations else sum(x[line_cost_key] for x in lines)
    estimate = (
        None
        if violations
        or any(
            p.code
            in {
                "UNKNOWN_EVENT_PRICE",
                "UNKNOWN_STAY_PRICE",
                "UNKNOWN_VEHICLE_CAPACITY",
                "UNKNOWN_STORAGE_PRICE",
                "UNKNOWN_CITY_FARE",
                "UNKNOWN_ROUTE_TIME",
            }
            for p in unknown
        )
        or any(
            p.code == "UNKNOWN_FULL_PRICE"
            and not any(line["reference_id"] == p.object_id for line in lines)
            for p in unknown
        )
        else sum(x[line_cost_key] for x in lines)
    )
    if request.budget_minor is None:
        unknown.append(Problem("UNKNOWN_BUDGET", "Scenario budget missing"))
    elif total is not None and total > request.budget_minor:
        violations.append(
            Problem("BUDGET_EXCEEDED", f"{total} > {request.budget_minor}")
        )
    if (
        total is not None
        and plan.total_cost_minor is not None
        and total != plan.total_cost_minor
    ):
        violations.append(
            Problem("TOTAL_COST_MISMATCH", "Declared total differs from computed total")
        )
    return {
        "lines": lines,
        f"total_{suffix}": total,
        f"estimate_{suffix}": estimate,
        **({"currency": request.currency} if suffix == "minor" else {}),
        **({"city_fares": fare_quote} if fare_quote is not None else {}),
        "violations": [p.to_dict() for p in violations],
        "incomplete_data": [p.to_dict() for p in unknown],
    }


# Only this isolated live module imports the live pricing implementation.
# The shared validator body and the original src.checks.trip module remain untouched.
from ..base_checks import trip as _live_checks

_live_checks.calculate_cost = calculate_cost


def validate_trip(catalogs, request, plan, **kwargs):
    from ...boarding import check_boarding

    report = _live_checks.validate_trip(catalogs, request, plan, **kwargs)
    if not report.input_errors:
        check = check_boarding(catalogs, request, plan)
        if check:
            report.checks.append(check)
    return report
