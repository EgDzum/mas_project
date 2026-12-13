"""One autonomous conversation with optional multi-part submissions."""
from . import single_agent_v2 as base
from . import single_agent_v3 as prior
from .decisions import scoped_tools
from ..planning_memory import compact_history, checkout_risk
from .. import event_contract as flat
from ..contracts import digest
from ..event_contract import available_tools, unread_details, PACE


def definitions(registry):
    tools = prior.definitions(registry)
    tools.extend(t for t in registry.definitions if t["name"] in ("submit_intent", "edit_program"))
    for tool in tools:
        if tool["name"] == "ask_user":
            tool["description"] = "Ask one useful preference topic. Never repeat an answered topic."
        if tool["name"].startswith("set_"):
            tool["description"] = "Replace this part in a child of parent."
    return tools


class Progress(prior.Progress):
    prompt = "single_agent_v4.txt"
    tools = staticmethod(definitions)

    @staticmethod
    def options(registry):
        session = registry.planning
        options = session.portfolio(session.pool)
        if options["trips"]:
            return options
        ref = next(reversed(session.versions))
        visits = [s for s in session.versions[ref].stops if s.kind == "visit"]
        if len(visits) >= 2:
            options["draft_visit_minutes"] = {
                day.isoformat(): sum(s.minutes for s in visits if s.day == day)
                for day in sorted({s.day for s in visits})}
            if registry.public_profile.pace:
                options["draft_pace_targets"] = registry.public_profile.pace
            elif not registry.runtime.counts["questions"]:
                options["question_pairs"]["pace"] = [ref]
        return options

    @staticmethod
    def turn_tools(registry, tools):
        planning = registry.planning
        if planning.flat:
            versions = list(planning.versions)[1:]
            routes = any(s.get("route_ids") for s in planning.states.values()) or any(
                e["kind"] == "tool_result" and e["name"] in ("get_route", "compare_routes")
                and "route_id" in str(e["result"]) for e in registry.runtime.events)
            tools = available_tools(tools, versions, planning.pool, routes,
                                    known=any(planning.facts.offers.values()))
            tools = unread_details(tools, (ref for cards in planning.facts.offers.values() for ref in cards),
                                   registry.read_ids(base.ACTOR))
            if registry.runtime.counts["questions"] >= registry.runtime.limits.questions:
                tools = [t for t in tools if t["name"] != "ask_user"]
            allowed = []
            if flat.flash(registry.runtime):
                tools = flat.design_tools(tools, planning)
                options = Progress.options(registry)
                if "draft_pace_targets" in options:
                    # The exact program, stored issue and pace are already projected.
                    tools = [t for t in tools if t["name"] not in ("read_state", "get_item")]
                elif "draft_visit_minutes" in options and options["question_pairs"]:
                    tools = [t for t in tools if t["name"] in
                             {"ask_user", "submit_intent", "edit_program", "schedule_state", "finish_search"}]
                tools = flat.preference_tools(tools, options)
                if not flat.adaptation_window(registry.runtime):
                    tools = [t for t in tools if t["name"] != "ask_user"]
                if options["trips"] and (options["question_pairs"] or registry.revealed):
                    # Only spend the next turn on comparisons, edits or closure.
                    recent = next((e.get("name") == "ask_user" for e in reversed(registry.runtime.events)
                                   if e["kind"] in {"tool_result", "tool_rejected"}), False)
                    if recent or (options["question_pairs"] and not registry.revealed):
                        tools = [t for t in tools if t["name"] in
                                 {"ask_user", "submit_intent", "edit_program", "finish_search"}]
                # Reports are already in memory. A changed answer or pool
                # makes a new public selection available immediately.
                hidden = set()
                if planning.pool and all(v in options["trips"] or
                                         (v, registry.request_version, digest(registry.public_profile))
                                         in planning.review_cache for v in planning.pool):
                    hidden.add("review_candidate")
                if Progress.selection(registry) is not None:
                    hidden.add("inspect_pool")
                if planning.pool:
                    # An opened draft is immutable. Keep its stops in the comparison.
                    opened = Progress.opened(registry)
                    allowed = [v for v in versions if v not in opened]
                    if not allowed:
                        hidden.add("read_state")
                pinned = Progress.pinned_read(registry)
                if pinned and not planning.pool:
                    # Keep the last read visible until another read or edit.
                    # Restrict only read_state. Other tools still address all versions.
                    allowed = [v for v in versions if v != pinned["version"]]
                    if not allowed:
                        hidden.add("read_state")
                tools = [t for t in tools if t["name"] not in hidden]
            scoped = scoped_tools(tools, parents=list(planning.versions), versions=versions,
                                  reviewable=list(planning.pool))
            if allowed:
                scoped = [scoped_tools([t], versions=allowed)[0] if t["name"] == "read_state" else t
                          for t in scoped]
            return scoped
        return scoped_tools(tools, parents=list(planning.versions), versions=list(planning.versions),
                            reviewable=list(planning.pool))

    @staticmethod
    def opened(registry):
        session = registry.planning
        seen = {e["result"].get("version") for e in registry.runtime.events
                if e["kind"] == "tool_result" and e["name"] == "read_state"}
        return {v: [[s.day, s.kind, s.offer_id, s.meal_type, s.minutes, s.mode, s.booking_id]
                    for s in draft.stops] for v, draft in session.versions.items() if v in seen}

    @staticmethod
    def pinned_read(registry):
        for event in reversed(registry.runtime.events):
            if event["kind"] == "state_published":
                break
            if event["kind"] == "tool_result" and event["name"] == "read_state":
                result = event["result"]
                if "content" in result and result["schedule"] == registry.planning.states.get(result["version"]):
                    return flat.compact_read(prior.Progress.view(registry.runtime, "read_state", result))
                break
        return None

    @staticmethod
    def selection(registry):
        session = registry.planning
        key = (tuple(session.pool), registry.request_version, digest(registry.public_profile),
               registry.alternative_limit)
        if session.last_selection and session.last_selection[0] == key:
            return session.last_selection[1]
        return None

    @staticmethod
    def memory(registry):
        data = prior.Progress.memory(registry)
        compact_history(data)
        # A failed edit never becomes a new parent. Count different malformed
        # serializations of the same operation as a single recovery episode.
        failures = []
        for event in reversed(registry.runtime.events):
            if event["kind"] == "state_published":
                break
            if event["kind"] == "tool_rejected" and event["name"] == "submit_intent":
                failures.append(event["result"])
        if failures:
            data["edit_feedback"] = dict(failed_since_last_save=len(failures),
                                         last=failures[0].get("code") or failures[0].get("error"),
                                         path=failures[0].get("path"), new_parent="root")
            if registry.planning.flat:
                data["edit_feedback"].pop("new_parent")
                data["edit_feedback"]["reuse"] = failures[0].get("existing_version") or (
                    "Keep the original valid parent. Fix only the rejected fields.")
            if len(failures) >= 2:
                data["edit_feedback"]["alternative"] = (
                    "Save just one part via set_transport, set_stay or set_program. "
                    "Read its returned version before editing or scheduling it.")
        reads = {}
        for event in registry.runtime.events:
            if event["kind"] == "detail_read" and event["request_version"] == registry.request_version:
                reads[event["offer"]] = [event["first"], event["last"], event["reads"],
                                         event["result_hash"][:12], event["new_facts"]]
        if reads:
            data["details"] = dict(request_version=registry.request_version,
                                   columns=["first", "last", "reads", "sha256_prefix", "new_facts"], rows=reads)
        for version in data["versions"].values():
            change = version["change"]
            if isinstance(change, dict) and "program" in change:
                program = change["program"]
                change["program"] = [[s["day"], s["kind"], s.get("offer_id"), s.get("meal_type"),
                                      s["minutes"], s["mode"]] for s in program["stops"]] + [program["return_mode"]]
        if registry.planning.flat:
            if not registry.planning.pool:
                session = registry.planning
                latest = session.versions[next(reversed(session.versions))]
                if latest.stay:
                    data["checkout"] = checkout_risk(registry.request, session.facts.offers, latest.stay)
                data["focus"] = PACE + (
                    " If enough facts are present, submit_intent with scope complete now. "
                    "After a conflict use edit_program on that version, not a fresh search.")
            for ref in list(data["versions"])[:-2]:
                row = data["versions"][ref]
                data["versions"][ref] = {k: row[k] for k in ("parent", "status", "issue", "missing")}
            data["inspect_older_versions"] = "read_state"
            # Retain all observed offers and coverage. Old pagination requests
            # are audit data once their results are in the fact table.
            rows = data["searches"]["rows"]
            if len(rows) > 5:
                data["searches"]["earlier_pages"] = len(rows)-5
                data["searches"]["rows"] = rows[-5:]
            if reads:
                data["details"] = {ref: row[2] for ref, row in reads.items()}
            for ref, row in data["versions"].items():
                state = registry.planning.states.get(ref, {})
                if state.get("comfort") and (ref in registry.planning.pool or ref == next(reversed(data["versions"]))):
                    row["comfort"] = state["comfort"]
                if state.get("diagnostic"):
                    row["conflict"] = state["diagnostic"]
            if registry.planning.pool:
                data["focus"] = ("Checked trips are retained automatically. Compare walking minutes, "
                                 "cost and interests with public preferences and answers. Improve a "
                                 "specific tradeoff, clarify genuine uncertainty or finish_search. "
                                 "No need to recheck unchanged plans.")
                for event in registry.runtime.events:
                    if event["kind"] == "candidate_review" and event["version"] in registry.planning.pool:
                        check = event["check"]
                        data["versions"][event["version"]]["walking_minutes"] = check.get("walking")
        if flat.flash(registry.runtime):
            session = registry.planning
            data["versions"] = {ref: [row.get("parent"), row.get("status"), row.get("issue")]
                                for ref, row in data["versions"].items()}
            data.pop("independent_root_children_not_merged", None)
            if session.history:
                data["working_copy"] = flat.working_copy(session)
                pinned = Progress.pinned_read(registry)
                # The immediate next turn already receives this observation.
                for event in reversed(registry.runtime.events) if pinned else ():
                    if event["kind"] == "llm_request":
                        data["open_state"] = pinned
                        break
                    if event["kind"] == "tool_result" and event["name"] == "read_state":
                        break
                data["portfolio"] = Progress.options(registry)
                if data["portfolio"]["trips"]:
                    data["opened_programs"] = Progress.opened(registry)
                    data["focus"] = flat.EXPLORE + " Ask a question_pairs topic to decide between actual rivals, then adapt."
                data["checked"] = {}
                for ref in session.pool:
                    if ref in data["portfolio"]["trips"]:
                        continue
                    key = (ref, registry.request_version, digest(registry.public_profile))
                    review = session.review_cache.get(key, {})
                    data["checked"][ref] = dict(session.summary(review), comfort=session.states[ref].get("comfort"),
                                                violations=review.get("snapshot_check", {}).get("violations", [])[:3])
                selection = Progress.selection(registry)
                if selection is not None:
                    data["selection"] = {k: selection[k] for k in ("selected", "rejected")}
            if not session.pool:
                data["focus"] = flat.DRAFT_GUIDE
                if registry.public_profile.pace:
                    data["focus"] += (" Compare draft_visit_minutes and draft_pace_targets on EACH day. "
                                      "Try a complete sibling fitting both days with shorter or fewer visits. "
                                      "Repair the saved conflict in that same submission.")
        return data

    @staticmethod
    def view(rt, name, result):
        if name == "get_item" and "id" in result:
            read = rt.events[-1]
            response = dict(id=result["id"], already_read=read["reads"] > 1, new_facts=read["new_facts"],
                            first=read["first"], last=read["last"])
            if read["new_facts"] or read["view"] == "full":
                response["detail"] = result
            else:
                response["unchanged"] = True
            return response
        if name in ("submit_intent", "edit_program"):
            if "error" in result:
                return dict(result, issue=result.get("message", "").split(":")[0])
            return prior.Progress.view(rt, "schedule_state", result)
        return prior.Progress.view(rt, name, result)


def run(client, registry):
    return base.run(client, registry, progress=Progress)
