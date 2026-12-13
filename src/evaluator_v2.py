"""Frozen Helsinki v2, distinct from legacy evaluator. No planner or model calls."""
from collections import defaultdict
from itertools import combinations
from math import fsum
from statistics import mean

from .checks import validate_trip
from .checks.dynamic_routes import resolve_routes
from .checks.snapshot_feasibility import assess_snapshot, POLICY, PILOT
from .contracts import digest, jsonable
from .profiles_v2 import AXES, VERSION, DICTIONARY, PublicProfile, PrivateProfile, normalize
from .schemas import parse_plan
from .selection import conditional_issues
from .utility_v2 import Parameters, measure, score, quality, QUALITY_VERSION

PARETO = "pareto_trips_v1"
THRESHOLD = .70
KS = (1, 5, 10)


def signature(plan, facts, index):
    tickets, visits, food, legs = [], [], [], []
    counters = defaultdict(int)
    for e in sorted(plan.items, key=lambda x: x.start_at):
        if e.type == "transport":
            t = index[e.reference_id]
            fields = t.source.original_fields
            tickets.append((t.direction, t.mode, normalize(fields.get("carrier") or ""),
                            normalize(fields.get("route_number") or t.name or ""),
                            t.departure_at.isoformat(), t.arrival_at.isoformat(), t.from_station.id,
                            t.to_station.id, t.seat_class, fields.get("refundable"), fields.get("baggage_included")))
        elif e.type == "visit":
            key = (e.day, e.reference_id, e.booking_id)
            if key not in visits:
                visits.append(key)
        elif e.type in ("meal", "included_breakfast"):
            key = (e.day, e.meal_type or "breakfast", e.reference_id if e.type == "meal" else "included")
            if key not in food:
                food.append(key)
        elif e.type == "transfer":
            route = facts["legs"][len(legs)]
            counters[e.day] += 1
            legs.append((e.day, counters[e.day], route["mode"], route["origin"], route["destination"],
                         tuple(route["lines"])))
    h = index[facts["stay"]]
    info = h.source.original_fields
    stay = (h.location_id, h.check_in_date.isoformat(), h.check_out_date.isoformat(), plan.selected_stay.rooms,
            normalize(h.room_type or ""), h.room_capacity_adults, h.breakfast_included,
            info.get("free_cancellation"), tuple(facts["data"][h.id]["amenities"]),
            h.check_in_from, h.check_out_until)
    return tuple(tickets), stay, tuple(visits), tuple(food), tuple(legs)


def groups(sig):
    tickets, hotel, visits, meals, legs = sig[:5]
    adjacency = {(a, b) for a, b in zip(visits, visits[1:]) if a[0] == b[0]}
    return set(tickets), {hotel}, set(visits) | adjacency, set(meals), {leg[:3] for leg in legs}


def distance(a, b):
    return fsum(weight * len(x ^ y)/len(x | y) for weight, x, y in
                zip((.20, .20, .30, .15, .15), groups(a), groups(b)) if x or y)


def dominates(left, right):
    """Objectives are maximized. Even the worst left must beat the best right."""
    return (left.keys() == right.keys() and all(left[k][0] is not None for k in left) and all(left[k][0] >= right[k][1] for k in left)
            and any(left[k][0] > right[k][1] for k in left))


def objectives(public, values, walking):
    components = values["components"]
    weights = values["weights"]
    relevant = "CFHPM"
    total = sum(weights[k] for k in relevant)
    content = tuple(fsum(weights[k]*components[k][side] for k in relevant)/total if total else .5
                    for side in (0, 1))
    price = -max(0, values["cost_minor"]-(public.comfortable_minor or 0))
    result = {"content": content, "cost": (price, price)}
    if public.walking and weights["G"]:
        result["walk"] = (-walking, -walking) if walking is not None else (None, 0)
    return result


def duplicate(a, b, budget, params):
    if a["signature"] == b["signature"]:
        return True
    if len(a["signature"]) == len(b["signature"]) == 6 and any(
            abs(x-y) >= 60 for x, y in zip(a["signature"][5], b["signature"][5])):
        return False
    if distance(a["signature"], b["signature"]) >= params.near:
        return False
    x, y = a["objectives"], b["objectives"]
    trade = any(x[k][0] is not None and x[k][0] > y[k][1] for k in x) and any(y[k][0] is not None and y[k][0] > x[k][1] for k in x)
    important = (abs(a["cost"]-b["cost"]) >= params.budget_delta*budget or
                 (None not in (a["walking"], b["walking"]) and
                  abs(a["walking"]-b["walking"]) >= params.walking_delta) or
                 a["housing"] != b["housing"])
    return not (trade and important)


def check_limit(limit):
    if type(limit) is not int or not 1 <= limit <= 10:
        raise ValueError("Expected 1..10 final alternatives")


class EvaluatorV2:
    def __init__(self, catalogs, request, evidence, parameters=Parameters(), *, policy=POLICY,
                 quality_version=QUALITY_VERSION, legacy_sources=False, pareto_version=PARETO):
        self.pareto_version = pareto_version if policy == PILOT else None
        self.legacy_sources = legacy_sources
        self.policy = policy
        self.quality_version = quality_version if policy == PILOT else None
        self.catalogs, self.request, self.evidence = catalogs, request, evidence
        self.params = parameters
        self.index = {i.id: i for doc in catalogs.values() for i in doc.items}

    def review(self, raw, public):
        if type(public) is not PublicProfile:
            raise TypeError("Only public preferences are allowed")
        public.check(self.request)
        if not isinstance(raw, dict):
            return dict(strict=False, snapshot=False, status="invalid", error="Expected plan object")
        try:
            plan = parse_plan(raw)
            strict = validate_trip(self.catalogs, self.request, plan, route_evidence=self.evidence,
                                   legacy_sources=self.legacy_sources).to_dict()
            frozen = assess_snapshot(self.catalogs, self.request, raw, strict, self.policy)
        except (ValueError, KeyError, TypeError) as exc:
            return dict(strict=False, snapshot=False, status="invalid", error=str(exc))
        valid, passed = strict["exit_code"] == 0, frozen["status"] == "passed"
        conditions = conditional_issues(raw, strict)
        status = ("strict_valid" if valid else "snapshot_feasible" if passed else
                  "invalid" if frozen["violations"] or strict["exit_code"] in (1, 2) else
                  "conditional" if conditions else "insufficient_evidence")
        row = dict(strict=valid, snapshot=passed, status=status, conditions=conditions,
                   strict_check=strict, snapshot_check=frozen)
        if not (valid or passed):
            return row
        routes, errors = resolve_routes(self.catalogs, self.request, plan, self.evidence)
        if errors:
            raise ValueError("Validator admitted unresolved routes")
        facts = measure(self.catalogs, self.request, plan, routes)
        price = frozen["experimental_total_minor"] if passed else strict["cost"]["total_minor"]
        u, rank = self.public_score(facts, price, public)
        row.update(facts=facts, signature=signature(plan, facts, self.index), cost=price, walking=facts["walking"],
                   objectives=objectives(public, u, facts["walking"]), public_rank=rank,
                   housing=u["components"]["H"], quality=quality(plan, self.request, routes, self.params, self.index,
                                                               version=self.quality_version))
        if self.pareto_version == PARETO:
            row["signature"] += (tuple(facts["visit_minutes"]),)
            row.update(self.public_view(row, public, u, rank))
        elif self.policy == PILOT:
            # The hard ceiling is enforced by snapshot validation. Only disclosed
            # comfort thresholds can distinguish the utility of in-budget prices.
            row["objectives"].pop("cost")
        return row

    def public_view(self, row, public, u=None, rank=None):
        if u is None:
            u, rank = self.public_score(row["facts"], row["cost"], public)
        axes = {k: u["components"][k] for k in "CFHPM" if u["weights"][k]}
        price = -max(0, row["cost"] - (public.comfortable_minor or 0))
        walk, q = row["walking"], row["quality"]["Q"]
        axes.update(expense=(price, price), walk=(-walk, -walk) if walk is not None else (None, 0),
                    quality=(q, q) if q is not None else (None, 1))
        return dict(objectives=axes, public_rank=rank, housing=u["components"]["H"])

    def public_score(self, facts, price, public):
        if type(public) is not PublicProfile:
            raise TypeError("Only public preferences are allowed")
        u = score(facts, self.request, public, price)
        # Unknown public targets are constant across the pool. Actual missing
        # evidence for a declared target retains its full uncertainty.
        active = (public.themes or public.history.liked, public.cuisines or public.formats,
                  public.lodging, public.pace, public.comfortable_minor is not None,
                  public.walking, public.city_modes or public.intercity)
        for k, known in zip(AXES, active):
            if not known:
                u["components"][k] = (.5, .5)
        rank = fsum(u["weights"][k]*u["components"][k][0] for k in AXES)
        return u, rank

    def select(self, pool, public, limit=10):
        check_limit(limit)
        rows = [self.review(p, public) for p in pool]
        return self.select_reviews(pool, rows, public, limit)

    def select_reviews(self, pool, rows, public, limit=10):
        check_limit(limit)
        eligible = [i for i, row in enumerate(rows) if row["snapshot"]]
        frontier, rejected = [], []
        for i, row in enumerate(rows):
            witness = next((j for j in eligible if row["snapshot"] and
                            dominates(rows[j]["objectives"], row["objectives"])), None)
            if not row["snapshot"] or witness is not None:
                rejected.append(dict(index=i, reason="dominated" if witness is not None else row["status"],
                                     dominator=witness))
            else:
                frontier.append(i)

        def order(i):
            row = rows[i]
            q = row["quality"]["Q"]
            tie = 0 if self.policy == PILOT else row["cost"]
            return -row["public_rank"], -(q if q is not None else -1), tie, digest(row["signature"])

        # Public ordering selects a deterministic representative for non-transitive proximity.
        unique = []
        for i in sorted(frontier, key=order):
            same = next((j for j in unique if duplicate(rows[i], rows[j], self.request.budget_minor, self.params)), None)
            if same is None:
                unique.append(i)
            else:
                rejected.append(dict(index=i, reason="duplicate", representative=same))
        for i in unique[limit:]:
            rejected.append(dict(index=i, reason="limit"))
        return dict(version=VERSION, public=public, pool=pool, checks=rows, frontier=frontier,
                    **({"pareto_version": PARETO} if self.pareto_version else {}),
                    rejected=rejected, selected=unique[:limit], final=[pool[i] for i in unique[:limit]],
                    valid_fraction=len(eligible)/len(pool) if pool else 0.)

    def evaluate(self, final, profile, *, limit=10, public=None, status="completed"):
        check_limit(limit)
        if not isinstance(profile, PrivateProfile):
            raise TypeError("Expected private v2 profile")
        profile.target.check(self.request)
        failed = status in {"resource_limit", "budget_exhausted", "error"}
        rows = [self.review(p, public or profile.public) for p in final[:limit]]
        metrics = {}
        for mode in ("strict", "snapshot"):
            kept = []
            for i, row in enumerate(rows):
                if not row[mode]:
                    continue
                cost = (row["strict_check"]["cost"]["total_minor"] if mode == "strict"
                        else row["snapshot_check"]["experimental_total_minor"])
                u = score(row["facts"], self.request, profile.target, cost)
                row[mode+"_utility"] = u
                row[mode+"_duplicate"] = any(duplicate(row, prior, self.request.budget_minor, self.params)
                                              for prior in kept)
                if not row[mode+"_duplicate"]:
                    kept.append(row)
            for k in KS:
                valid = [r for r in rows[:k] if r[mode]]
                unique = [r for r in valid if not r[mode+"_duplicate"]]
                scored = [] if failed else [r[mode+"_utility"] for r in unique]
                n = len(unique)
                pairs = [distance(a["signature"], b["signature"]) for a, b in combinations(unique, 2)]
                near = [distance(a["signature"], b["signature"]) < self.params.near
                        for a, b in combinations(valid, 2)]
                lower = max((u["lower"] for u in scored), default=0.)
                upper = max((u["upper"] for u in scored), default=0.)
                for key, value in dict(Feasible=bool(scored), Success=lower >= THRESHOLD,
                                       Utility=lower, UtilityUpper=upper, Distinct=n,
                                       Uncertain=lower < THRESHOLD <= upper,
                                       UnknownMass=mean(u["unknown_mass"] for u in scored) if scored else None,
                                       ValidFraction=len(valid)/len(rows[:k]) if rows[:k] else 0.,
                                       DuplicateFraction=1-n/len(valid) if valid else None,
                                       NearPairFraction=mean(near) if near else None,
                                       Quality=mean(qs) if (qs := [r["quality"]["Q"] for r in unique
                                                                   if r["quality"]["Q"] is not None]) else None,
                                       Diversity=mean(pairs) if pairs else None,
                                       SetDiversity=2*sum(pairs)/(k*(k-1)) if k > 1 else None).items():
                    metrics[f"{mode.title()}{key}@{k}"] = value
        return jsonable(dict(version=VERSION, dictionary=DICTIONARY, parameters=self.params,
                             status="resource_limit" if status == "budget_exhausted" else status,
                             limit=limit, overflow=max(0, len(final)-limit), rows=rows, metrics=metrics))
