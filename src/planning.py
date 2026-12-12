"""Run-local planning operations. Only the caller decides which change to make next."""
from dataclasses import dataclass, replace
from datetime import date

from .architectures.decisions import (DECISION_SCHEMAS, ID, MEALS, StayDecision, TransportDecision,
                                     array_schema, choices, nullable, object_schema, schema_issues)
from .architectures.joint_workflow import Evidence
from .architectures.sequential import FIELDS, MODE, STOP, meal_bounds
from .contracts import jsonable
from .evaluator_v2 import EvaluatorV2
from .intent_adapter import bind, content_schema
from .runtime import LimitExceeded
from .temporal import PlanningIntent, Stop, TemporalScheduler
from .transport_coverage import cover

_MEAL = object_schema(kind=choices("meal"), **FIELDS, offer_id=ID, meal_type=choices(*MEALS),
                      booking_id=nullable(ID))
_PROGRAM = content_schema(object_schema(
    stops=array_schema({"anyOf": [*STOP["anyOf"], _MEAL]}, 40), return_mode=MODE))
_REF = object_schema(version=ID)
TOOLS = {
    "set_transport": ("Fork parent (initially root). Replace both tickets using seen IDs.",
                      object_schema(parent=ID, transport=DECISION_SCHEMAS["transport"])),
    "set_stay": ("Fork parent (initially root). Replace lodging by seen offer and room count.",
                 object_schema(parent=ID, stay=DECISION_SCHEMAS["stay"])),
    "set_program": ("Fork parent (initially root). Replace the entire ordered list including meals. "
                    "mode is incoming, return_mode is the last leg. Use seen offers, local YYYY-MM-DD.",
                    object_schema(parent=ID, program=_PROGRAM)),
    "read_state": ("Read one immutable version and its latest schedule or diagnostic.", _REF),
    "schedule_state": ("Compute only supplied decisions. Complete schedules submit every compiled plan "
                       "to independent review and permanently retain it in the run pool.",
                       object_schema(version=ID, scope=choices("partial", "complete"))),
    "review_candidate": ("Read independent strict and snapshot checks for a compiled version.", _REF),
    "inspect_pool": ("Read public objectives and selection on the entire current pool.", object_schema()),
    "extend_transport": ("Request bounded additional return pages. Each underlying search also counts.",
                         object_schema()),
    "finish_search": ("Freeze all submitted candidates and end search.", object_schema()),
}


INTENT_TOOLS = dict(TOOLS, submit_intent=(
    "Fork one parent. Null inherits. Compute requested scope immediately.",
    object_schema(parent=ID, transport=nullable(DECISION_SCHEMAS["transport"]),
                  stay=nullable(DECISION_SCHEMAS["stay"]), program=nullable(_PROGRAM),
                  scope=choices("none", "partial", "complete"))))


@dataclass(frozen=True)
class Draft:
    transport: TransportDecision | None = None
    stay: StayDecision | None = None
    stops: tuple[Stop, ...] = ()
    return_mode: str | None = None

    def intent(self):
        if not self.transport:
            raise ValueError("missing_transport")
        return PlanningIntent(self.transport, self.stay, self.stops, self.return_mode)


class PlanningSession:
    def handles(self, name):
        return name in self.tools

    def __init__(self, registry):
        self.registry = registry
        self.runtime = registry.runtime
        self.tools = INTENT_TOOLS if getattr(self.runtime, "intent_submission", False) else TOOLS
        self.facts = Evidence(registry)
        self.cursor = 0
        self.scheduler = TemporalScheduler(registry, shift_checkout=True)
        self.evaluator = EvaluatorV2(registry.catalogs, registry.request, registry.route_evidence)
        self.versions = {"root": Draft()}
        self.states = {}
        self.pool = {}
        self.history = []
        self.finished = False

    def execute(self, name, args, actor):
        if self.finished:
            raise ValueError("search_finished")
        errors = schema_issues(name, args, self.tools[name][1])
        if errors:
            prefix = "schema_error: " if name == "submit_intent" else ""
            raise ValueError(f"{prefix}{errors[0].field}: {errors[0].expected}")
        self.facts.collect(self.runtime.events[self.cursor:])
        self.cursor = len(self.runtime.events)
        if name == "extend_transport":
            report = cover(self.registry, self.facts, meal_bounds(self.registry), revisit=True)
            self.cursor = len(self.runtime.events)
            ids = dict.fromkeys(i for page in report["searches"] for i in page["ids"])
            return dict(coverage=report, offers=[self.facts.offers["transport"][i] for i in ids])
        if name in ("inspect_pool", "finish_search"):
            self.count("pool_selections")
            selection = self.evaluator.select(list(self.pool.values()), self.registry.public_profile,
                                              self.registry.alternative_limit)
            self.finished = name == "finish_search"
            return dict(finished=self.finished, versions=list(self.pool), selected=selection["selected"],
                        rejected=selection["rejected"], checks=[self.summary(x) for x in selection["checks"]])
        version = args.get("parent", args.get("version"))
        if version not in self.versions:
            raise ValueError("unknown_version")
        draft = self.versions[version]
        if name == "submit_intent":
            published = self.edit(name, args, actor, draft)
            ref = published["version"]
            if args["scope"] == "none":
                return dict(published, status="published")
            child = self.versions[ref]
            complete = args["scope"] == "complete"
            missing = []
            if not child.transport:
                missing.append("transport")
            if not child.stay and (complete or child.stops):
                missing.append("stay")
            if complete and not child.stops:
                missing.append("program")
            if missing:
                state = dict(status="insufficient_state", pending=missing, events=[], route_ids=[],
                             diagnostic=dict(code="missing_parts", required=missing))
                self.states[ref] = state
                return {**published, **state}
            return {**published, **self.schedule(ref, child, complete)}
        if name.startswith("set_"):
            return self.edit(name, args, actor, draft)
        if name == "schedule_state":
            return self.schedule(version, draft, args["scope"] == "complete")
        if name == "review_candidate":
            if version not in self.pool:
                raise ValueError("no_compiled_candidate")
            return self.review(version)
        self.count("state_reads")
        return dict(version=version, content=jsonable(draft), schedule=self.states.get(version))

    def count(self, name):
        self.runtime.counts[name] = self.runtime.counts.get(name, 0) + 1

    def edit(self, name, args, actor, draft):
        changes = [part for part in ("transport", "stay", "program") if args.get(part) is not None]
        if not changes:
            raise ValueError("no_changes")
        self.runtime.planning_attempt("internal_candidates", len(changes))
        if self.tools is INTENT_TOOLS:
            self.runtime.counts["content_attempts"] = self.runtime.counts.get("content_attempts", 0) + len(changes)
        version = f"v{self.registry.request_version}.{self.runtime.counts['internal_candidates']}"
        refs = {}

        def seen(kind, ref, booking=None):
            card = self.facts.offers[kind].get(ref)
            if not card:
                raise ValueError(f"unseen_{kind}: {ref}")
            if booking and not any(x["id"] == booking for x in card.get("booking_confirmations", ())):
                raise ValueError("unseen_booking")
            refs[ref] = card["evidence_seq"]

        child = draft
        if "transport" in changes:
            ticket = TransportDecision(**args["transport"])
            seen("transport", ticket.outbound_id)
            seen("transport", ticket.return_id)
            if name == "submit_intent":
                for direction, ref in (("outbound", ticket.outbound_id), ("return", ticket.return_id)):
                    if self.facts.offers["transport"][ref]["direction"] != direction:
                        raise ValueError(f"wrong_direction: {ref}")
            child = replace(child, transport=ticket)
        if "stay" in changes:
            stay = StayDecision(**args["stay"])
            seen("stays", stay.offer_id)
            child = replace(child, stay=stay)
        if "program" in changes:
            if name == "submit_intent" and not args["program"]["stops"]:
                raise ValueError("empty_program")
            program = bind(args["program"], version)
            stops = []
            for item in program["stops"]:
                if "offer_id" in item:
                    seen("food" if item["kind"] == "meal" else "places", item["offer_id"], item["booking_id"])
                day = date.fromisoformat(item["day"])
                req = self.registry.request
                if day.isoformat() != item["day"] or not req.start_date <= day <= req.end_date:
                    raise ValueError("invalid_local_day")
                stops.append(Stop(**{**item, "day": day}))
            child = replace(child, stops=tuple(stops), return_mode=program["return_mode"])
        entry = dict(version=version, author=actor, operation=name, change=jsonable(args), sources=refs,
                     content=jsonable(child), public=jsonable(self.registry.public_profile))
        self.runtime.event(actor, "state_published", **entry)
        self.versions[version] = child
        self.history.append(entry)
        self.count("state_publications")
        if self.tools is INTENT_TOOLS:
            for part in changes:
                self.count("published_" + part)
        return dict(version=version, parent=args["parent"], sources=refs)

    @staticmethod
    def summary(check):
        return {k: check[k] for k in ("strict", "snapshot", "status", "cost", "walking", "objectives",
                                      "public_rank") if k in check}

    def review(self, version):
        self.count("candidate_checks")
        check = self.evaluator.review(self.pool[version], self.registry.public_profile)
        self.runtime.event("planning", "candidate_review", version=version, check=check)
        return dict(**self.summary(check), conditions=sorted({i["code"] for i in check.get("conditions", [])}),
                    violations=check.get("snapshot_check", {}).get("violations", [])[:3])

    def schedule(self, version, draft, complete):
        previous = self.states.get(version)
        if version in self.pool or (not complete and previous and previous["status"] == "partial_scheduled"):
            self.count("state_reuses")
            return previous
        state = self.scheduler.schedule(draft.intent(), complete=complete)
        self.runtime.event("planning", "state_calculated", version=version, complete=complete, state=state)
        if state.status == "resource_limit":
            raise LimitExceeded(str(state.diagnostic.observed))
        result = dict(version=version, status=state.status, diagnostic=jsonable(state.diagnostic),
                      remaining_minor=state.remaining_minor, walking_minutes=state.walking_minutes,
                      pending=[i.code for i in state.pending], route_ids=list(state.route_ids),
                      events=jsonable(state.events))
        self.states[version] = result
        if state.candidate:
            self.pool[version] = state.candidate.payload
            self.count("candidate_publications")
            return dict(result, review=self.review(version))
        return result
