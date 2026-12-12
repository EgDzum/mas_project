import json
from .common import DOMAIN_TOOLS, PROPOSAL_SCHEMA, session, public_task, SUMMARY_SCHEMA
from ..selection import conditional_issues


STAGE_GOALS = {
    "analysis": "Summarize constraints and search needs.",
    "search": "Gather catalog candidates.",
    "clarification": "Ask a useful preference question or skip.",
    "transport": "Shortlist a few compatible outbound and return offers. Page only if the visible offers fail a requirement.",
    "stay": "Shortlist a few stays compatible with occupancy, dates and preferences.",
    "places": "Shortlist places and meals with suitable opening windows.",
    "logistics": "Use exact dated routes for shortlisted legs and check timing and budget.",
    "generation": "Assemble complete alternatives from the supplied proposals.",
}


def shortlist(stage, proposal, request):
    """Prune only incompatible facts and bound what the next stage sees."""
    start, end = request.start_date.isoformat(), request.end_date.isoformat()
    buckets = {}
    excluded = []
    for row in proposal["objects"]:
        eligible = row.get("availability_status") != "unavailable"
        if stage == "transport":
            direction = row.get("direction")
            cities = (request.origin_city, request.destination_city)
            if direction == "return":
                cities = cities[::-1]
            eligible = (eligible and direction in {"outbound", "return"}
                        and row["service_date"] == (start if direction == "outbound" else end)
                        and (row["from_station"]["city"], row["to_station"]["city"]) == cities)
            bucket = direction
        elif stage == "stay":
            capacity = row.get("room_capacity_adults")
            eligible = (eligible and row.get("city") == request.destination_city
                        and row.get("check_in_date") == start and row.get("check_out_date") == end
                        and row["requested_adults"] == request.adults
                        and (capacity is None or capacity * row["requested_rooms"] >= request.adults))
            bucket = stage
        else:
            closed = {day["date"] for day in row.get("opening_hours", []) if day["status"] == "closed"}
            eligible = (eligible and ("category" in row or "meal_types" in row)
                        and row.get("city") == request.destination_city and not {start, end} <= closed)
            bucket = "food" if "meal_types" in row else "places"
        target = buckets.setdefault(bucket, [])
        if eligible and len(target) < 6:
            target.append(row)
        else:
            excluded.append(row["id"])
    return {**proposal, "objects": [row for rows in buckets.values() for row in rows], "pruned_object_ids": excluded}


class Workflow:
    def run(self, client, registry):
        if registry.workflow_contract in {"sequential_pool", "sequential_pool_v2"}:
            from .sequential_pool import run_pool
            return run_pool(client, registry)
        if registry.workflow_contract == "sequential_temporal":
            from .sequential import run_sequential
            return run_sequential(client, registry)
        if registry.workflow_contract == "joint_decision":
            from .joint_workflow import run_joint_workflow
            return run_joint_workflow(client, registry)
        if registry.workflow_contract == "typed_decisions":
            from .typed_workflow import run_typed_workflow
            return run_typed_workflow(client, registry)
        return self.run_legacy(client, registry)

    def run_legacy(self, client, registry):
        context = public_task(registry)
        city = registry.route_evidence is not None
        stages = (
            ("analysis", []),
            ("search", [d["name"] for d in registry.definitions if d["name"].startswith("search_") or d["name"] in {"get_item", "get_reviews"}]),
            ("clarification", ["ask_user"]),
        )
        if city:
            stages = (("analysis", []), ("clarification", ["ask_user"]),
                      *((domain, DOMAIN_TOOLS[domain]) for domain in ("transport", "stay", "places", "logistics")))
        for stage, allowed in stages:
            registry.runtime.event("workflow", "stage", stage=stage)
            context[stage] = session(client, registry, "workflow", {"stage": stage, **context, "goal": STAGE_GOALS[stage]},
                                     schema=PROPOSAL_SCHEMA if city and stage in DOMAIN_TOOLS else SUMMARY_SCHEMA, allowed=allowed,
                                     stop_at_question_limit=stage == "clarification")
            if city and stage in {"transport", "stay", "places"}:
                context[stage] = shortlist(stage, context[stage], registry.request)
                registry.runtime.event("workflow", "shortlist", stage=stage, retained=[row["id"] for row in context[stage]["objects"]],
                                       pruned=context[stage]["pruned_object_ids"])
            context["revealed_preferences"] = dict(registry.revealed)
        registry.runtime.event("workflow", "stage", stage="generation")
        submission = session(client, registry, "workflow", {"stage": "generation", **context, "goal": STAGE_GOALS["generation"]}, allowed=[])
        plans = []
        for candidate in submission["plans"]:
            for attempt in range(3):
                registry.runtime.event("workflow", "stage", stage="validation", repair_attempt=attempt)
                report = registry.execute("validate_plan", {"plan_json": json.dumps(candidate)}, "workflow")
                if (report.get("exit_code") == 0 or attempt == 2 or report.get("snapshot_feasibility", {}).get("status") == "passed"
                        or (city and not registry.snapshot_policy and "exit_code" in report and conditional_issues(candidate, report))):
                    break
                registry.runtime.event("workflow", "stage", stage="repair", repair_attempt=attempt+1)
                repair = session(client, registry, "workflow", {"stage": "repair", **context, "candidate": candidate, "validation": report,
                    "instruction": "Return one corrected candidate; select replacement facts using tools if needed."})
                if not repair["plans"]:
                    break
                candidate = repair["plans"][0]
            plans.append(candidate)
        registry.runtime.event("workflow", "stage", stage="final")
        return {**submission, "plans": plans}
