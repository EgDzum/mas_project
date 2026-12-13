"""Addressed delegation for the Helsinki planning_v1 contract."""
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from copy import copy
from dataclasses import replace
from datetime import timedelta
import json
from pathlib import Path
import sys
from types import SimpleNamespace

from .common import PROMPTS, ROUTING_SCHEMAS, _call_tool
from .decisions import ArgumentIssue, ID, array_schema, choices, object_schema, require_shape, scoped_tools
from .board_view import board_view
from .mas import SPECIALISTS
from .mas_budget import Assignment, LIMITS, RESERVE, coordinator_guard
from .single_agent_v2 import encode, remaining
from .single_agent_v4 import Progress
from ..contracts import digest, jsonable, read_json, strict_json
from .. import event_contract as flat
from ..checks.snapshot_feasibility import PILOT
from ..planning_memory import fact_table
from ..runtime import AssignmentReserve, LimitExceeded

DOMAINS = {"transport": {"transport"}, "stay": {"stays"}, "places": {"places", "food"}}
ACCESS = {
    "coordinator": {"ask_user", "inspect_pool", "finish_search"},
    "transport": {"search_transport", "extend_transport", "get_item"},
    "stay": {"search_stays", "get_item", "get_reviews"},
    "places": {"search_places", "search_food", "get_item", "get_reviews"},
    "logistics": {"submit_intent", "edit_program", "schedule_state", "read_state", *ROUTING_SCHEMAS},
    "verification": {"review_candidate", "read_state", "get_item", "get_route_details",
                     "calculate_transport_fare"},
}
TEXT = {"type": "string", "minLength": 1, "maxLength": 800}


def prompt(role, version="simple_mas_v1"):
    root = (PROMPTS if PROMPTS.exists() else Path(sys.prefix)/"prompts")/"simple_mas_v1"
    text = (root/"common.txt").read_text(encoding="utf-8") + "\n" + (root/f"{role}.txt").read_text(encoding="utf-8")
    if version == "simple_mas_v2":
        name = "coordinator_limits" if role == "coordinator" else "specialist_limits"
        text += "\n" + (root/f"{name}.txt").read_text(encoding="utf-8")
    return text


SPECIALIZATION = {
    "places": ("Propose small ordered blocks of actual visits and meals with dates, durations and incoming "
               "modes from your own offer_ids. Prefer one practical block for each required day. "
               "blocks=[] only if blocked. No hotel operations. " + flat.GUIDE),
    "logistics": ("Use the proposed blocks as editable suggestions. Submit one complete trip first, "
                  "then publish for verification. Repair specific positions with edit_program. "
                  "Use only destination-city points for urban routing. Board IDs are never plan versions."),
    "coordinator": ("Request ONE complete version first. Delegate its verification promptly. "
                    "Ask for alternatives only after establishing feasibility. Pass the Places blocks to Logistics."),
    "transport": "Identify compatible pairs and usable activity windows. Check return coverage before publishing.",
    "stay": "Explain which lodging works with walking, arrival and checkout. Do not publish placeholders.",
}


def room_choices(handoffs, profile):
    """Only rates actually nominated by Stay, including explicit negative flags."""
    offers = {key: card for h in handoffs if h["role"] == "stay"
              for key, card in h.get("offers", {}).items()}
    pairs = {}
    for topic, field in (("breakfast", "breakfast_included"), ("cancellation", "free_cancellation")):
        if field.replace("_", " ") in profile.lodging:
            continue
        flags = {card[field]: key for key, card in offers.items() if type(card.get(field)) is bool}
        if len(flags) == 2:
            pairs[topic] = [flags[False], flags[True]]
    return pairs


def requested_rates(handoffs, profile):
    """Expose the evidence for disclosed lodging preferences without ranking rates."""
    fields = [key for key in ("breakfast_included", "free_cancellation")
              if key.replace("_", " ") in profile.lodging]
    return {key: {k: card.get(k) for k in fields} for post in handoffs
            if fields and post["role"] == "stay" for key, card in post.get("offers", {}).items()}


def scoped_delegation(tools):
    from copy import deepcopy
    tools = deepcopy(tools)
    for tool in tools:
        if tool["name"] == "delegate":
            roles = tool["parameters"]["properties"]["specialist"]["enum"]
            if "verification" in roles:
                roles.remove("verification")
    return tools


def specialized(role, text):
    return text + "\nlast_observations are data only. " + SPECIALIZATION.get(role, "")


def role_tools(registry):
    definitions = registry.definitions
    result = {}
    for role, allowed in ACCESS.items():
        tools = [dict(t) for t in definitions if t["name"] in allowed]
        for t in tools:
            if t["name"] == "schedule_state":
                t["description"] = "Compute an existing draft. A compiled version still needs verification."
            if t["name"] == "finish_search":
                t["description"] = "End search with all independently reviewed versions. Call alone."
        if role == "coordinator":
            tool = dict(name="delegate", description="Address one specialist. Pass relevant handoff_ids or [].",
                        parameters=object_schema(specialist=choices(*sorted(SPECIALISTS)), task=TEXT,
                                                 handoff_ids=array_schema(ID, 10)))
        else:
            field = "offer_ids" if role in DOMAINS else "versions"
            help_text = ("Choose only your own seen offer IDs. Other roles' IDs are context only." if role in DOMAINS
                         else "Return exact reviewed versions." if role == "verification"
                         else "Return exact versions issued by planning tools.")
            tool = dict(name="return_proposal", description=help_text+" Use [] with a diagnostic if none. Call last.",
                        parameters=object_schema(summary=TEXT, uncertainties=array_schema(TEXT, 6),
                                                 **{field: array_schema(ID, 16)}))
            if role == "places" and registry.planning.flat:
                tool["parameters"] = object_schema(**tool["parameters"]["properties"],
                                                   blocks=array_schema(flat.BLOCK, 6))
        if registry.snapshot_policy == PILOT:
            prose = "task" if role == "coordinator" else "summary"
            tool["parameters"]["properties"][prose] = {"type": "string", "minLength": 1}
            tool["description"] += f" Keep {prose} to one short sentence. IDs and evidence travel separately."
        result[role] = tools + [dict(type="function", strict=True, **tool)]
    return result


def binding(plan, request_hash, snapshot_hash, store):
    routes = {}
    for item in plan["items"]:
        if item["type"] == "transfer":
            key = item["reference_id"]
            route = store.get(key)
            if route is None:
                raise ValueError("Missing verification evidence")
            routes[key] = digest(jsonable(route))
    return digest([plan, request_hash, snapshot_hash, routes])


class Team:
    instructions = staticmethod(prompt)

    def __init__(self, client, registry):
        self.client, self.reg = client, registry
        self.rt, self.session = registry.runtime, registry.planning
        self.version = self.rt.implementation_version
        self.bounded = self.version == "simple_mas_v2"
        self.reads = {role: {} for role in ACCESS}
        self.tools = role_tools(registry)
        self.handoffs = {}
        self.cards = {r: {} for r in DOMAINS}
        self.versions = set()
        self.provenance = {}
        self.receipts = {}
        self.delegations = Counter()
        self.history = {role: [] for role in ACCESS}
        self.routes = set()
        self.request_hash = digest(registry.request)
        self.snapshot_hash = digest(registry.catalogs)
        self.store = registry.route_evidence.store
        self.days = [(registry.request.start_date+timedelta(days=i)).isoformat()
                     for i in range(registry.request.nights+1)]

    def pool(self):
        return {v: self.session.pool[v] for v in self.receipts}

    def selection(self, finish):
        if finish:
            missing = SPECIALISTS - {p["role"] for p in self.handoffs.values()}
            if missing:
                raise ValueError("Missing proposals: " + ", ".join(sorted(missing)))
        pool = self.pool()
        self.session.count("pool_selections")
        selected = self.session.evaluator.select(list(pool.values()), self.reg.public_profile,
                                                 self.reg.alternative_limit)
        self.session.finished = finish
        return dict(finished=finish, versions=list(pool), selected=selected["selected"],
                    rejected=selected["rejected"], checks=[self.session.summary(x) for x in selected["checks"]])

    def parallel_domains(self, jobs):
        """One immutable initial snapshot. Only independent catalog roles may participate."""
        from ..runtime import Runtime
        from .joint_workflow import Evidence
        rt, n = self.rt, len(jobs)
        if not (2 <= n <= 3 and set(jobs) <= DOMAINS.keys() and not self.handoffs):
            raise ValueError("Only independent initial domains may run together")
        rt.event("runner", "domain_wave", roles=list(jobs), allocation="equal_remaining")
        workers = {}
        # Disjoint reservations, including retries. Reconcile all workers even on failure.
        for role in jobs:
            limits = replace(rt.limits, **{
                k: (getattr(rt.limits, k)-rt.counts[k])//n
                for k in ("input_tokens", "output_tokens", "llm_attempts", "tools")},
                cost_usd=(rt.limits.cost_usd-rt.counts["cost_usd"])/n)
            child = Runtime(rt.run_id, limits=limits, pricing=rt.pricing)
            if hasattr(rt, "batch_share"):
                child.batch_share = (rt.batch_share-rt.counts["cost_usd"])/n
            child.branch_limits = rt.branch_limits
            child.started = rt.started
            child.events, child.event = rt.events, rt.event
            child.implementation_version = self.version
            worker = copy(self)
            worker.rt, worker.reg, worker.session = child, copy(self.reg), copy(self.session)
            worker.reg.runtime = worker.session.runtime = child
            worker.reg._pages = {}
            worker.reg.planning = worker.session
            worker.session.registry = worker.reg
            worker.session.facts = Evidence(worker.reg)
            worker.tool_lock = rt.lock
            workers[role] = worker

        def work(role):
            task, seq = jobs[role]
            worker = workers[role]
            budget = Assignment(role, worker.rt)
            try:
                value = worker.loop(role, task, seq, budget)
            except LimitExceeded as exc:
                if str(exc) not in {"token_reservation", "cost_reservation", "llm_attempts"}:
                    raise
                value = worker.partial(role, seq, "domain_share")
            return value, budget

        try:
            with ThreadPoolExecutor(max_workers=n) as executor:
                futures = {role: executor.submit(work, role) for role in jobs}
            return {role: future.result() for role, future in futures.items()}
        finally:
            for worker in workers.values():
                for k, v in worker.rt.counts.items():
                    if isinstance(v, bool):
                        rt.counts[k] = rt.counts.get(k, True) and v
                    elif v is None or rt.counts.get(k, 0) is None:
                        rt.counts[k] = None
                    else:
                        rt.counts[k] = rt.counts.get(k, 0) + v
            rt.check()

    def independent_delegations(self, calls, names, event):
        if (self.handoffs or not 2 <= len(calls) <= 3 or
                any(c["name"] != "delegate" for c in calls)):
            return None
        schema = next(t["parameters"] for t in self.tools["coordinator"] if t["name"] == "delegate")
        tasks = {}
        try:
            for c in calls:
                args = strict_json(c["arguments"])
                require_shape("delegate", args, schema)
                role = args["specialist"]
                if role not in DOMAINS or role in tasks or args["handoff_ids"]:
                    return None
                tasks[role] = args
        except (ValueError, KeyError, TypeError, RecursionError):
            return None
        jobs, parents = {}, {}
        def queue(name, args, parent_id):
            role = args["specialist"]
            self.rt.consume("tools")
            parents[role] = self.rt.event("coordinator", "tool_call", parent_id=parent_id, name=name, arguments=args)
            self.delegations[role] += 1
            jobs[role] = args, self.rt.event("coordinator", "delegation", specialist=role, task=args["task"],
                handoff_ids=[], parent_id=parents[role], delegation_id=f"h{len(jobs)+1}")
            return {}
        for call in calls:
            _call_tool(call, self.reg, "coordinator", names, queue, names, event["seq"])
        results = self.parallel_domains(jobs)
        outputs = list(calls)
        for i, (role, (value, budget)) in enumerate(results.items()):
            args, seq = jobs[role]
            key = f"h{i+1}"
            self.rt.event(role, "assignment_end", parent_id=seq, granted=budget.granted,
                          used=budget.used(), physical_attempts=budget.physical_attempts(), partial=value.get("partial", False))
            post = dict(handoff_id=key, role=role, task=args["task"], parents=[], **value)
            self.handoffs[key] = post
            self.rt.event(role, "specialist_result", parent_id=seq, result=post)
            self.rt.event("coordinator", "tool_result", parent_id=parents[role], name="delegate", result=post)
            self.history["coordinator"].append(brief(post))
            outputs.append(dict(type="function_call_output", call_id=calls[i]["call_id"],
                                output=encode(dict(handoff_id=key, role=role))))
        return outputs

    def delegate(self, args, parent):
        role, ids = args["specialist"], args["handoff_ids"]
        if len(set(ids)) != len(ids) or any(k not in self.handoffs for k in ids):
            raise ArgumentIssue("Unknown or duplicate handoff_id", ["handoff_ids"], allowed=list(self.handoffs))
        if flat.flash(self.rt) and role == "verification" and not any(
                v in self.session.pool and v not in self.receipts
                for k in ids if self.handoffs[k]["role"] == "logistics"
                for v in self.handoffs[k].get("versions", {})):
            raise ArgumentIssue("No new version to verify in these handoffs", ["handoff_ids"],
                                code="no_pending_review", reviewed=list(self.receipts),
                                pending=sorted(self.session.pool.keys()-self.receipts.keys()),
                                retry="Use the receipt, or address Logistics to explore another trip.")
        if self.bounded and role == "verification" and not any(
                v in self.session.pool for k in ids if self.handoffs[k]["role"] == "logistics"
                for v in self.handoffs[k].get("versions", {})):
            eligible = [k for k, h in self.handoffs.items() if h["role"] == "logistics"
                        and self.session.pool.keys() & h["versions"].keys()]
            raise ArgumentIssue("Verification requires a compiled version from Logistics", ["handoff_ids"],
                                code="missing_review_source", allowed=eligible,
                                retry="Address a Logistics result with a compiled version.")
        key = f"h{len(self.handoffs)+1}"
        self.delegations[role] += 1
        seq = self.rt.event("coordinator", "delegation", specialist=role, task=args["task"],
                            handoff_ids=ids, parent_id=parent, delegation_id=key)
        budget = Assignment(role, self.rt) if self.bounded else None
        value = self.loop(role, args, seq, budget)
        if role == "logistics" and budget:
            self.attach_versions(seq, value)
        if budget:
            self.rt.event(role, "assignment_end", parent_id=seq, granted=budget.granted,
                          used=budget.used(), physical_attempts=budget.physical_attempts(),
                          partial=value.get("partial", False))
        proposal = dict(handoff_id=key, role=role, task=args["task"], parents=ids, **value)
        self.handoffs[key] = proposal
        self.rt.event(role, "specialist_result", parent_id=seq, result=proposal)
        return proposal

    def attach_versions(self, seq, value):
        # A technical index, not an endorsement. Preserve the author's list.
        changed = list(dict.fromkeys(e["version"] for e in self.rt.events[seq:] if e["kind"] in
                      {"state_published", "state_calculated"} and e["version"] in self.versions))
        value["selected_versions"] = [] if value.get("partial") else list(value["versions"])
        value["versions"].update(self.proposal("logistics", dict(versions=changed, summary="",
                                                                 uncertainties=[]))["versions"])

    def partial(self, role, parent, reason):
        events = [e for e in self.rt.events[parent:] if e["actor"] == role] if hasattr(self, "tool_lock") else self.rt.events[parent:]
        versions = list(dict.fromkeys(e["version"] for e in events
                        if e["kind"] in {"state_published", "state_calculated", "verification_receipt"}))
        value = dict(summary="Local stop. Reassign for a selection or pass calculated versions.",
                     uncertainties=[reason])
        if role in DOMAINS:
            # Never turn the observed search pages into an LLM shortlist.
            value.update(offer_ids=[])
        else:
            known = self.versions if role == "logistics" else self.receipts
            value.update(versions=[v for v in versions if v in known])
        result = self.proposal(role, value)
        result.update(partial=True, stop_reason=reason,
                      observed_ids=list(self.cards.get(role, {})),
                      evidence_seq=[e["seq"] for e in events if e["kind"] == "tool_result"])
        self.rt.event(role, "assignment_stop", parent_id=parent, reason=reason)
        note = dict(partial=True, reason=reason, versions=versions)
        # A local quota can expire on the rejection itself. Keep this private
        # to the author until they explicitly resubmit a valid selection.
        for event in reversed(events):
            if (event["kind"] == "tool_rejected" and event["name"] == "return_proposal"
                    and event["result"].get("code") == "invalid_selection"):
                call = next((e for e in reversed(events) if e["kind"] == "tool_call"
                             and e["parent_id"] == event["parent_id"]), None)
                if call:
                    note.update(unpublished_ids=call["arguments"]["offer_ids"],
                                invalid_indices=event["result"]["invalid_indices"])
                break
        self.history[role].append(note)
        return result

    def proposal(self, role, args):
        value = dict(summary=args["summary"], uncertainties=args["uncertainties"])
        if role in DOMAINS:
            refs = args["offer_ids"]
            bad = [i for i, k in enumerate(refs) if k not in self.cards[role] or k in refs[:i]]
            if bad:
                raise ArgumentIssue("Select unique IDs only from your own search results",
                                    ["offer_ids", bad[0]], code="invalid_selection", invalid_indices=bad,
                                    invalid_ids=[refs[i] for i in bad],
                                    retry="Nothing published. Resubmit your selection from seen rows only. "
                                          "Mention other roles' evidence in summary.")
            if role == "places" and "blocks" in args:
                labels = set()
                for i, block in enumerate(args["blocks"]):
                    if block["label"] in labels:
                        raise ArgumentIssue("Duplicate block", ["blocks", i, "label"])
                    labels.add(block["label"])
                    for j, stop in enumerate(block["stops"]):
                        path = ["blocks", i, "stops", j]
                        flat.decode(stop, path)
                        key = stop["offer_id"]
                        kind = "food" if stop["kind"] == "meal" else "places"
                        if key not in refs or self.cards[role][key]["catalog"] != kind:
                            raise ArgumentIssue("Use a selected offer of this event type", [*path, "offer_id"],
                                                code="block_source", invalid_id=key)
                        if stop["day"] not in self.days:
                            raise ArgumentIssue("Use a trip date", [*path, "day"], allowed=self.days)
                        if stop["booking_id"] and not any(b["id"] == stop["booking_id"] for b in
                                self.cards[role][key].get("booking_confirmations", ())):
                            raise ArgumentIssue("Missing booking evidence", [*path, "booking_id"])
                value["blocks"] = args["blocks"]
            return dict(value, offers={k: self.cards[role][k] for k in refs})
        versions = args["versions"]
        known = self.versions if role == "logistics" else self.receipts
        for i, v in enumerate(versions):
            if v not in known or v in versions[:i]:
                raise ArgumentIssue("Unknown, duplicate or unreviewed version", ["versions", i],
                                    allowed=sorted(known))
        records = {}
        for v in versions:
            state = self.session.states.get(v, {})
            info = {k: state[k] for k in ("status", "route_ids", "diagnostic", "walking_minutes", "comfort",
                                           "remaining_minor", "pending") if k in state}
            if role == "verification":
                info["review"] = self.receipts[v]["review"]
            else:
                info["intent"] = jsonable(self.session.versions[v])
                if v in self.session.feedback:
                    info["feedback"] = self.session.feedback[v]
                info["events"] = state.get("events", [])
                info["sources"] = self.provenance[v]
            records[v] = info
        return dict(value, versions=records)

    def sources(self, version, parent, passed):
        draft = self.session.versions[version]
        refs = {s.offer_id for s in draft.stops if s.offer_id}
        if draft.transport:
            refs.update((draft.transport.outbound_id, draft.transport.return_id))
        if draft.stay:
            refs.add(draft.stay.offer_id)
        sources = {k: v for k, v in self.provenance.get(parent, {}).items() if k in refs}
        fields = ("name", "price", "source_url", "evidence_seq", "checked_at", "location_id", "from_id", "to_id")
        for proposal in passed:
            for key, card in proposal.get("offers", {}).items():
                if key in refs:
                    sources[key] = dict(handoff_id=proposal["handoff_id"],
                                        **{k: card[k] for k in fields if k in card})
        return sources

    def admit(self, role, name, args, passed):
        versions = {v for h in passed if h["role"] == "logistics" for v in h.get("versions", {})}
        offers = {k for h in passed for k in h.get("offers", {})}
        if role == "logistics":
            versions |= self.versions
        if name in ("get_item", "get_reviews"):
            if role in DOMAINS:
                offers = set(self.cards[role])
            elif role == "verification":
                offers.update(k for h in passed for v in h.get("versions", {}).values() for k in v.get("sources", {}))
            if not isinstance(args.get("id"), str) or args["id"] not in offers:
                raise ArgumentIssue("Offer not found in your search or addressed handoffs", ["id"],
                                    code="unaddressed_offer", retry="Use an offer ID from your own evidence.")
        if name in ("read_state", "schedule_state", "review_candidate") and args.get("version") not in versions:
            raise ArgumentIssue("Version not in addressed evidence", ["version"], code="unknown_version",
                                allowed=sorted(versions))
        if name in ("submit_intent", "edit_program"):
            if args["parent"] != "root" and args["parent"] not in versions:
                raise ArgumentIssue("Unknown parent", ["parent"], code="unknown_version",
                                    allowed=["root", *sorted(versions)], retry='New plan: use parent "root".')
            refs = [(["transport", key], value) for key, value in (args.get("transport") or {}).items()]
            if args.get("stay"):
                refs.append((["stay", "offer_id"], args["stay"]["offer_id"]))
            path = [] if name == "edit_program" else ["program"]
            rows = args.get("stops", (args.get("program") or {}).get("stops", []))
            refs.extend(([*path, "stops", i, "offer_id"], s["offer_id"])
                        for i, s in enumerate(rows) if s.get("offer_id"))
            invalid = [(path, ref) for path, ref in refs if ref not in offers]
            if invalid:
                raise ArgumentIssue("Missing published offers", invalid[0][0], code="unaddressed_offer",
                                    invalid_ids=sorted({ref for _, ref in invalid}),
                                    retry="Publish a conflict for missing evidence." if self.version == "blackboard_v1"
                                    else "Request the required handoffs from the coordinator.")
        if name in ("get_route", "get_route_matrix", "compare_routes"):
            points = {card.get(k) for h in passed for card in h.get("offers", {}).values()
                      for k in ("location_id", "from_id", "to_id") if card.get(k)}
            if self.session.flat:
                # The origin city's terminal belongs to intercity search only.
                points = {p for h in passed for card in h.get("offers", {}).values()
                          for p in (card.get("location_id"),
                                    card.get("to_id") if card.get("direction") == "outbound"
                                    else card.get("from_id")) if p}
            for field in ("origin", "destination"):
                refs = args.get(field+"_ids", [args.get(field+"_id")])
                if not set(refs) <= points:
                    raise ArgumentIssue("Urban routing needs destination-city points from addressed proposals",
                                        [field+"_ids" if field+"_ids" in args else field+"_id"],
                                        code="urban_point", allowed=sorted(points))
        if name in ("get_route_details", "calculate_transport_fare"):
            available = {r for v in versions for r in self.session.states.get(v, {}).get("route_ids", [])}
            if role == "logistics":
                available |= self.routes
            if not set(args.get("route_ids", [args.get("route_id")])) <= available:
                raise ValueError("Route not in addressed evidence")

    def record(self, role, name, args, result, parent, passed):
        if result.get("error"):
            return result
        if self.bounded and name == "get_item" and "id" in result:
            # Runtime's detail_read spans actors. Project only this role's own
            # reads before using the Single Agent v4 response formatter.
            event = self.rt.events[-1]
            prior = self.reads[role].get(result["id"])
            read = dict(event, reads=prior["reads"]+1 if prior else 1,
                        first=prior["first"] if prior else event["last"],
                        new_facts=not prior or prior["result_hash"] != event["result_hash"])
            self.reads[role][result["id"]] = read
            return Progress.view(SimpleNamespace(events=[read]), name, result)
        if name.startswith("search_") or name == "extend_transport":
            kind = name[7:] if name.startswith("search_") else "transport"
            if name == "extend_transport":
                cards = result["offers"]
            else:
                cards = self.reg.search_view(name, result)["items"]
            seq = self.rt.events[-1]["seq"]
            for card in cards:
                ref = card.get("offer_id") or card["id"]
                source = next(x for x in self.reg.rows[kind] if x["id"] == ref)
                self.cards[role][ref] = dict(card, catalog=kind, evidence_seq=card.get("evidence_seq", seq),
                                             source_url=source.get("source_url"), checked_at=source.get("checked_at"))
            if name.startswith("search_"):
                return dict(result, items=[x.get("offer_id") or x["id"] for x in cards])
            return dict(coverage=result["coverage"])
        if name in ("get_route", "compare_routes"):
            self.routes.update(route_ids(result))
        if name in ("submit_intent", "edit_program"):
            self.versions.add(result["version"])
            self.provenance[result["version"]] = self.sources(result["version"], args["parent"], passed)
        if name == "review_candidate":
            v = args["version"]
            plan = self.session.pool[v]
            contributors = {self.handoffs[s["handoff_id"]]["role"] for s in self.provenance[v].values()}
            if not DOMAINS.keys() <= contributors:
                raise ValueError("Missing subject evidence")
            receipt = dict(version=v, binding=binding(plan, self.request_hash, self.snapshot_hash, self.store),
                           review=result, review_seq=self.rt.events[-1]["seq"])
            self.rt.event(role, "verification_receipt", parent_id=parent, **receipt)
            self.receipts[v] = receipt
        return result

    def dispatch(self, role, name, args, parent, passed, last):
        schema = next(t["parameters"] for t in self.tools[role] if t["name"] == name)
        if name in ("delegate", "return_proposal", "submit_intent", "edit_program", "inspect_pool", "finish_search"):
            require_shape(name, args, schema)
        self.admit(role, name, args, passed)
        if name in ("delegate", "return_proposal", "inspect_pool", "finish_search"):
            self.rt.consume("tools")
            seq = self.rt.event(role, "tool_call", parent_id=parent, name=name, arguments=args)
            if name == "delegate":
                result = self.delegate(args, seq)
            elif name == "return_proposal":
                if not last:
                    raise ValueError("return_proposal must be last")
                result = self.proposal(role, args)
            else:
                if name == "finish_search" and not last:
                    raise ValueError("finish_search must be last")
                result = self.selection(name == "finish_search")
            self.rt.event(role, "tool_result", parent_id=seq, name=name, result=result)
            return result
        result = self.reg.execute(name, args, role, parent_id=parent, model_page=True)
        if result.get("error") in {"ValueError", "TypeError", "unsupported_snapshot_filters", "invalid_request"}:
            self.rt.counts["invalid_tool_attempts"] += 1
            self.rt.event(role, "tool_rejected", parent_id=parent, name=name, result=result)
        return self.record(role, name, args, result, parent, passed)

    def context(self, role, task, passed):
        request = jsonable(self.reg.request)
        request["budget_minor"] = request.pop("budget_kopecks")
        data = dict(request=request, public=self.reg.public_profile, answers=dict(self.reg.revealed),
                    policy=self.reg.snapshot_policy, maximum=self.reg.alternative_limit,
                    remaining=remaining(self.rt), task=task.get("task"), handoffs=[compact(h) for h in passed],
                    previous=self.history[role])
        if role == "coordinator":
            data.update(missing=sorted(SPECIALISTS - {p["role"] for p in self.handoffs.values()}),
                        reviewed=list(self.receipts))
            if self.bounded:
                data.update(assignment_limits=LIMITS, verification_reserve=RESERVE,
                            pending_verification=sorted(self.session.pool.keys()-self.receipts.keys()))
        elif role in DOMAINS:
            cards = self.cards[role]
            data["seen"] = fact_table({kind: {k: card for k, card in cards.items()
                                              if card["catalog"] == kind} for kind in sorted(DOMAINS[role])},
                                      self.days)
        elif role == "logistics":
            data["own_versions"] = {v: self.session.states.get(v, {}).get("status") for v in sorted(self.versions)}
            if self.session.flat and self.session.history:
                latest = self.session.history[-1]
                data["last_edit"] = {k: latest[k] for k in ("version", "feedback") if k in latest}
                if not any(latest["version"] in h.get("versions", {}) for h in passed):
                    draft = self.session.versions[latest["version"]]
                    data["last_edit"].update(transport=draft.transport, stay=draft.stay, return_mode=draft.return_mode,
                        ordered_stops=[[s.day, s.kind, s.offer_id, s.meal_type, s.minutes, s.mode, s.booking_id]
                                       for s in draft.stops])
        elif role == "verification":
            data["reviewed_here"] = [v for v in self.receipts
                                     if any(v in h.get("versions", {}) for h in passed)]
            data["reviewable"] = sorted({v for h in passed if h["role"] == "logistics"
                                         for v in h["versions"] if v in self.session.pool})
        if self.reads[role]:
            data["details"] = {k: {field: e[field] for field in ("first", "last", "reads", "new_facts")}
                               for k, e in self.reads[role].items()}
        if self.session.flat:
            if "details" in data:
                data["details"] = {ref: row["reads"] for ref, row in data["details"].items()}
            if role == "logistics" and "last_edit" in data:
                state = self.session.states.get(data["last_edit"]["version"], {})
                data["last_edit"].update(walking_minutes=state.get("walking_minutes"),
                                         conflict=state.get("diagnostic"))
            if role in ("coordinator", "logistics", "places"):
                data["focus"] = ("Compare fit to stated interests, pace, walking and budget. "
                                 "Pursue another option for a distinct benefit or a specific repair.")
        if self.version == "simple_mas_v2" and data["handoffs"]:
            # Use only the messages explicitly addressed by this coordinator.
            data["board"] = data.pop("handoffs")
            data = board_view(data)
            data["handoffs"] = data.pop("board")
            data["handoff_format"] = data.pop("board_format").replace("this board", "these handoffs")
        return data

    def loop(self, role, task, parent, budget=None):
        passed = [self.handoffs[k] for k in task.get("handoff_ids", [])]
        exchange, silent = [], False
        first_ready = False
        repeated = Counter()
        seen, stale = set(), 0
        while not self.session.finished:
            self.rt.check()
            tools = self.tools[role]
            data = self.context(role, task, passed)
            if flat.flash(self.rt) and role == "verification":
                data["reviewable"] = [v for v in data["reviewable"] if v not in self.receipts]
                data["focus"] = ("Call review_candidate once per reviewable version in ONE batch, "
                                 "then return_proposal. Reviewed versions already have receipts.")
            if budget:
                available = budget.remaining()
                if min(available.tools, available.llm_calls) <= 0:
                    return self.partial(role, parent, "assignment_limit")
                data["assignment"] = budget.context()
                if first_ready:
                    data["assignment"].update(return_only=True, reason="publish_for_verification")
                tools = [t for t in tools if t["name"] == "return_proposal" or
                         (not data["assignment"]["return_only"] and budget.permits(t["name"]))]
            names = {t["name"] for t in tools}
            if self.rt.counts["tool_attempts"] >= self.rt.limits.tools:
                raise LimitExceeded("tools")
            if self.bounded:
                visible = sorted(self.versions) if role == "logistics" else sorted({
                    v for h in passed if h["role"] == "logistics" for v in h["versions"]})
                tools = scoped_tools(tools, parents=["root", *sorted(self.versions)] if role == "logistics" else None,
                                     own_ids=list(self.cards[role]) if role in DOMAINS else None,
                                     versions=visible, reviewable=data.get("reviewable"),
                                     handoffs=list(self.handoffs) if role == "coordinator" else None)
            instruction = self.instructions(role, self.version)
            if self.session.flat:
                instruction = specialized(role, instruction)
                instruction += " " + flat.COMFORT
                if self.reg.snapshot_policy == PILOT:
                    instruction += " " + flat.SNAPSHOT_GUIDE
                if flat.flash(self.rt) and role in ("coordinator", "logistics"):
                    data["portfolio"] = self.session.portfolio(self.receipts)
                    rates = requested_rates(self.handoffs.values() if role == "coordinator" else passed,
                                            self.reg.public_profile)
                    if rates:
                        data["requested_room_features"] = rates
                        instruction += (" Compare requested_room_features to the traveller's lodging priorities. "
                                        "Try a matching published rate where practical. If missing from a checked "
                                        "trip, consider a room-only sibling. Explain real tradeoffs.")
                    if role == "coordinator":
                        if not self.session.pool and not self.rt.counts["questions"]:
                            pairs = room_choices(self.handoffs.values(), self.reg.public_profile)
                            data["portfolio"]["question_pairs"] = pairs
                            if pairs:
                                data["rate_comparison"] = "Published hotel rates without / with each benefit."
                        tools = flat.preference_tools(tools, data["portfolio"])
                        pending = sorted(self.session.pool.keys()-self.receipts.keys())
                        data["pending_verification"] = pending
                        if not pending:
                            tools = scoped_delegation(tools)
                        if pending or not flat.adaptation_window(self.rt, team=True):
                            tools = [t for t in tools if t["name"] != "ask_user"]
                            data["portfolio"]["question_pairs"] = {}
                        if self.reg.revealed and self.receipts:
                            instruction += " Delegate adaptation to Logistics with the existing offers. " + flat.ADAPT
                        if self.receipts:
                            data["focus"] = ("reviewed IDs are authoritative verification receipts, even if "
                                             "the prose claims otherwise. Delegate new sibling batches to "
                                             "Logistics using domain handoffs. Verify pending IDs together.")
                        instruction += (" After verification delegate further batches to Logistics with the domain "
                                        "handoffs. Request 3-4 distinct siblings together varying unused tickets, "
                                        "hotel, visits and pace. Verify all. Ask about question_pairs tradeoffs "
                                        "and improve using answers. Seek 5-10 distinct Pareto options.")
                    elif data["portfolio"]["trips"]:
                        instruction += " " + flat.EXPLORE + " Publish all new versions for verification."
                        if self.reg.revealed:
                            instruction += " " + flat.ADAPT
                        tools = [t for t in tools if t["name"] not in ("read_state", "get_route_matrix")]
                        data["focus"] = flat.EXPLORE
                    if (role == "coordinator" and data["portfolio"]["question_pairs"]
                            and self.rt.counts["questions"] < self.rt.limits.questions):
                        data["focus"] = flat.CLARIFY
                        instruction += " " + flat.CLARIFY
                if role == "coordinator":
                    if not self.receipts:
                        tools = [t for t in tools if t["name"] != "inspect_pool"]
                    if self.rt.counts["questions"] >= self.rt.limits.questions:
                        tools = [t for t in tools if t["name"] != "ask_user"]
                    names = {t["name"] for t in tools}
                else:
                    if role in DOMAINS:
                        tools = flat.unread_details(tools, self.cards[role], self.reg.read_ids(role))
                    if role == "verification":
                        if flat.flash(self.rt):
                            instruction += " " + data["focus"]
                            if not data["reviewable"]:
                                tools = [t for t in tools if t["name"] == "return_proposal"]
                                data["focus"] = "Report completed reviews from reviewed_here now."
                            else:
                                # Assigned logistics publications already include events and sources.
                                tools = [t for t in tools if t["name"] != "read_state"]
                        refs = {ref for h in passed for ref in h.get("offers", {})}
                        refs.update(ref for h in passed for v in h.get("versions", {}).values()
                                    for ref in v.get("sources", {}))
                        tools = flat.unread_details(tools, refs, self.reg.read_ids(role))
                    if role == "logistics":
                        data["focus"] = flat.PACE
                    routes = self.routes if role == "logistics" else set()
                    tools = flat.available_tools(tools, visible, data.get("reviewable"),
                        routes or any(self.session.states.get(v, {}).get("route_ids") for v in visible),
                        known=role not in DOMAINS or bool(self.cards[role]))
                    names = {t["name"] for t in tools}
                    if flat.flash(self.rt) and role == "logistics":
                        tools = flat.design_tools(tools, self.session)
                        names = {t["name"] for t in tools}
                        data["focus"] = flat.EXPLORE if data["portfolio"]["trips"] else flat.DRAFT_GUIDE
                        if self.session.history:
                            if len(self.versions) == 1:
                                tools = [t for t in tools if t["name"] != "read_state"]
                                names = {t["name"] for t in tools}
                            data.pop("last_edit", None)
                            data["working_copy"] = flat.working_copy(self.session)
                            if data["working_copy"]["conflict"]:
                                # A matrix or rescheduling the identical program cannot fix these constraints.
                                code = data["working_copy"]["conflict"].get("code")
                                if code in {"arrival_window", "time_lower_bound", "meal_type_unavailable",
                                            "opening_hours", "departure_window"}:
                                    tools = [t for t in tools if t["name"] in
                                             {"edit_program", "submit_intent", "return_proposal"}]
                                    names = {t["name"] for t in tools}
                                    data["focus"] = ("Repair working_copy now. Use edit_program scope complete "
                                                     "at the conflicting positions. Check meal labels, order relative "
                                                     "to checkout, opening and return windows. Preserve other days.")
                                    instruction += " " + data["focus"]
                    if first_ready:
                        data["assignment"]["work_tools"] = data["assignment"]["work_turns"] = 0
            messages = [{"role": "system", "content": instruction},
                        {"role": "user", "content": encode(data)},
                        *(flat.observations(exchange) if self.session.flat else exchange)]
            self.rt.event(role, "mas_turn", parent_id=parent, tools=sorted(names))
            protected = self.rt.protected_attempts
            if budget:
                self.rt.protected_attempts = budget.reserve.llm_attempts + int(not data["assignment"]["return_only"])
            elif self.bounded and self.session.pool.keys()-self.receipts.keys():
                self.rt.protected_attempts = RESERVE.llm_attempts - 1
            try:
                reply = self.client.generate(messages, tools, self.rt, role)
            except AssignmentReserve:
                if budget:
                    return self.partial(role, parent, "assignment_reserve")
                raise LimitExceeded("verification_reserve") from None
            finally:
                self.rt.protected_attempts = protected
            if budget:
                # Even a malformed decision uses one turn. Rejected HTTP sends
                # inside generate never reach this point as separate decisions.
                budget.calls += 1
            event = next(e for e in reversed(self.rt.events) if e["kind"] == "llm_response" and e["actor"] == role)
            calls = [c for c in reply.output if c.get("type") == "function_call"]
            if not calls:
                if budget and (silent or data["assignment"]["return_only"]):
                    return self.partial(role, parent, "missing_proposal")
                if silent:
                    raise RuntimeError("missing_tool_call")
                silent = True
                exchange = [*exchange, dict(role="user", content="Use a tool. Text cannot submit decisions.")]
                continue
            silent = False
            if (role == "coordinator" and getattr(self.rt, "parallel_domains", False)
                    and self.rt.counts["tool_attempts"] == 0):
                group = self.independent_delegations(calls, names, event)
                if group:
                    exchange = group
                    continue
            exchange = list(calls)
            reads = []
            for i, call in enumerate(calls):
                name = call["name"]
                blocked = None
                if budget and (name not in names and data["assignment"]["return_only"] or not budget.permits(name)):
                    blocked = "assignment_limit"
                if self.bounded and role == "coordinator":
                    try:
                        arguments = json.loads(call["arguments"])
                    except (TypeError, ValueError):
                        arguments = None
                    specialist = arguments.get("specialist") if isinstance(arguments, dict) else None
                    pending = bool(self.session.pool.keys()-self.receipts.keys())
                    if not coordinator_guard(self.rt, name, specialist, pending):
                        blocked = "verification_reserve"
                if blocked:
                    self.rt.event(role, "tool_deferred", parent_id=event["seq"], name=name,
                                  call_id=call["call_id"], reason=blocked)
                    exchange.append(dict(type="function_call_output", call_id=call["call_id"],
                                         output=encode(dict(error=blocked, executed=False))))
                    continue
                def invoke(tool, args, parent_id):
                    return self.dispatch(role, tool, args, parent_id, passed, i == len(calls)-1)
                # Journal pointers in search results must stay adjacent to their tool calls.
                with getattr(self, "tool_lock", self.rt.lock):
                    args, result = _call_tool(call, self.reg, role, names, invoke, names, event["seq"])
                reads.append((name, args, result))
                if self.session.flat and role == "logistics" and not self.receipts:
                    first_ready |= bool(result.get("review", {}).get("snapshot"))
                if self.session.flat and budget and (result.get("error") or result.get("no_progress")):
                    key = digest([name, result.get("code"), result.get("error"),
                                  result.get("issues") if result.get("no_progress") else args])
                    repeated[key] += 1
                    if repeated[key] >= 2:
                        result = dict(result, repeated_failure=True, action="Change the decision or return the conflict.")
                        self.rt.event(role, "repeated_failure", name=name, count=repeated[key])
                    if repeated[key] >= 3:
                        return self.partial(role, parent, "repeated_failure")
                if name == "return_proposal" and "error" not in result:
                    if role == "verification":
                        self.rt.event(role, "verification_report", parent_id=event["seq"],
                                      versions=list(result["versions"]), summary=result["summary"])
                    self.history[role].append(dict(task=task["task"], summary=result["summary"],
                                                   ids=list(result.get("offers", result.get("versions", {})))))
                    return result
                if name == "delegate" and "handoff_id" in result:
                    summary = brief(result)
                    self.history[role].append(summary)
                    result = {"handoff_id": result["handoff_id"], "role": result["role"]}
                if self.session.finished:
                    return
                if self.bounded and name in ("submit_intent", "edit_program", "schedule_state") and "version" in result:
                    result = Progress.view(self.rt, name, result)
                exchange.append(dict(type="function_call_output", call_id=call["call_id"], output=encode(result)))

            if self.session.flat:
                stale = stale + 1 if flat.stale_reads(reads, seen) else 0
                if stale:
                    self.rt.event(role, "unchanged_reads", turns=stale)
                    exchange.append(dict(role="user", content=(
                        "No new facts. Resolve a specific gap in traveller fit, report your findings "
                        "or conclude. Three unchanged read turns end this turn sequence.")))
                if stale >= 3:
                    if budget:
                        return self.partial(role, parent, "no_new_evidence")
                    return "no_new_evidence"

    def run(self):
        status, reason = "completed", "finish_search"
        try:
            if self.loop("coordinator", {}, None) == "no_new_evidence":
                reason = "no_new_evidence"
        except LimitExceeded as exc:
            status, reason = "resource_limit", str(exc)
        except Exception as exc:
            status, reason = "error", type(exc).__name__
            self.rt.counts["errors"] += 1
            self.rt.event("coordinator", "agent_error", error_type=reason)
        pool = self.pool()
        stats = usage(self.rt.events)
        communication = sum(r.get("communication_attempts", 0) for r in stats.values())
        edits = [e for e in self.session.history if e["change"]["parent"] != "root"]
        repairs = [e for e in edits if self.session.states.get(e["change"]["parent"], {}).get("diagnostic")]
        self.rt.counts.update(mas_roles=stats, delegations=sum(self.delegations.values()),
                              communication_tool_fraction=communication/max(self.rt.counts["tool_attempts"], 1),
                              version_edits=len(edits), diagnostic_edits=len(repairs),
                              repaired_children=sum(e["version"] in pool and self.receipts[e["version"]]["review"]["snapshot"]
                                                    for e in repairs),
                              redelegations=sum(self.delegations.values())-len(self.delegations),
                              verified_versions=len(pool), unverified_drafts=len(self.session.pool)-len(pool))
        if self.bounded:
            self.rt.counts.update(local_stops=sum(e["kind"] == "assignment_stop" for e in self.rt.events),
                                  deferred_calls=sum(e["kind"] == "tool_deferred" for e in self.rt.events))
        self.rt.event("coordinator", "agent_stop", status=status, reason=reason, submitted=len(pool))
        return dict(status=status, plans=list(pool.values()), explanation=reason,
                    unresolved=[] if pool and (self.session.finished or reason == "no_new_evidence") else [reason],
                    workflow_state=dict(versions=self.session.history, handoffs=self.handoffs,
                                        submitted_versions=list(pool), receipts=self.receipts,
                                        drafts=[v for v in self.session.pool if v not in pool], stop=reason))


def compact(handoff):
    """Keep immutable full evidence in the journal and send one copy of each route ID."""
    if "offers" in handoff:
        return handoff
    records = {}
    for version, record in handoff["versions"].items():
        if "events" not in record:
            records[version] = record
            continue
        columns = ["kind", "activity_index", "start_at", "duration_minutes", "mode", "route_id"]
        rows = [[e[k] for k in columns] for e in record["events"]]
        view = dict(record, event_columns=columns, events=rows)
        if [row[-1] for row in rows if row[-1]] == view.get("route_ids"):
            del view["route_ids"]
        records[version] = view
    return dict(handoff, versions=records)


def route_ids(value):
    if isinstance(value, dict):
        if isinstance(value.get("route_id"), str):
            yield value["route_id"]
        for child in value.values():
            yield from route_ids(child)
    elif isinstance(value, list):
        for child in value:
            yield from route_ids(child)


def brief(proposal):
    result = {k: proposal[k] for k in ("role", "handoff_id", "summary", "uncertainties")}
    if "selected_versions" in proposal:
        result["selected_versions"] = proposal["selected_versions"]
    if proposal.get("partial"):
        result.update(partial=True, stop_reason=proposal["stop_reason"], observed_count=len(proposal["observed_ids"]))
    if "offers" in proposal:
        result["offers"] = {k: [c["name"], (c.get("price") or {}).get("amount")]
                            for k, c in proposal["offers"].items()}
    else:
        result["versions"] = {k: {f: v[f] for f in ("status", "remaining_minor", "walking_minutes",
                                                       "diagnostic", "review") if f in v}
                              for k, v in proposal["versions"].items()}
    return result


def usage(events):
    roles = {role: Counter() for role in ACCESS}
    for event in events:
        row = roles.get(event["actor"])
        if row is None:
            continue
        if event["kind"] == "llm_request":
            row["llm_attempts"] += 1
            row["llm_calls"] += int(event["attempt"] == 1)
        if event["kind"] == "llm_response":
            if event.get("mode") == "test":  # ScriptedClient emits no HTTP events.
                row["llm_calls"] += 1
                row["llm_attempts"] += 1
            row["llm_responses"] += 1
            row["llm_seconds"] += event.get("duration") or 0
            for key in ("input_tokens", "output_tokens", "reasoning_tokens", "provider_cost_usd"):
                row[key] += (event.get("usage") or {}).get(key) or 0
        if event["kind"] == "tool_attempt":
            row["tool_attempts"] += 1
            if event["name"] in ("delegate", "return_proposal"):
                row["communication_attempts"] += 1
        if event["kind"] == "tool_call":
            row["tools"] += 1
        if event["kind"] == "tool_rejected":
            row["rejections"] += 1
        if event["kind"] == "delegation":
            roles[event["specialist"]]["assignments"] += 1
    return {role: dict(stats) for role, stats in roles.items()}


def verify_receipts(directory, manifest, store):
    """Reconstruct the verification chain from the sealed tool journal."""
    details = read_json(directory/"candidates.json")
    events = [json.loads(line) for line in (directory/"events.jsonl").read_bytes().splitlines()]
    board = manifest.get("implementation_version") == "blackboard_v1"
    by_seq = {}
    addressed, proposals, drafts, receipts = set(), {}, {}, {}
    for e in events:
        if e["seq"] != len(by_seq)+1 or e["run_id"] != manifest["run_id"]:
            raise ValueError("Invalid MAS journal")
        kind = e["kind"]
        if board and kind in {"specialist_result", "delegation"}:
            raise ValueError("Unexpected delegation on blackboard")
        if board and kind == "board_activation":
            if e["actor"] not in SPECIALISTS or e["parents"] != list(proposals):
                raise ValueError("Invalid blackboard snapshot")
            addressed = {v for h in proposals.values() if h["role"] == "logistics"
                         for v in h["versions"]} if e["actor"] == "verification" else set()
        if board and kind == "board_publication":
            proposal = e["result"]
            activation = by_seq.get(e["parent_id"], {})
            if (activation.get("kind") != "board_activation" or activation["actor"] != e["actor"]
                    or proposal["role"] != e["actor"] or proposal["parents"] != activation["parents"]
                    or (activation["parents"] != list(proposals) and not (
                        manifest.get("execution") == "parallel_low_v1" and activation.get("initial_wave")
                        and not activation["parents"] and e["actor"] in DOMAINS
                        and all(p["role"] in DOMAINS and p["role"] != e["actor"] and not p["parents"]
                                for p in proposals.values()))) or proposal["handoff_id"] != f"b{len(proposals)+1}"):
                raise ValueError("Invalid blackboard publication")
            proposals[proposal["handoff_id"]] = proposal
        if kind == "specialist_result":
            proposal = e["result"]
            delegation = by_seq.get(e["parent_id"], {})
            if (delegation.get("kind") != "delegation" or delegation["actor"] != "coordinator"
                    or delegation["specialist"] != e["actor"] or proposal["role"] != e["actor"]
                    or delegation["delegation_id"] != proposal["handoff_id"]
                    or delegation["handoff_ids"] != proposal["parents"]):
                raise ValueError("Invalid MAS handoff")
            proposals[proposal["handoff_id"]] = proposal
        if kind == "delegation":
            if e["actor"] != "coordinator" or not set(e["handoff_ids"]) <= proposals.keys():
                raise ValueError("Invalid MAS delegation")
            addressed = {v for h in e["handoff_ids"] if proposals[h]["role"] == "logistics"
                         for v in proposals[h]["versions"]} if e["specialist"] == "verification" else set()
        if kind == "state_calculated" and e["state"].get("candidate"):
            drafts[e["version"]] = e["state"]["candidate"]["payload"]
        if kind == "verification_receipt":
            result = by_seq[e["review_seq"]]
            call = by_seq[result["parent_id"]]
            attempt = by_seq[call["parent_id"]]
            response = by_seq[attempt["parent_id"]]
            v = e["version"]
            if (v not in addressed or v not in drafts or e["parent_id"] != attempt["seq"]
                    or any(x["actor"] != "verification" for x in (response, attempt, call, result, e))
                    or [x["kind"] for x in (response, attempt, call, result)] !=
                    ["llm_response", "tool_attempt", "tool_call", "tool_result"]
                    or any(x["name"] != "review_candidate" for x in (attempt, call, result))
                    or call["arguments"] != {"version": v} or result["result"] != e["review"]
                    or "error" in e["review"]
                    or not any(c.get("call_id") == attempt["call_id"] and c.get("name") == "review_candidate"
                               and json.loads(c["arguments"]) == call["arguments"] for c in response["output"])
                    or binding(drafts[v], manifest["request_hash"], manifest["snapshot_hash"], store) != e["binding"]):
                raise ValueError("Invalid MAS verification receipt")
            receipts[v] = {k: e[k] for k in ("version", "binding", "review", "review_seq")}
        by_seq[e["seq"]] = e
    state = details["versions"][-1]["workflow_state"]
    result = read_json(directory/"result.json")
    if (proposals != state["board" if board else "handoffs"] or receipts != state["receipts"]
            or list(receipts) != state["submitted_versions"]
            or [drafts[v] for v in receipts] != details["submitted_plans"]):
        raise ValueError("Unverified MAS submission")
    if (details["selection_v2"] is None or any(plan not in details["submitted_plans"]
            for plan in result["plans"] + result["snapshot_plans"])):
        raise ValueError("Unverified MAS final plan")
