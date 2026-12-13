"""Shared, append-only evidence and event subscriptions. No agent can delegate."""
from collections import Counter
from pathlib import Path
import sys

from .common import PROMPTS
from .board_view import board_view
from .decisions import array_schema, choices, object_schema
from .mas_budget import Assignment, LIMITS
from .sequential_pool import contrast, questions, sensitive_choices
from .simple_mas import DOMAINS, TEXT, Team, brief, role_tools as specialist_tools, room_choices, usage
from ..utility_v2 import pace_score
from ..contracts import digest
from ..profiles_v2 import Topic
from ..runtime import LimitExceeded
from ..event_contract import adaptation_window, flash
from ..planning_memory import fact_table


def prompt(role, version):
    if version != "blackboard_v1" or role not in LIMITS:
        raise ValueError("Unexpected blackboard role or version")
    root = PROMPTS if PROMPTS.exists() else Path(sys.prefix)/"prompts"
    shared = root/"simple_mas_v1"
    own = root/"blackboard_v1"
    return "\n".join(p.read_text(encoding="utf-8") for p in
                     (own/"common.txt", (shared if role in DOMAINS else own)/f"{role}.txt",
                      shared/"specialist_limits.txt"))


def role_tools(registry):
    tools = specialist_tools(registry)
    del tools["coordinator"]
    conflict = object_schema(subject=choices(*sorted(DOMAINS), "logistics"), issue=TEXT, change=TEXT)
    for role, group in tools.items():
        publish = next(t for t in group if t["name"] == "return_proposal")
        publish.update(description=publish["description"]+" Publish only actionable conflicts. "
                       "Put policy assumptions in uncertainties.",
                       parameters=object_schema(**publish["parameters"]["properties"],
                                                conflicts=array_schema(conflict, 4),
                                                topics=array_schema(choices(*(t.value for t in Topic)), 3)))
        if registry.planning.flat and role == "logistics":
            publish["description"] += " Choose expand to request another design turn after successful review."
            publish["parameters"] = object_schema(**publish["parameters"]["properties"],
                                                  after_review=choices("done", "expand"))
    return tools


def question(evaluator, selection, public, proposed, asked):
    # Recover the untruncated, deduplicated Pareto set without changing selection.
    indices = selection["selected"] + [r["index"] for r in selection["rejected"] if r["reason"] == "limit"]
    if len(indices) <= 10 or not proposed:
        return None, {}
    filtered = dict(checks=[selection["checks"][i] for i in indices])
    topic, trace = contrast(evaluator, filtered, public, set(Topic).difference(proposed) | set(asked))
    return topic, dict(indices=indices, **trace)


def early_question(ev, public, posts, rows, asked):
    """Rank published topics only. Evidence and tie breaks are public."""
    votes = Counter(t for post in posts for t in set(post["topics"]) if t not in asked)
    grid = {t: a for t, a in questions(public, ev.request) if t in votes}
    scores = {}

    def offer(topic, gain, evidence):
        if topic in grid and gain > max(1e-9, scores.get(topic, {}).get("gain", 0)):
            scores[topic] = dict(gain=gain, evidence=evidence)

    if rows:
        _, trace = contrast(ev, dict(checks=rows), public, set(Topic)-set(grid))
        for t, test in trace["topics"].items():
            offer(t, test["discrimination"], dict(rivals=trace["pool"]))
        for t, (gain, index) in sensitive_choices(ev, rows, public, asked).items():
            offer(t, gain, dict(trip=index))
    else:
        weights = public.weights
        total = sum(weights)
        for t, pair in room_choices(posts, public).items():
            offer(Topic(t), weights[2]/total, dict(rates=pair))
        for post in posts:
            if post["role"] == "places" and Topic.PACE in grid:
                for block in post.get("blocks", []):
                    days = Counter()
                    for stop in block["stops"]:
                        if stop["kind"] == "visit":
                            days[stop["day"]] += stop["minutes"]
                    for day, minutes in days.items():
                        values = [pace_score(minutes, *bands[0])[0] for bands in grid[Topic.PACE]]
                        offer(Topic.PACE, (max(values)-min(values))*weights[3]/total,
                              dict(day=day, minutes=minutes, block=block["label"]))
            if post["role"] == "transport":
                for direction in ("outbound", "return"):
                    modes = {card["mode"]: key for key, card in post["offers"].items()
                             if card.get("direction") == direction and card.get("mode") in grid.get(Topic.TRAIN, ())}
                    if len(modes) > 1:
                        offer(Topic.TRAIN, weights[6]/total, dict(services=modes))
    # Count distinct proposing roles, not repeated publications.
    for t, item in scores.items():
        item["authors"] = sorted({p["role"] for p in posts if t in p["topics"]})
    best = min(scores, key=lambda t: (-scores[t]["gain"], -len(scores[t]["authors"]), t.value),
               default=None)
    return best, dict(scores=scores, chosen=best)


class Blackboard(Team):
    instructions = staticmethod(prompt)

    def __init__(self, client, registry):
        super().__init__(client, registry)
        self.bounded = True
        self.tools = role_tools(registry)
        self.agenda = {role: ["initial"] for role in DOMAINS}
        self.turns = Counter()
        self.conflicts = set()
        self.retries = set()
        self.answers = []
        self.offered = {}
        self.waiting_logistics = []
        self.expansion_requests = set()

    def proposal(self, role, args):
        value = super().proposal(role, args)
        if role == "logistics" and "after_review" in args:
            value["after_review"] = args["after_review"]
        return dict(value, conflicts=args.get("conflicts", []), topics=args.get("topics", []))

    def context(self, role, task, passed):
        data = super().context(role, task, passed)
        entries = data.pop("handoffs")
        # A compact read projection. Full publications remain immutable in the journal.
        data["board"] = []
        for entry in entries:
            if entry["role"] == "verification" or (role in DOMAINS and entry["role"] == "logistics" and not flash(self.rt)):
                entry = dict(brief(entry), conflicts=entry["conflicts"], topics=entry["topics"])
            if flash(self.rt) and role != "verification":
                # Keep the complete evidence journal and verification view. Readers
                # get the published shortlist, not every description and source URL.
                if "offers" in entry:
                    cards = entry["offers"]
                    tables = fact_table({kind: {k: c for k, c in cards.items() if c["catalog"] == kind}
                                         for kind in sorted(DOMAINS[entry["role"]])}, self.days)
                    entry = {k: v for k, v in entry.items() if k != "offers"}
                    entry["facts"] = tables
                elif entry["role"] == "logistics":
                    entry = dict(brief(entry), conflicts=entry["conflicts"], topics=entry["topics"])
                    for row in entry["versions"].values():
                        if row.get("diagnostic"):
                            row["diagnostic"] = row["diagnostic"]["code"]
            data["board"].append(entry)
        data["pending_verification"] = sorted(self.session.pool.keys()-self.receipts.keys())
        data["clarifications"] = list(self.answers)
        data["missing_evidence"] = self.missing()
        return board_view(data)

    def wake(self, role, reason):
        if role == "logistics" and not self.receipts and self.missing():
            # Keep conflict triggers, without spending an activation on missing prerequisites.
            waiting = self.waiting_logistics
            if reason not in waiting:
                waiting.append(reason)
            return
        reasons = self.agenda.setdefault(role, [])
        if reason not in reasons:
            reasons.append(reason)

    def missing(self):
        """Track capabilities, not a prescribed ordering or choice of offers."""
        cards = self.offered.values()
        kinds = {c["catalog"] for c in cards}
        directions = {c["direction"] for c in cards if c["catalog"] == "transport"}
        needs = self.reg.request.constraints
        missing = {"transport": sorted({"outbound", "return"}-directions),
                   "stay": [] if "stays" in kinds else ["stay"], "places": []}
        if (needs.activities_on_both_dates or needs.min_visit_minutes_per_day or needs.required_place_ids
                or not kinds.intersection(DOMAINS["places"])) and "places" not in kinds:
            missing["places"].append("places")
        if (needs.meals_on_both_dates or needs.required_meals) and "food" not in kinds:
            missing["places"].append("food")
        return {k: v for k, v in missing.items() if v}

    def notify(self, post):
        role = post["role"]
        for conflict in post["conflicts"]:
            # A different suggestion for an unchanged issue is retained in
            # the post, but must not wake the subject a second time.
            key = digest([conflict["subject"], " ".join(conflict["issue"].casefold().split()),
                          sorted(self.versions), self.answers])
            if key not in self.conflicts:
                self.conflicts.add(key)
                # A shortlist comparison is evidence, not a reason to run
                # the same catalog search again. Missing evidence still wakes
                # its owner below. Preserve self-repair by Logistics.
                if role in DOMAINS and conflict["subject"] == role and post["offers"] and flash(self.rt):
                    continue
                if (role == conflict["subject"] == "logistics" and flash(self.rt)
                        and post.get("after_review") == "done" and post["versions"]
                        and all(self.receipts.get(v, {}).get("review", {}).get("snapshot")
                                for v in post["versions"])):
                    continue
                self.wake(conflict["subject"], conflict)
        if role in DOMAINS:
            fresh = post["offers"].keys()-self.offered.keys()
            self.offered.update(post["offers"])
            missing = self.missing()
            if not missing and fresh:
                self.wake("logistics", "new_offers")
                for trigger in self.waiting_logistics:
                    self.wake("logistics", trigger)
                self.waiting_logistics.clear()
            for subject in missing:
                if self.turns[subject] and subject not in self.agenda and (subject == role or fresh):
                    self.retry(subject, "missing_selection")
        if role == "logistics":
            if post.get("after_review") == "expand":
                self.expansion_requests.update(v for v in post["selected_versions"]
                                               if v in self.session.pool and v not in self.receipts)
            if self.session.pool.keys()-self.receipts.keys():
                self.wake("verification", "new_candidate")
            elif (flash(self.rt) and not self.missing() and not self.receipts and self.session.history
                  and self.session.states.get(next(reversed(self.session.versions)), {}).get("diagnostic")):
                self.retry(role, "repair_saved_conflict")
            elif (not self.missing() and not post["conflicts"]
                  and not any(v in self.receipts for v in post["versions"])):
                self.retry(role, "check_diagnostics")
        if role == "verification":
            reviewed = self.expansion_requests.intersection(post["new_reviews"])
            self.expansion_requests.difference_update(reviewed)
            if any(self.receipts[v]["review"]["snapshot"] for v in reviewed):
                self.wake("logistics", "requested_expansion_after_review")
            pending = self.session.pool.keys()-self.receipts.keys()
            if flash(self.rt) and not pending and post["new_reviews"]:
                options = self.session.portfolio(self.receipts)
                used = {ref for row in options["trips"].values() for ref in (*row[:3], *row[3])}
                used.update(s.offer_id for v in options["trips"] for s in self.session.versions[v].stops)
                if (options["trips"] and len(options["selected"]) < min(5, self.reg.alternative_limit)
                        and self.offered.keys()-used and any(v in options["trips"] for v in post["new_reviews"])):
                    self.wake("logistics", "unexplored_offers_after_verification")
            if pending:
                if post["new_reviews"]:
                    self.wake(role, "reviews_pending")
                else:
                    self.retry(role, "missing_review")

    def retry(self, role, reason):
        revision = digest([sorted(self.offered), sorted(self.versions), sorted(self.receipts), self.answers])
        key = (role, reason, revision)
        if key not in self.retries:
            self.retries.add(key)
            self.wake(role, reason)

    def activate(self, role, budget):
        parents = list(self.handoffs)
        task = dict(task=self.agenda.pop(role), handoff_ids=parents)
        self.turns[role] += 1
        seq = self.rt.event(role, "board_activation", parents=parents, triggers=task["task"],
                            granted=budget.granted)
        before = set(self.receipts)
        value = self.loop(role, task, seq, budget)
        # A specialist cannot hide a calculated candidate by omitting it in prose.
        if role == "logistics":
            self.attach_versions(seq, value)
        key = f"b{len(parents)+1}"
        post = dict(role=role, parents=parents, task=task["task"], handoff_id=key,
                    new_reviews=sorted(self.receipts.keys()-before), **value)
        self.handoffs[key] = post
        self.rt.event(role, "board_publication", parent_id=seq, result=post, used=budget.used(),
                      physical_attempts=budget.physical_attempts())
        self.notify(post)

    def initial_wave(self):
        jobs = {}
        for role in sorted(DOMAINS):
            task = dict(task=self.agenda.pop(role), handoff_ids=[])
            seq = self.rt.event(role, "board_activation", parents=[], triggers=task["task"],
                                initial_wave=True, granted=Assignment(role, self.rt).granted)
            jobs[role] = task, seq
        posts = []
        for role, (value, budget) in self.parallel_domains(jobs).items():
            task, seq = jobs[role]
            key = f"b{len(self.handoffs)+1}"
            post = dict(role=role, parents=[], task=task["task"], handoff_id=key, new_reviews=[], **value)
            self.handoffs[key] = post
            self.rt.event(role, "board_publication", parent_id=seq, result=post, used=budget.used(),
                          physical_attempts=budget.physical_attempts())
            posts.append(post)
        # Process notifications only after the entire snapshot has been published.
        for post in posts:
            self.offered.update(post["offers"])
            self.turns[post["role"]] += 1
        for post in posts:
            self.notify(post)
        if not self.missing():
            self.wake("logistics", "new_offers")

    def clarify(self, *, early=False):
        if self.rt.counts["questions"] >= min(3, self.rt.limits.questions):
            return False
        if early and (not adaptation_window(self.rt, team=True) or self.missing()
                      or self.session.pool.keys()-self.receipts.keys()):
            return False
        if not early and len(self.receipts) <= 10:
            return False
        proposed = {t for post in self.handoffs.values() for t in post["topics"]}
        if not proposed:
            return False
        self.session.count("pool_selections")
        ev = self.session.evaluator
        selection = ev.select(list(self.pool().values()), self.reg.public_profile, self.reg.alternative_limit)
        # ToolRegistry.revealed excludes unknown answers. They are final too.
        asked = {reply["topic"] for reply in self.answers}
        topic, trace = question(ev, selection, self.reg.public_profile, proposed, asked)
        trigger = "overflow"
        if topic is None and early:
            trigger = "checked" if self.receipts else "proposals"
            topic, trace = early_question(ev, self.reg.public_profile, list(self.handoffs.values()),
                                          selection["checks"], asked)
        self.rt.event("blackboard", "board_contrast", trigger=trigger, **trace)
        if topic is None:
            return False
        reply = self.reg.execute("ask_user", {"topic": topic.value}, actor="blackboard")
        self.rt.event("blackboard", "board_answer", reply=reply)
        if "error" in reply:
            return False
        self.answers.append(reply)
        if trigger != "overflow":
            # All roles see the answer on their next activation. Reuse published
            # evidence instead of paying to repeat the same catalogue searches.
            if reply["status"] == "answered":
                self.wake("logistics", reply)
            return True
        for post in self.handoffs.values():
            if topic in post["topics"]:
                self.wake(post["role"], reply)
        self.wake("logistics", reply)
        return True

    def run(self):
        status, reason = "completed", "board_quiescent"
        try:
            if getattr(self.rt, "parallel_domains", False):
                self.initial_wave()
            proposals_considered = False
            while self.agenda or self.clarify():
                if flash(self.rt) and not proposals_considered and not self.missing():
                    proposals_considered = True
                    self.clarify(early=True)
                self.rt.check()
                # Fair among subscribers, with priority for outstanding verification.
                role = min(self.agenda, key=lambda r: (r != "verification", self.turns[r], r))
                budget = Assignment(role, self.rt)
                if min(budget.granted.tools, budget.granted.llm_calls) == 0:
                    raise LimitExceeded("board_reserve")
                before = len(self.receipts)
                self.activate(role, budget)
                if role == "verification" and flash(self.rt) and len(self.receipts) > before:
                    self.clarify(early=True)
        except LimitExceeded as exc:
            status, reason = "resource_limit", str(exc)
        except Exception as exc:
            status, reason = "error", type(exc).__name__
            self.rt.counts["errors"] += 1
            self.rt.event("blackboard", "agent_error", error_type=reason)
        pool = self.pool()
        stats = usage(self.rt.events)
        del stats["coordinator"]
        for role, row in stats.items():
            row["activations"] = self.turns[role]
        self.rt.counts.update(mas_roles=stats, board_publications=len(self.handoffs),
                              board_conflicts=len(self.conflicts), verified_versions=len(pool),
                              unverified_drafts=len(self.session.pool)-len(pool),
                              local_stops=sum(e["kind"] == "assignment_stop" for e in self.rt.events),
                              deferred_calls=sum(e["kind"] == "tool_deferred" for e in self.rt.events))
        self.rt.event("blackboard", "agent_stop", status=status, reason=reason, submitted=len(pool),
                      waiting_logistics=self.waiting_logistics,
                      missing_evidence=self.missing(), pending_reviews=sorted(self.session.pool.keys()-self.receipts))
        return dict(status=status, plans=list(pool.values()), explanation=reason,
                    unresolved=[] if pool and not self.agenda else [reason],
                    workflow_state=dict(versions=self.session.history, board=self.handoffs,
                                        answers=self.answers, pending=self.agenda,
                                        submitted_versions=list(pool), receipts=self.receipts,
                                        drafts=[v for v in self.session.pool if v not in pool], stop=reason))
