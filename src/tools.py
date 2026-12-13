"""Atomic local tools; no route generator, repair solver or private evaluator."""
from __future__ import annotations
import json
import re
import time

from .contracts import jsonable, digest
from .checks import calculate_cost, validate_trip
from .schemas import PILOT_CATALOG_VERSION, parse_plan
from .runtime import LimitExceeded
from .search_cards import category_tags, search_card
from .routing.exceptions import RoutingError
from .routing.tools import SCHEMAS as ROUTING_SCHEMAS, routing_tool
from .selection import conditional_issues
from .checks.snapshot_feasibility import assess_snapshot
from .checks.snapshot_feasibility import PILOT, POLICIES


PILOT_SEARCH_FIELDS = {
    "transport": ("direction", "service_date", "mode", "id"),
    "stays": ("city", "check_in_date", "check_out_date", "room_type", "room_capacity_adults", "id"),
    "places": ("city", "category", "booking_required", "ticket_required", "id"),
    "food": ("city", "id"),
    "transfers": (),
}
DEPARTURE_TIME_FILTERS = ("departure_time_from", "departure_time_to")
PILOT_SEARCH_HELP = {
    "transport": ('Search each direction separately with limit 2 or 3. Use departure_time_from and departure_time_to '
                  'as inclusive local HH:MM bounds to find suitable departures before paging. '
                  'Example: {"direction":"return","departure_time_from":"15:00"}. '
                  "Mode values are train and bus. Seat class, seat inventory, refundability and baggage inclusion are unknown."),
    "stays": ("Use offer_id in selected_stay and location_id for routes. "
              "Use min_capacity for at least that many adults per room. Room inventory is unverified."),
    "places": ('Use category for the exact full saved value, for example "museum; art; painting". '
               'Use tag for one component, for example "museum".'),
    "food": "Browse with {}. Compare food_type and cuisine in results. No format filter. Reservation requirements unknown.",
    "transfers": "Use get_route for city transfers in this snapshot.",
}


def function(name, description, properties, required):
    return {"type": "function", "name": name, "description": description, "strict": True,
            "parameters": {"type": "object", "properties": properties, "required": required, "additionalProperties": False}}


class ToolRegistry:
    @property
    def public_profile(self):
        from .profiles_v2 import AtomicSimulator
        return self.simulator.public if isinstance(self.simulator, AtomicSimulator) else None

    def __init__(self, catalogs, request, runtime, simulator=None, *, context=None, routing=None, route_evidence=None,
                 alternative_limit=None, snapshot_policy=None, workflow_contract="legacy"):
        if workflow_contract not in {"legacy", "typed_decisions", "joint_decision", "sequential_temporal", "sequential_pool", "sequential_pool_v2", "planning_v1"}:
            raise ValueError("Unknown Fixed Workflow contract")
        if workflow_contract != "legacy" and route_evidence is None:
            raise ValueError("Typed workflow decisions require city routing evidence")
        self.workflow_contract = workflow_contract
        self.planning = None
        self._pages = {}
        self._detail_reads = {}
        self._shown_indexes = set()
        self.request_version = 1
        self.context = context
        self.snapshot_policy = snapshot_policy
        self.routing, self.route_evidence = routing, route_evidence
        if routing is not None and (route_evidence is None or routing.store.path.resolve() != route_evidence.store.path.resolve()
                                    or route_evidence.manifest["dataset_id"] != request.snapshot_id):
            raise ValueError("Routing service and evidence must use the same store and scenario snapshot")
        self.catalogs, self.request, self.runtime, self.simulator = catalogs, request, runtime, simulator
        self.candidates = []
        self.verification_receipts = set()
        self.conditional_receipts = set()
        self.alternative_limit = alternative_limit if alternative_limit is not None else (10 if route_evidence else 5)
        if type(self.alternative_limit) is not int or not 1 <= self.alternative_limit <= 10:
            raise ValueError("alternative_limit must be an integer from 1 to 10")
        self.revealed = {}
        self.rows = {kind: [self._row(item, doc.schema_version == PILOT_CATALOG_VERSION) for item in doc.items]
                     for kind, doc in catalogs.items()}
        self.pilot_filters = {}
        if catalogs["transport"].schema_version == PILOT_CATALOG_VERSION:
            self.pilot_filters = {
                kind: {key: {type(row[key]) for row in self.rows.get(kind, ()) if row.get(key) is not None}
                       for key in fields if any(row.get(key) is not None for row in self.rows.get(kind, ()))}
                for kind, fields in PILOT_SEARCH_FIELDS.items()
            }
            if any(row.get("departure_at") is not None for row in self.rows["transport"]):
                self.pilot_filters["transport"].update({key: {str} for key in DEPARTURE_TIME_FILTERS})
            if "room_capacity_adults" in self.pilot_filters["stays"]:
                self.pilot_filters["stays"]["min_capacity"] = {int}
            if "category" in self.pilot_filters["places"]:
                self.pilot_filters["places"]["tag"] = {str}
        if workflow_contract == "planning_v1":
            from .planning import PlanningSession
            if self.public_profile is None or runtime.branch_limits is None or routing is None:
                raise ValueError("Planning requires a v2 simulator, routing and shared limits")
            self.planning = PlanningSession(self)

    @staticmethod
    def _row(item, minor_units=False):
        row = jsonable(item)
        row.update(row.pop("source"))
        if minor_units:
            for key in ("price", "luggage_price"):
                if row.get(key) is not None:
                    row[key]["amount_minor"] = row[key].pop("amount_kopecks")
        return row

    @property
    def definitions(self):
        definitions = []
        if self.planning is not None:
            definitions.extend(dict(type="function", name=name, description=description, strict=True,
                                    parameters=schema) for name, (description, schema) in self.planning.tools.items())
        search_help = {
            "transport": ("Allowed filters: direction ('outbound' or 'return'), service_date (YYYY-MM-DD), "
                          "mode, seat_class, id. Use direction='outbound' for origin to destination and "
                          "direction='return' for destination to origin; do not write city names in direction."),
            "stays": ("Allowed filters: city, check_in_date, check_out_date, availability_status, room_type, id. "
                      "Copy city exactly from request.destination_city (for dev_01: 'Нижний Новгород'). "
                      "Do not use service_date, available_from or available_to."),
            "places": ("Allowed filters: city, category, availability_status, booking_required, ticket_required, id. "
                       "Copy city exactly from request.destination_city. Categories are 'museum', 'site', 'park', "
                       "or 'church'. Food is in search_food, not category='local_food'."),
            "food": ("Allowed filters: city, reservation_required, price_basis, id. Copy city exactly from "
                     "request.destination_city. Do not use category, service_date or available_date."),
            "transfers": ("Allowed filters: from_id, to_id, mode, applicable_date, availability_status, id. "
                          "Use exact catalog IDs for endpoints."),
        }
        for kind, filters in self.pilot_filters.items():
            fields = ", ".join(filters) or "none"
            search_help[kind] = f"Supported filters: {fields}. {PILOT_SEARCH_HELP[kind]}"
        for kind in ("transport", "stays", "places", "food", "transfers"):
            if not self.rows.get(kind):
                continue
            guidance = f" Model page size is capped at {self.runtime.limits.search_page_size}. Use next_offset to continue."
            definitions.append(function(f"search_{kind}",
                "Search saved facts; ordinary filters match exact values. " + search_help[kind] + guidance +
                " Start with {} or one documented filter when unsure; never invent fields or translate saved values.",
                {"filters_json": {"type": "string", "description": "JSON object of optional exact filters. Use {} to browse."},
                 "offset": {"type": "integer", "minimum": 0}, "limit": {"type": "integer", "minimum": 1, "maximum": 20}}, ["filters_json", "offset", "limit"]))
        definitions += [
            function("get_item", "Get one uniquely identified catalog object. For lodging pass the offer_id "
                     "from search_stays as id. The location_id identifies a physical point for route tools.",
                     {"id": {"type": "string"}}, ["id"]),
            function("calculate_cost", "Compute the proposed plan cost; does not build or repair it.", {"plan_json": {"type": "string"}}, ["plan_json"]),
            function("validate_plan", "Check the proposed complete plan against public hard constraints and evidence.", {"plan_json": {"type": "string"}}, ["plan_json"]),
            function("ask_user", "Ask ONE preference topic; global maximum three distinct topics. Never repeat a topic: unknown is a final answer. Hard constraints cannot be changed.",
                     {"topic": {"type": "string", "enum": ["interests", "pace", "comfort", "economy", "quiet", "location"]}, "text": {"type": "string"},
                      "options": {"type": "array", "items": {"type": "string"}}}, ["topic", "text", "options"]),
        ]
        if self.public_profile is not None:
            from .profiles_v2 import QUESTIONS
            definitions[-1] = function("ask_user", "Choose one canonical preference question. " + " ".join(
                f"{key}: {value[0]}" for key, value in QUESTIONS.items()),
                {"topic": {"type": "string", "enum": [key.value for key in QUESTIONS]}}, ["topic"])
        if self.planning and self.planning.handles("submit_intent"):
            item = next(t for t in definitions if t["name"] == "get_item")
            item["parameters"]["properties"]["view"] = {"type": "string", "enum": ["auto", "full"]}
            item["parameters"]["required"].append("view")
            item["description"] = "Read offer ID. auto suppresses identical repeats. full explicitly rereads."
        if any(row.get("reviews") for rows in self.rows.values() for row in rows):
            definitions.append(function("get_reviews", "Get saved reviews for an offer.", {"id": {"type": "string"}}, ["id"]))
        if self.routing is not None:
            definitions.extend({"type": "function", "name": name, "description": description, "strict": True,
                                "parameters": schema} for name, (schema, description) in ROUTING_SCHEMAS.items())
        return definitions

    def verification_key(self, plan):
        return (digest(plan), digest(self.request), digest(self.catalogs))

    def _validate(self, name, arguments):
        definition = next((d for d in self.definitions if d["name"] == name), None)
        if definition is None:
            raise ValueError("Unknown tool")
        properties = definition["parameters"]["properties"]
        if not isinstance(arguments, dict) or set(arguments) != set(properties):
            raise ValueError("Tool arguments must exactly match schema")
        for key, value in arguments.items():
            rule = properties[key]
            expected = {"integer": int, "string": str, "array": list}[rule["type"]]
            if type(value) is not expected:
                raise ValueError(f"Wrong type for {key}")
            if "enum" in rule and value not in rule["enum"]:
                raise ValueError(f"Unsupported {key}")
            if expected is int and not rule.get("minimum", value) <= value <= rule.get("maximum", value):
                raise ValueError(f"Out of range {key}")
            if expected is list and not all(isinstance(v, str) for v in value):
                raise ValueError("Options must be strings")

    def read_ids(self, actor):
        return self._detail_reads.get((actor, self.request_version), {})

    def execute(self, name, arguments, actor="planner", *, parent_id=None, model_page=False):
        if self.planning is not None:
            if parent_id is None:
                self.runtime.attempt_tool()
            model_page = True
        if name == "ask_user" and self.public_profile is not None and parent_id is None:
            self.runtime.question_attempt()
        self.runtime.consume("tools")
        logged = arguments
        try:
            json.dumps(arguments, allow_nan=False)
        except (ValueError, TypeError, RecursionError):
            logged = {"invalid_json_arguments": True}
        parent = self.runtime.event(actor, "tool_call", name=name, arguments=logged, parent_id=parent_id)
        start = time.monotonic()
        try:
            if self.planning is not None and self.planning.finished:
                raise ValueError("search_finished")
            if self.planning is not None and self.planning.handles(name):
                self.runtime.event(actor, "tool_execution", parent_id=parent, name=name)
                value = jsonable(self.planning.execute(name, arguments, actor))
            elif self.routing is not None and name in ROUTING_SCHEMAS:
                self.runtime.routing_tool_call(name)
                value = routing_tool(name, arguments, self.routing, self.route_evidence, self.runtime, self.request)
                self.runtime.check()
            else:
                self._validate(name, arguments)
                self.runtime.event(actor, "tool_execution", parent_id=parent, name=name)
                cache = self.workflow_contract in {"sequential_pool", "sequential_pool_v2", "planning_v1"} and name.startswith("search_")
                key = digest([self.request_version, name, arguments, model_page]) if cache else None
                from .event_contract import enabled
                compact = model_page and self.workflow_contract in {"planning_v1", "sequential_pool_v2"} and enabled(self.runtime)
                previous = self.read_ids(actor).get(arguments["id"]) if compact and name == "get_item" else None
                if previous is not None:
                    value = dict(unchanged=True, already_read=arguments["id"], evidence_seq=previous,
                                 guidance="Use saved facts. Submit or improve the draft.")
                    self.runtime.counts["detail_reuses"] = self.runtime.counts.get("detail_reuses", 0) + 1
                elif key in self._pages:
                    value = self._pages[key]
                    self.runtime.counts["page_hits"] = self.runtime.counts.get("page_hits", 0) + 1
                else:
                    value = self._execute(name, arguments, actor, model_page=model_page)
                    if cache and "items" in value:
                        self._pages[key] = value
                if compact and "index" in value and name.startswith("search_"):
                    marker = (actor, self.request_version, name, digest(value["filters"]))
                    if marker in self._shown_indexes:
                        value = {k: v for k, v in value.items() if k != "index"}
                    self._shown_indexes.add(marker)
        except LimitExceeded:
            self.runtime.event(actor, "tool_limit", parent_id=parent, name=name)
            raise
        except RoutingError as exc:
            self.runtime.counts["errors"] += 1
            value = {"error": exc.code, "message": str(exc)}
            for key in ("http_status", "error_code"):
                if getattr(exc, key, None) is not None:
                    value[key] = getattr(exc, key)
        except (ValueError, TypeError, KeyError) as exc:
            self.runtime.counts["errors"] += 1
            value = {"error": "ValueError" if isinstance(exc, ValueError) else type(exc).__name__,
                     "message": str(exc), **getattr(exc, "diagnostic", {})}
        seq = self.runtime.event(actor, "tool_result", parent_id=parent, name=name, result=value, duration=time.monotonic()-start)
        if name == "get_item" and "id" in value and model_page:
            self._detail_reads.setdefault((actor, self.request_version), {})[value["id"]] = seq
        if (name == "get_item" and "id" in value and self.planning and self.planning.handles("submit_intent")):
            from .planning_memory import record_detail
            record_detail(self.runtime, actor, self.request_version, seq, value, arguments["view"])
        return value

    def search_view(self, name, page):
        kind = name.removeprefix("search_")
        cards = [
            search_card(kind, row, self.request, pilot=kind in self.pilot_filters,
                        walk_in=self.snapshot_policy in POLICIES) for row in page["items"]
        ]
        if kind == "stays" and self.snapshot_policy == PILOT and getattr(self.route_evidence, "locations", None):
            from math import cos, radians, hypot
            from .routing.exceptions import UnknownLocation
            locations = self.route_evidence.locations
            terminals = {t.to_station.id for t in self.catalogs["transport"].items if t.direction == "outbound"}
            for card in cards:
                # Local map scale only. Never used as a route, walk time or ranking.
                distances = {}
                for terminal in sorted(terminals):
                    try:
                        a = locations.resolve(card["location_id"]).coordinates
                        b = locations.resolve(terminal).coordinates
                    except UnknownLocation:
                        continue
                    distances[terminal] = round(111.2 * hypot(a.latitude-b.latitude,
                        (a.longitude-b.longitude)*cos(radians((a.latitude+b.latitude)/2))), 1)
                if distances:
                    card["terminal_km_direct"] = distances
        return {**page, "items": cards}

    def _execute(self, name, args, actor="planner", *, model_page=False):
        if name.startswith("search_"):
            kind = name.removeprefix("search_")
            from .contracts import strict_json
            filters = strict_json(args["filters_json"])
            if not isinstance(filters, dict):
                raise ValueError("filters_json must be an object")
            normalized = dict(sorted(filters.items()))
            rows = self.rows[kind]
            interval = {}
            if kind in self.pilot_filters:
                supported = self.pilot_filters[kind]
                unsupported = {key: filters[key] for key in sorted(filters.keys() - supported.keys())}
                if unsupported:
                    self.runtime.counts["errors"] += 1
                    return {"error": "unsupported_snapshot_filters", "unsupported_filters": unsupported,
                            "path": ["filters_json", next(iter(unsupported))], "applied": False,
                            "supported_filters": list(supported), "snapshot_id": self.request.snapshot_id,
                            "message": "This snapshot cannot verify the rejected filters. If a filter came from a "
                                       "hard user requirement, report it as unverified. Otherwise retry without that filter."}
                for key, value in filters.items():
                    if type(value) not in supported[key]:
                        raise ValueError(f"Invalid filter value type for {key}")
                if kind == "transport":
                    interval = {key: filters.pop(key) for key in DEPARTURE_TIME_FILTERS if key in filters}
                if "min_capacity" in filters:
                    minimum = filters.pop("min_capacity")
                    if minimum < 1:
                        raise ValueError("min_capacity must be positive")
                    rows = [row for row in rows if (row.get("room_capacity_adults") or 0) >= minimum]
                if "tag" in filters:
                    tag = filters.pop("tag").strip().casefold()
                    if not tag:
                        raise ValueError("tag must not be empty")
                    normalized["tag"] = tag
                    rows = [row for row in rows if tag in {value.casefold() for value in category_tags(row.get("category"))}]
            if interval:
                for key, value in interval.items():
                    if re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value) is None:
                        raise ValueError(f"{key} must be a local time in HH:MM format")
                earliest = interval.get("departure_time_from", "00:00")
                latest = interval.get("departure_time_to", "23:59")
                if latest < earliest:
                    raise ValueError("Departure time bounds must be ordered within one local day")
                rows = [row for row in rows if row.get("departure_at") and earliest <= row["departure_at"][11:16] <= latest]
            fields = set().union(*(set(r) for r in self.rows[kind])) if self.rows[kind] else set()
            unknown = sorted(set(filters) - fields)
            if unknown:
                raise ValueError(f"Unknown filter fields {unknown}; allowed fields: {sorted(fields)}")
            matches = sorted((r for r in rows if all(r.get(k) == v for k, v in filters.items())), key=lambda r: r["id"])
            offset, limit = args["offset"], args["limit"]
            overview = False
            if model_page:
                limit = min(limit, self.runtime.limits.search_page_size)
                if (kind in self.pilot_filters and kind in {"transport", "stays", "places", "food"}
                        and self.workflow_contract in {"planning_v1", "sequential_pool_v2"}):
                    from .event_contract import enabled
                    from .search_cards import distinct_stays_first, search_index, spread_departures
                    overview = enabled(self.runtime)
                    if overview and kind == "stays":
                        matches = distinct_stays_first(matches)
                    if overview and kind == "transport" and len(matches) > self.runtime.limits.search_page_size:
                        if len({r["direction"] for r in matches}) == 1:
                            matches = spread_departures(matches, self.runtime.limits.search_page_size)
            items = matches[offset:offset+limit]
            query_id = digest({"catalog": self.catalogs[kind], "filters": normalized, "offset": offset, "limit": limit})
            result = {"total": len(matches), "offset": offset, "next_offset": offset + limit if offset + limit < len(matches) else None,
                      "filters": normalized, "query_id": query_id, "items": items}
            if overview and offset == 0 and len(matches) > limit:
                result["index"] = search_index(kind, matches, self.request)
            if kind == "transport" and model_page and self.snapshot_policy == PILOT:
                from .transport_coverage import arrival_gaps
                gaps = arrival_gaps(self, items)
                if gaps:
                    result["arrival_gaps"] = gaps
            if not items:
                result["diagnostic"] = ("Offset is beyond the last result." if matches else
                                        "No exact matches. Review optional filters and keep hard requirements unverified.")
                if not matches and kind == "places" and kind in self.pilot_filters and {"category", "tag"} & normalized.keys():
                    result["filter_guidance"] = {
                        "category": "Use the full category value as saved.",
                        "tag": "Use one saved component, such as museum. Search by city alone to see saved categories and tags.",
                    }
            return result
        if name in {"get_item", "get_reviews"}:
            matches = [r for rows in self.rows.values() for r in rows if r["id"] == args["id"]]
            if len(matches) != 1:
                if name == "get_item" and not matches and "stays" in self.pilot_filters:
                    count = sum(row["original_fields"].get("location_id") == args["id"]
                                for row in self.rows["stays"])
                    if count:
                        self.runtime.counts["errors"] += 1
                        return {"error": "location_id_requires_offer_id", "location_id": args["id"],
                                "matching_offer_count": count,
                                "message": "Use the offer_id from search_stays as id. This location_id is for routing."}
                raise ValueError("Object not found or ambiguous")
            return matches[0] if name == "get_item" else {"id": args["id"], "reviews": matches[0]["reviews"]}
        if name == "ask_user":
            if self.public_profile is not None:
                value = self.simulator.ask(args["topic"], self.runtime)
            else:
                self.runtime.consume("questions")
                value = self.simulator.answer(args) if self.simulator else {"status": "unknown"}
            if value["status"] == "answered":
                self.revealed[args["topic"]] = value["answer"]
            return value
        plan = parse_plan(json.loads(args["plan_json"]))
        if name == "calculate_cost" and not self.snapshot_policy:
            return calculate_cost(self.catalogs, self.request, plan, context=self.context, route_evidence=self.route_evidence)
        value = validate_trip(self.catalogs, self.request, plan, context=self.context, route_evidence=self.route_evidence).to_dict()
        if self.snapshot_policy:
            snapshot = assess_snapshot(self.catalogs, self.request, plan, value, self.snapshot_policy)
            value["snapshot_feasibility"] = snapshot
            if name == "calculate_cost":
                return {**(value["cost"] or {}), "snapshot_feasibility": snapshot}
        raw = json.loads(args["plan_json"])
        self.candidates.append({"plan": raw, "valid": value["exit_code"] == 0})
        if actor == "verification" and value["exit_code"] == 0:
            self.verification_receipts.add(self.verification_key(raw))
        elif actor == "verification" and self.route_evidence and (value.get("snapshot_feasibility", {}).get("status") == "passed"
                                                                   or (not self.snapshot_policy and conditional_issues(raw, value))):
            self.conditional_receipts.add(self.verification_key(raw))
        return value
