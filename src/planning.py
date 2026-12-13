"""Run-local planning operations. Only the caller decides which change to make next."""
from dataclasses import dataclass, replace
from datetime import date

from .architectures.decisions import (DECISION_SCHEMAS, ID, MEALS, StayDecision, TransportDecision,
                                     ArgumentIssue, array_schema, choices, nullable, object_schema, require_shape)
from .architectures.joint_workflow import Evidence
from .architectures.sequential import FIELDS, MODE, STOP, meal_bounds
from .contracts import jsonable
from . import event_contract as flat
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
    'New trip: parent "root". Edit: exact version. Send at least one object. Other parts: null. '
    'none saves, partial checks, complete compiles. Never quote objects or null.',
    object_schema(parent=ID, transport=nullable(DECISION_SCHEMAS["transport"]),
                  stay=nullable(DECISION_SCHEMAS["stay"]), program=nullable(_PROGRAM),
                  scope=choices("none", "partial", "complete"))))

FLAT_TOOLS = dict(INTENT_TOOLS,
    set_program=(TOOLS["set_program"][0], object_schema(parent=ID, program=flat.PROGRAM)),
    submit_intent=(INTENT_TOOLS["submit_intent"][0] + " " + flat.GUIDE,
                   object_schema(parent=ID, transport=flat.optional(DECISION_SCHEMAS["transport"]),
                                 stay=flat.optional(DECISION_SCHEMAS["stay"]),
                                 program=flat.optional(flat.PROGRAM), scope=flat.SCOPE)),
    edit_program=("Fork parent. At 1-based position remove N stops then insert stops. Append at length+1. "
                  "Use [] to delete. null return_mode inherits. complete compiles.", flat.EDIT))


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
    flat = False

    def handles(self, name):
        return name in self.tools

    def __init__(self, registry):
        self.registry = registry
        self.runtime = registry.runtime
        self.tools = INTENT_TOOLS if getattr(self.runtime, "intent_submission", False) else TOOLS
        self.flat = self.tools is INTENT_TOOLS and flat.enabled(self.runtime)
        if self.flat:
            self.tools = FLAT_TOOLS
        self.identities = {}
        self.feedback = {}
        self.last_shape = None
        self.stalled = 0
        self.facts = Evidence(registry)
        self.cursor = 0
        self.scheduler = TemporalScheduler(registry, shift_checkout=True)
        self.evaluator = EvaluatorV2(registry.catalogs, registry.request, registry.route_evidence,
                                     policy=registry.snapshot_policy)
        self.versions = {"root": Draft()}
        self.states = {}
        self.pool = {}
        self.history = []
        self.finished = False
        self.review_cache = {}
        self.last_selection = None

    def execute(self, name, args, actor):
        if self.finished:
            raise ValueError("search_finished")
        require_shape(name, args, self.tools[name][1])
        self.facts.collect(self.runtime.events[self.cursor:])
        self.cursor = len(self.runtime.events)
        if name == "extend_transport":
            report = cover(self.registry, self.facts, meal_bounds(self.registry), revisit=True)
            self.cursor = len(self.runtime.events)
            ids = dict.fromkeys(i for page in report["searches"] for i in page["ids"])
            return dict(coverage=report, offers=[self.facts.offers["transport"][i] for i in ids])
        if name in ("inspect_pool", "finish_search"):
            key = (tuple(self.pool), self.registry.request_version, flat.digest(self.registry.public_profile),
                   self.registry.alternative_limit) if self.flat else None
            if self.flat and self.last_selection and self.last_selection[0] == key:
                selection = self.last_selection[1]
                self.count("selection_reuses")
            else:
                self.count("pool_selections")
                selection = self.evaluator.select(list(self.pool.values()), self.registry.public_profile,
                                                  self.registry.alternative_limit)
                if self.flat:
                    self.last_selection = key, selection
            self.finished = name == "finish_search"
            return dict(finished=self.finished, versions=list(self.pool), selected=selection["selected"],
                        rejected=selection["rejected"], checks=[self.summary(x) for x in selection["checks"]])
        version = args.get("parent", args.get("version"))
        if version not in self.versions:
            field = "parent" if "parent" in args else "version"
            raise ArgumentIssue("unknown_version", [field], code="unknown_version",
                                allowed=list(self.versions), retry='Start a new version with parent "root".'
                                if field == "parent" else "Use an existing version from state.")
        draft = self.versions[version]
        if name in ("submit_intent", "edit_program"):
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
        original = args
        if name == "edit_program":
            args = dict(args, program=flat.splice(draft, args))
        changes = [part for part in ("transport", "stay", "program") if args.get(part) is not None]
        if not changes:
            raise ArgumentIssue("no_changes", [], code="no_changes",
                                retry="Supply at least one of transport, stay, program as an object.")
        self.runtime.planning_attempt("internal_candidates", len(changes))
        if self.tools is not TOOLS:
            self.runtime.counts["content_attempts"] = self.runtime.counts.get("content_attempts", 0) + len(changes)
        version = f"v{self.registry.request_version}.{self.runtime.counts['internal_candidates']}"
        refs = {}

        def seen(kind, ref, path, booking=None):
            card = self.facts.offers[kind].get(ref)
            if not card:
                raise ArgumentIssue(f"unseen_{kind}: {ref}", path, code=f"unseen_{kind}", invalid_id=ref,
                                    retry=f"Use an observed {kind} offer ID. Location IDs are for routing.")
            if booking and not any(x["id"] == booking for x in card.get("booking_confirmations", ())):
                raise ArgumentIssue("unseen_booking", [*path[:-1], "booking_id"], code="unseen_booking",
                                    invalid_id=booking)
            refs[ref] = card["evidence_seq"]

        child = draft
        if "transport" in changes:
            ticket = TransportDecision(**args["transport"])
            seen("transport", ticket.outbound_id, ["transport", "outbound_id"])
            seen("transport", ticket.return_id, ["transport", "return_id"])
            if self.tools is not TOOLS:
                for direction, ref in (("outbound", ticket.outbound_id), ("return", ticket.return_id)):
                    if self.facts.offers["transport"][ref]["direction"] != direction:
                        raise ArgumentIssue(f"wrong_direction: {ref}", ["transport", direction + "_id"],
                                            code="wrong_direction", invalid_id=ref, expected=direction)
            child = replace(child, transport=ticket)
        if "stay" in changes:
            stay = StayDecision(**args["stay"])
            seen("stays", stay.offer_id, ["stay", "offer_id"])
            child = replace(child, stay=stay)
        if "program" in changes:
            if self.tools is not TOOLS and not args["program"]["stops"]:
                raise ArgumentIssue("empty_program", ["program", "stops"], code="empty_program")
            value = args["program"]
            if self.flat:
                value = dict(value, stops=[flat.decode(row, ["program", "stops", i], child.stay)
                                           for i, row in enumerate(value["stops"])])
            program = bind(value, version)
            stops = []
            for index, item in enumerate(program["stops"]):
                path = ["program", "stops", index]
                if "offer_id" in item:
                    seen("food" if item["kind"] == "meal" else "places", item["offer_id"],
                         [*path, "offer_id"], item["booking_id"])
                req = self.registry.request
                try:
                    day = date.fromisoformat(item["day"])
                except ValueError:
                    day = None
                if day is None or day.isoformat() != item["day"] or not req.start_date <= day <= req.end_date:
                    raise ArgumentIssue("invalid_local_day", [*path, "day"], code="invalid_local_day",
                                        expected=f"YYYY-MM-DD from {req.start_date} to {req.end_date}")
                stops.append(Stop(**{**item, "day": day}))
            child = replace(child, stops=tuple(stops), return_mode=program["return_mode"])
        feedback = {}
        if self.flat:
            signature = flat.fingerprint(child)
            if signature in self.identities:
                ref = self.identities[signature]
                self.count("duplicate_edits")
                raise ArgumentIssue("Same decisions already saved", ["parent"], code="unchanged_draft",
                                    existing_version=ref, **self.feedback.get(ref, {}),
                                    retry="Use schedule_state on that version or edit_program at a specific position.")
            if child.stops:
                issues = flat.diagnose(child.stops, self.registry.request)
                shape = tuple((x["code"], x.get("day")) for x in issues if not x.get("advisory"))
                if "program" in changes:
                    self.stalled = self.stalled+1 if shape and shape == self.last_shape else 0
                    self.last_shape = shape
                feedback = dict(length=len(child.stops), issues=issues)
                if shape and self.stalled:
                    self.count("stalled_edits")
                    feedback["no_progress"] = dict(repeats=self.stalled,
                        action="Change the indicated stops. Use real visit and meal IDs from evidence. No padding.")
                self.feedback[version] = feedback
            self.identities[signature] = version
        entry = dict(version=version, author=actor, operation=name, change=jsonable(original), sources=refs,
                     content=jsonable(child), public=jsonable(self.registry.public_profile))
        if feedback:
            entry["feedback"] = feedback
        self.runtime.event(actor, "state_published", **entry)
        self.versions[version] = child
        self.history.append(entry)
        self.count("state_publications")
        if self.tools is not TOOLS:
            for part in changes:
                self.count("published_" + part)
        return dict(version=version, parent=args["parent"], sources=refs, **feedback)

    @staticmethod
    def summary(check):
        return {k: check[k] for k in ("strict", "snapshot", "status", "cost", "walking", "objectives",
                                      "public_rank") if k in check}

    def portfolio(self, refs):
        """Compare cached public facts only. MAS callers restrict refs to receipts."""
        from .architectures.sequential_pool import contrast, sensitive_choices
        public = self.registry.public_profile
        available = {v: row for (v, rev, _), row in self.review_cache.items()
                     if rev == self.registry.request_version and row["snapshot"] and v in refs}
        ids = list(available)
        rows = [dict(row, **self.evaluator.public_view(row, public)) for row in available.values()]
        sel = self.evaluator.select_reviews([self.pool[v] for v in ids], rows, public,
                                            self.registry.alternative_limit)
        asked = {e["result"]["topic"] for e in self.runtime.events if e["kind"] == "tool_result"
                 and e["name"] == "ask_user" and "topic" in e["result"]}
        _, trace = contrast(self.evaluator, sel, public, asked) if len(ids) > 1 else (None, {"topics": {}})
        topics = {}
        for topic, test in trace["topics"].items():
            if test["discrimination"] > 0:
                scores = test["scores"]
                pair = max(((i, j) for i in range(len(scores[0])) for j in range(i)),
                           key=lambda ij: max(s[ij[0]]-s[ij[1]] for s in scores)
                                        - min(s[ij[0]]-s[ij[1]] for s in scores))
                topics[topic.value] = [ids[trace["pool"][i]] for i in pair]
        risks = sensitive_choices(self.evaluator, rows, public, asked) if rows else {}
        for topic, (_, i) in sorted(risks.items(), key=lambda item: -item[1][0]):
            topics.setdefault(topic.value, [ids[i]])
        trips, gaps = {}, {}
        for v, row in zip(ids, rows):
            mismatch = comfort_gaps(row, public)
            if mismatch:
                gaps[v] = mismatch
            draft = self.versions[v]
            trips[v] = [draft.transport.outbound_id, draft.transport.return_id, draft.stay.offer_id,
                        [s.offer_id for s in draft.stops if s.kind == "visit"], row["facts"]["visit_minutes"],
                        row["cost"], row["walking"], row["quality"]["Q"], round(row["public_rank"], 4)]
        return dict(columns="out back room visits dailyVisitMinutes minor walkMinutes Q publicFit",
                    trips=trips, selected=[ids[i] for i in sel["selected"]], question_pairs=topics,
                    above_public_targets=gaps)

    def review(self, version):
        key = (version, self.registry.request_version, flat.digest(self.registry.public_profile)) if self.flat else None
        if self.flat and key in self.review_cache:
            self.count("review_reuses")
            check = self.review_cache[key]
        else:
            self.count("candidate_checks")
            check = self.evaluator.review(self.pool[version], self.registry.public_profile)
            if self.flat:
                self.review_cache[key] = check
        self.runtime.event("planning", "candidate_review", version=version, check=check)
        return dict(**self.summary(check), conditions=sorted({i["code"] for i in check.get("conditions", [])}),
                    violations=check.get("snapshot_check", {}).get("violations", [])[:3])

    def schedule(self, version, draft, complete):
        previous = self.states.get(version)
        if self.flat and draft.stops:
            issues = self.feedback[version]["issues"]
            # Only short-circuit structural impossibilities. Advisory feedback
            # (including incomplete coverage) never substitutes for validation.
            blockers = [i for i in issues if i["code"] in ("rest_outside_stay", "stay_order")]
            if blockers:
                result = dict(version=version, status="conflict", diagnostic=blockers[0],
                              events=[], route_ids=[], pending=[], **self.feedback[version])
                self.states[version] = result
                self.runtime.event("planning", "program_conflict", version=version, issues=issues)
                return result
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
        if "city" in state.estimated_keys:
            result["estimated_hsl_abcde_minor"] = state.costs_minor["city"]
        if self.flat and state.events:
            result["comfort"] = flat.comfort_view(state)
        if self.flat and state.diagnostic:
            result["diagnostic"] = flat.local_conflict(state.diagnostic, draft.stops, self.registry.request)
            result["diagnostic"]["positions"] = [i for i, stop in enumerate(draft.stops, 1)
                                                  if stop.key in state.diagnostic.keys]
        self.states[version] = result
        if state.candidate:
            self.pool[version] = state.candidate.payload
            self.count("candidate_publications")
            return dict(result, review=self.review(version))
        return result


def comfort_gaps(row, public):
    """Advisory only. Never extrapolate missing quantities or private targets."""
    gaps = {}
    if public.pace:
        extra = [max(0, minutes - high) for minutes, (_, high)
                 in zip(row["facts"]["visit_minutes"], public.pace)]
        if any(extra):
            gaps["visit_minutes_by_day"] = extra
    if public.walking and row["walking"] is not None and row["walking"] > public.walking[0]:
        gaps["walking_minutes"] = round(row["walking"] - public.walking[0], 2)
    if public.comfortable_minor is not None and row["cost"] > public.comfortable_minor:
        gaps["cost_minor"] = row["cost"] - public.comfortable_minor
    return gaps
