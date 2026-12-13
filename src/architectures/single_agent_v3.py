"""Single-agent v3 presentation and admission policy for the common tool loop."""
from datetime import timedelta

from . import single_agent_v2 as base
from ..planning_memory import coverage, fact_table, search_history, version_view


def definitions(registry):
    tools = base.definitions(registry)
    for tool in tools:
        if tool["name"].startswith("search_"):
            description = tool["description"].split(" Model page size")[0]
            description = description.replace("Search saved facts; ordinary filters match exact values. ", "")
            if tool["name"] == "search_transport":
                description = (description.split(" Search each direction")[0] +
                               " Local HH:MM bounds inclusive. Modes train/bus. Seat class, inventory, "
                               "refundability and baggage inclusion unknown.")
            tool["description"] = description.replace("in selected_stay", "in set_stay")
    return tools


class Progress:
    tools = staticmethod(definitions)
    prompt = "single_agent_v3.txt"

    @staticmethod
    def memory(registry):
        data = base.memory(registry)
        session = registry.planning
        request = registry.request
        days = [(request.start_date + timedelta(days=i)).isoformat()
                for i in range((request.end_date-request.start_date).days+1)]
        data.pop("offers_name_price_seq")
        versions = data.pop("versions_parent_change_status_issue")
        roots = version_view(session, days, request.constraints, versions)
        history = search_history(session.runtime.events)
        ticket = session.versions[next(reversed(session.versions))].transport if session.flat else None
        return dict(**data, days=days, facts=fact_table(session.facts.offers, days), searches=history,
                    coverage=coverage(request, session.facts.offers, history, ticket.return_id if ticket else None),
                    versions=versions, independent_root_children_not_merged=roots)

    @staticmethod
    def view(rt, name, result):
        if name.startswith("search_") and "items" in result:
            # The next memory includes all rows and flags, keyed by result seq.
            return dict(search_seq=rt.events[-1]["seq"], **{k: result[k] for k in
                        ("diagnostic", "filter_guidance", "index", "arrival_gaps") if k in result})
        if name == "get_item" and "id" in result:
            return dict(detail=result)
        if name == "read_state" and result.get("schedule"):
            schedule = result["schedule"]
            # Keep each route identifier once, in the event that uses it.
            if [e["route_id"] for e in schedule["events"] if e["route_id"]] == schedule["route_ids"]:
                schedule = {k: v for k, v in schedule.items() if k != "route_ids"}
            return dict(result, schedule=schedule)
        if name == "schedule_state" and result.get("events"):
            # Full evidence remains addressable by version via read_state.
            events = [[e["kind"], e["activity_index"], e["start_at"], e["duration_minutes"], e["mode"]]
                      for e in result["events"]]
            return {**{k: v for k, v in result.items() if k not in {"events", "route_ids"}},
                    "event_columns": ["kind", "activity_index", "start", "minutes", "mode"],
                    "events": events, "route_ids_via_read_state": result["version"]}
        return result

    @staticmethod
    def reject(rt, calls, parent):
        left = rt.limits.tools - rt.counts["tool_attempts"]
        # cover(revisit=True) issues at most two nested searches.
        upper = sum(3 if c["name"] == "extend_transport" else 1 for c in calls)
        if upper <= left:
            return None
        rt.attempt_tool()
        rt.counts["invalid_tool_attempts"] += 1
        rt.counts["batch_rejected_calls"] = rt.counts.get("batch_rejected_calls", 0) + len(calls)
        result = dict(error="batch_over_budget", requested=len(calls), maximum_attempts=upper,
                      executed=0, charged_attempts=1, tools_left=left-1,
                      guidance="Reduce batch or finish_search. Nothing executed.")
        rt.event(base.ACTOR, "batch_rejected", parent_id=parent, result=result,
                 call_ids=[c["call_id"] for c in calls])
        return [*calls, *(dict(type="function_call_output", call_id=c["call_id"], output=base.encode(result))
                          for c in calls)]


def run(client, registry):
    return base.run(client, registry, progress=Progress)
