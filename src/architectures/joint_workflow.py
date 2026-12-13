"""Fixed evidence collection with one jointly authored planning decision."""

import json
from dataclasses import replace
from datetime import date, timezone

from .candidate_workflow import complete_candidate
from .common import DOMAIN_TOOLS, session
from .decision_checks import DecisionChecks
from .decisions import (DecisionIssue, JointPlanningDecision, StageResult, WorkflowState,
                        expand_joint_events, joint_submission_schema, schema_issues)
from .plan_compiler import check_public_request, decision_binding
from .typed_workflow import ROUTE_DISCOVERY, ROUTE_GUIDANCE, STAY_RULES, TRANSPORT_RULES, _stage_failure
from ..contracts import digest, jsonable


DISCOVERY = (
    ("transport", DOMAIN_TOOLS["transport"], TRANSPORT_RULES),
    ("stay", {"search_stays", "get_item"} | ROUTE_DISCOVERY, STAY_RULES),
    ("activities", {"search_places", "search_food", "get_item"},
     "Collect visits and meals with confirmed windows on the required dates. Do not select or exclude them for a tentative ticket."),
    ("routing", ROUTE_DISCOVERY, ROUTE_GUIDANCE),
)


class Evidence:
    def __init__(self, registry):
        self.registry = registry
        self.offers = {kind: {} for kind in ("transport", "stays", "places", "food")}
        self.routes = {}
        self.lookups = []

    def _offer(self, kind, row, seq):
        card, = self.registry.search_view("search_" + kind, {"items": [row]})["items"]
        ref = row["id"]
        existing = self.offers[kind].get(ref, {})
        self.offers[kind][ref] = {**existing, **card, "evidence_seq": seq}
        if row.get("booking_confirmations"):
            self.offers[kind][ref]["booking_confirmations"] = row["booking_confirmations"]

    def collect(self, events):
        for event in events:
            if event["kind"] != "tool_result":
                continue
            name, result, seq = event["name"], event["result"], event["seq"]
            if name.startswith("search_") and "items" in result:
                kind = name.removeprefix("search_")
                for row in result["items"]:
                    self._offer(kind, row, seq)
                self.lookups.append({"tool": name, "seq": seq, **{key: result[key] for key in
                                    ("filters", "total", "offset", "next_offset", "diagnostic") if key in result}})
            elif name == "get_item" and "id" in result:
                for kind, document in self.registry.catalogs.items():
                    if kind in self.offers and any(item.id == result["id"] for item in document.items):
                        self._offer(kind, result, seq)
                        break
            elif name in ROUTE_DISCOVERY and "error" not in result:
                self.routes[digest(result)] = {**result, "evidence_seq": seq}
            elif "error" in result:
                self.lookups.append({"tool": name, "seq": seq, "error": result["error"], "message": result.get("message")})

    def endpoints(self):
        result = []
        for kind, cards in self.offers.items():
            for ref, row in cards.items():
                if kind == "transport":
                    terminal = row["to_id"] if row["direction"] == "outbound" else row["from_id"]
                    result.append({"offer_id": ref, "direction": row["direction"], "location_id": terminal,
                                   "departure_at": row["departure_at"], "arrival_at": row["arrival_at"]})
                else:
                    result.append({"offer_id": ref, "kind": kind, "location_id": row["location_id"], "name": row["name"]})
        return result

    def context(self):
        locations = {row["location_id"] for row in self.endpoints()}
        relevant = []
        for route in self.routes.values():
            if route.get("preselection_only"):
                origins = [(i, ref) for i, ref in enumerate(route["origin_ids"]) if ref in locations]
                destinations = [(j, ref) for j, ref in enumerate(route["destination_ids"]) if ref in locations]
                if origins and destinations:
                    relevant.append({**route, "origin_ids": [ref for _, ref in origins],
                                     "destination_ids": [ref for _, ref in destinations],
                                     "cells": [[route["cells"][i][j] for j, _ in destinations] for i, _ in origins]})
            elif {route["origin_id"], route["destination_id"]} <= locations:
                relevant.append(route)
        return {"offers": {kind: list(rows.values()) for kind, rows in self.offers.items()},
                "routing": relevant, "lookups": self.lookups}

    def selection_issues(self, raw):
        selected = [(("transport", field), "transport", ref) for field, ref in raw["transport"].items()]
        selected.append((("stay", "offer_id"), "stays", raw["stay"]["offer_id"]))
        for i, row in enumerate(raw["activities"]["activities"]):
            kind = "places" if row["kind"] == "visit" else "food"
            selected.append((("activities", "activities", i, "offer_id"), kind, row["offer_id"]))
            booking_ids = {booking["id"] for booking in self.offers[kind].get(row["offer_id"], {})
                           .get("booking_confirmations", ())}
            if row["booking_id"] is not None and row["booking_id"] not in booking_ids:
                yield DecisionIssue("unshown_booking", "joint", ("activities", "activities", i, "booking_id"),
                                    row["booking_id"], "Use a booking shown in the evidence")
        for path, kind, ref in selected:
            if ref not in self.offers[kind]:
                yield DecisionIssue("unshown_offer", "joint", path, ref, f"Use an offer shown in {kind}", ref)
        visible_ids = {route.get("route_id") for route in self.context()["routing"]}
        for i, row in enumerate(raw["itinerary"]["events"]):
            ref = row.get("route_id")
            if ref is not None and ref not in visible_ids:
                yield DecisionIssue("unshown_route", "joint", ("itinerary", "events", i, "route_id"), ref,
                                    "Use a dated route shown in discovery or leave the ID null", ref)


def _joint_limits(checks, transport, stay, activities, events):
    """Necessary conditions using the submitted durations. No route or schedule search."""
    r, zone = checks.request, checks.zone
    catalog = checks.catalogs
    outward, returning = (catalog["transport"][ref] for ref in (transport.outbound_id, transport.return_id))
    lodging = catalog["stays"][stay.offer_id]
    units = stay.rooms * r.nights if lodging.price.price_unit == "room_night" else 1
    cost = checks._cost(outward, r.adults) + checks._cost(returning, r.adults) + checks._cost(lodging, units)
    durations = {e["activity_index"]: e["duration_minutes"] for e in events
                 if e["kind"] in {"visit", "meal"} and e["duration_minutes"]}
    days = {}
    for i, activity in enumerate(activities.activities):
        day = date.fromisoformat(activity.date)
        kind = "places" if activity.kind == "visit" else "food"
        item = catalog[kind][activity.offer_id]
        cost += checks._cost(item, r.adults)
        days.setdefault(day, []).append((item, durations.get(i, 1)))
    for day, entries in days.items():
        items, lengths = zip(*entries)
        slots = [slot for item in items for slot in checks._hours(item, day).intervals]
        earliest = max(outward.arrival_at, min(slot.start_at for slot in slots))
        latest = min(returning.departure_at, max(slot.end_at for slot in slots))
        # If the shops close earlier, time between last closing and departure can be used as buffer.
        buffer = r.constraints.min_departure_buffer_minutes if day == returning.departure_at.astimezone(zone).date() else 0
        minutes = sum(lengths)
        available = max(0, (latest.astimezone(timezone.utc) - earliest.astimezone(timezone.utc)).total_seconds() / 60)
        until_train = (returning.departure_at.astimezone(timezone.utc) - earliest.astimezone(timezone.utc)).total_seconds() / 60
        if minutes > available or minutes + buffer > until_train:
            yield DecisionIssue("joint_day_too_short", "joint", ("activities",), day.isoformat(),
                                "Selected activities and the return buffer must fit even before any transfers",
                                transport.return_id, details={"earliest_open_or_arrival": earliest, "window_end": latest,
                                    "available_minutes": available, "minutes_until_return": until_train,
                                    "activity_minimum_minutes": minutes, "departure_buffer_minutes": buffer,
                                    "minimum_minutes": minutes + buffer, "offer_ids": [item.id for item in items]})
    if r.budget_minor is not None and cost > r.budget_minor:
        yield DecisionIssue("joint_quoted_budget_exceeded", "joint", ("decision",), cost,
                            f"Known catalog subtotal at most {r.budget_minor} minor units before city fares")


def validate_joint(raw, state, registry, evidence, version):
    issues = list(evidence.selection_issues(raw))
    if issues:
        return None, issues
    proposed = replace(state, stages={key: entry for key, entry in state.stages.items() if key == "clarification"},
                       itinerary_binding=None)
    checks = DecisionChecks(proposed, registry)
    choices = {}
    for stage in ("transport", "stay", "activities", "itinerary"):
        data = expand_joint_events(raw[stage]) if stage == "itinerary" else raw[stage]
        if stage == "itinerary":
            # Run the lower-bound check before reporting downstream exact-start symptoms.
            issues.extend(_joint_limits(checks, **choices, events=data["events"]))
        selected, problems = checks.validate(stage, data)
        issues.extend(problems)
        if issues:
            return None, issues
        choices[stage] = selected
        if stage != "itinerary":
            proposed.stages[stage] = StageResult(stage, "completed", version, selected)
    decision = JointPlanningDecision(**choices)
    proposed.stages["itinerary"] = StageResult("itinerary", "completed", version, decision.itinerary)
    return proposed, []


def _submit(client, registry, state, evidence, task, version, feedback=None):
    runtime = registry.runtime
    phase = "joint_submission" if version == 1 else "joint_repair"
    runtime.event("workflow", "stage", stage=phase)
    schema = joint_submission_schema()
    context = {**task, "evidence": evidence.context(),
               "revealed_preferences": state.revealed_preferences, "answers": state.answers}
    if feedback is not None:
        context["previous_attempt"] = feedback
    messages = [{"role": "system", "content": (
        "Submit one complete joint decision from the shown offers. Choose the tickets, stay, activities and schedule "
        "together. For repair, reconsider the affected decisions together and retain compatible choices. "
        "Train events contain only kind; ticket times are derived. Use explicit transfers between different physical "
        "points. A matrix is preliminary; use a dated route ID only when the endpoints, mode and exact departure match "
        "or leave it null for the compiler. Reserve enough time for activities, transfers, stay and rest. For return, "
        "leave the required gap after the preceding event or end a sufficient explicit terminal buffer exactly at "
        "departure. Uncertain hours, availability and fares remain uncertain. If unable, submit insufficient_data "
        "with null decision and a substantive reason. Do not write a ManualPlan."
    )}, {"role": "user", "content": json.dumps(jsonable(context), ensure_ascii=False)}]
    review = {"version": version}
    try:
        reply = client.generate(messages, [], runtime, "workflow", schema)
        review["answer"] = reply.text
        try:
            if any(item.get("type") == "function_call" for item in reply.output):
                raise ValueError("tool call during submission")
            value = json.loads(reply.text)
        except (ValueError, TypeError, RecursionError):
            issues = [DecisionIssue("invalid_json", "joint", (), None, "A complete JSON submission")]
        else:
            issues = schema_issues("joint", value, schema)
        if not issues:
            raw, notes = value["decision"], value["unresolved"]
            if value["status"] == "insufficient_data" and raw is None and notes:
                review["unresolved"] = notes
                return None, "insufficient_data", {**review, "diagnostics": []}
            if value["status"] != "completed" or raw is None:
                issues = [DecisionIssue("invalid_joint_status", "joint", (), value["status"],
                                        "A completed decision or null with an insufficient-data reason")]
            else:
                proposed, issues = validate_joint(raw, state, registry, evidence, version)
                if proposed is not None:
                    proposed.stages["itinerary"] = replace(proposed.stages["itinerary"], unresolved=tuple(notes))
                    review["unresolved"] = notes
                    return proposed, "accepted", {**review, "diagnostics": []}
        return None, "invalid_decision", {**review, "diagnostics": jsonable(issues)}
    except Exception as exc:
        failure = _stage_failure(client, phase, exc)
        if failure is None:
            raise
        return None, failure.status, {**review, "diagnostics": jsonable(failure.diagnostics)}


def _result(state, status, explanation, review=None, plans=()):
    review = review or {}
    return {"status": {"resource_limit": "budget_exhausted", "provider_error": "error"}.get(status, status),
            "plans": list(plans), "workflow_state": jsonable(state), "explanation": explanation,
            "unresolved": [*review.get("unresolved", ()), *(f"{i['code']}: {i['expected']}"
                            for i in review.get("diagnostics", ()))]}


def run_joint_workflow(client, registry):
    runtime = registry.runtime
    state = WorkflowState(registry.request, registry.request_version)
    issue = check_public_request(state, registry)
    if issue:
        runtime.event("workflow", "request_rejected", issue=issue)
        return _result(state, "insufficient_data", issue.required, {"unresolved": [issue.code]})
    evidence = Evidence(registry)
    task = state.project("clarification", registry.snapshot_policy)
    task.pop("decisions")
    if registry.snapshot_policy:
        task["policy_rules"] = "Fixed lodging quotes, including Genius. Cafes are walk-in. Unknown hours and routes remain unknown."
    try:
        request = state.request
        if request.preferences.pace and request.preferences.interests and request.budget_minor is not None:
            runtime.event("workflow", "clarification_skipped", reason="Public pace, interests and budget are specified")
        else:
            runtime.event("workflow", "stage", stage="clarification")
            session(client, registry, "workflow", {**task, "goal": "Ask only useful missing preferences."},
                    allowed={"ask_user"}, discovery_turns=3, discovery_tools=3, question_answers=state.answers,
                    stop_at_question_limit=True)
        state.revealed_preferences = dict(registry.revealed)
        state.stages["clarification"] = StageResult("clarification", "completed", 1)
        task.update(revealed_preferences=dict(state.revealed_preferences), answers=dict(state.answers))
        for stage, names, goal in DISCOVERY:
            runtime.event("workflow", "stage", stage=stage)
            before = len(runtime.events)
            history = [{"role": "system", "content": (
                "Collect evidence for this fixed stage. Keep alternatives available for joint planning. "
                "Use the tools only for useful lookups, and finish once evidence is sufficient without a recap."
            )}]
            try:
                allowed = {d["name"] for d in registry.definitions} & names
                if allowed:
                    outcome = session(client, registry, "workflow", {**task, "stage": stage, "goal": goal,
                                      "available_points": evidence.endpoints(), "routing_guidance": ROUTE_GUIDANCE},
                                      allowed=allowed, history=history, discovery_turns=2, discovery_tools=6)
                    runtime.event("workflow", "stage_discovery", stage=stage, status=outcome["status"])
                else:
                    runtime.event("workflow", "stage_discovery", stage=stage, status="unavailable")
            finally:
                evidence.collect(runtime.events[before:])
    except Exception as exc:
        failure = _stage_failure(client, "discovery", exc)
        if failure is None:
            raise
        runtime.event("workflow", "joint_evidence", evidence=evidence.context())
        return _result(state, failure.status, "Discovery stopped", {"diagnostics": jsonable(failure.diagnostics)})
    runtime.event("workflow", "joint_evidence", evidence=evidence.context())
    proposed, status, review = _submit(client, registry, state, evidence, task, 1)
    runtime.event("workflow", "joint_attempt", status=status, **review)
    remaining = 1
    if status == "invalid_decision":
        proposed, status, review = _submit(client, registry, state, evidence, task, 2, review)
        runtime.event("workflow", "joint_attempt", status=status, **review)
        remaining = 0
    if proposed is None:
        return _result(state, status, "Joint decision was not accepted", review)

    accepted_answer = review["answer"]

    def repair(client, registry, accepted, issues, compiled, number, feedback):
        previous = {"diagnostics": issues, "answer": accepted_answer, "candidate_id": compiled.candidate_id}
        updated, status, review = _submit(client, registry, accepted, evidence, task, 2, previous)
        if updated is not None:
            updated.itinerary_binding = decision_binding(updated, registry.catalogs)
        return updated, "invalid_repair" if status == "invalid_decision" else status, review

    state, status, plans, explanation, notes = complete_candidate(
        client, registry, proposed, repair=repair, max_repairs=remaining)
    remaining_notes = [note for entry in state.stages.values() for note in entry.unresolved]
    return _result(state, status, explanation, {"unresolved": list(dict.fromkeys([*notes, *remaining_notes]))}, plans)
