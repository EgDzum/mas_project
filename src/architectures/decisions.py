"""Decision wire contracts for the sequential workflow, before plan materialization."""

from dataclasses import dataclass, field
from datetime import datetime
from typing import Literal

from ..contracts import jsonable
from ..schemas import Scenario


def object_schema(**properties):
    return {"type": "object", "properties": properties, "required": list(properties), "additionalProperties": False}


def array_schema(items, maximum):
    return {"type": "array", "items": items, "maxItems": maximum}


STRING = {"type": "string", "minLength": 1}
ID = {**STRING, "maxLength": 128}
INTEGER = {"type": "integer", "minimum": 1}


def nullable(schema):
    return {"anyOf": [schema, {"type": "null"}]}


def choices(*values):
    return {"type": "string", "enum": list(values)}


def scoped_tools(tools, *, parents=None, own_ids=None, handoffs=None, versions=None, reviewable=None):
    """Narrow wire IDs to the current view. Never modify registry schemas."""
    result = []
    for tool in tools:
        props = tool["parameters"]["properties"].copy()
        if parents and "parent" in props:
            props["parent"] = choices(*parents)
        if own_ids and tool["name"] in ("get_item", "get_reviews"):
            props["id"] = choices(*own_ids)
        if "version" in props:
            ids = reviewable if tool["name"] == "review_candidate" else versions
            if ids:
                props["version"] = choices(*ids)
        if handoffs is not None and "handoff_ids" in props:
            props["handoff_ids"] = (array_schema(choices(*handoffs), 10) if handoffs else array_schema(ID, 0))
        if own_ids is not None and "offer_ids" in props:
            # A search in the same response cannot supply any known IDs yet.
            props["offer_ids"] = (array_schema(choices(*own_ids), 16) if own_ids else array_schema(ID, 0))
        result.append(dict(tool, parameters=dict(tool["parameters"], properties=props)))
    return result


ACTIVITY_KINDS = ("visit", "meal")


def unhandled_luggage(kinds):
    """The occupied room and explicitly booked storage both cover activities."""
    room = stored = False
    for kind in kinds:
        if kind in ("check_in", "check_out"):
            room = kind == "check_in"
        elif kind in ("luggage_drop", "luggage_pickup"):
            stored = kind == "luggage_drop"
        elif kind in ACTIVITY_KINDS and not (room or stored):
            return True
    return False


EVENT_KINDS = ("outbound", "return", "visit", "meal", "transfer", "rest", "buffer",
               "check_in", "check_out", "luggage_drop", "luggage_pickup")
MEALS = ("breakfast", "lunch", "dinner", "snack")
MODES = ("walk", "public_transport", "car")


@dataclass(frozen=True)
class TransportDecision:
    outbound_id: str
    return_id: str


@dataclass(frozen=True)
class StayDecision:
    offer_id: str
    rooms: int


@dataclass(frozen=True)
class ActivityChoice:
    kind: str
    offer_id: str
    date: str
    meal_type: str | None
    booking_id: str | None


@dataclass(frozen=True)
class ActivitiesDecision:
    activities: tuple[ActivityChoice, ...]


@dataclass(frozen=True)
class ItineraryEvent:
    kind: str
    activity_index: int | None
    start_at: datetime | None
    duration_minutes: int | None
    mode: str | None
    route_id: str | None


@dataclass(frozen=True)
class ItineraryDecision:
    events: tuple[ItineraryEvent, ...]


@dataclass(frozen=True)
class JointPlanningDecision:
    transport: TransportDecision
    stay: StayDecision
    activities: ActivitiesDecision
    itinerary: ItineraryDecision


Decision = TransportDecision | StayDecision | ActivitiesDecision | ItineraryDecision

DECISION_SCHEMAS = {
    "transport": object_schema(outbound_id=ID, return_id=ID),
    "stay": object_schema(offer_id=ID, rooms=INTEGER),
    "activities": object_schema(activities=array_schema(object_schema(
        kind=choices(*ACTIVITY_KINDS), offer_id=ID, date={**STRING, "description": "Local date YYYY-MM-DD"},
        meal_type=nullable(choices(*MEALS)), booking_id=nullable(ID)), 20)),
    "itinerary": object_schema(events=array_schema(object_schema(
        kind=choices(*EVENT_KINDS), activity_index=nullable({"type": "integer", "minimum": 0}),
        start_at=nullable({**STRING, "description": "ISO 8601 exact minute with UTC offset"}),
        duration_minutes=nullable({**INTEGER, "maximum": 10080}), mode=nullable(choices(*MODES)), route_id=nullable(ID)), 50)),
}


def joint_submission_schema():
    fields = DECISION_SCHEMAS["itinerary"]["properties"]["events"]["items"]["properties"]
    start = fields["start_at"]["anyOf"][0]
    duration = fields["duration_minutes"]["anyOf"][0]
    variants = [
        object_schema(kind=choices("outbound", "return")),
        object_schema(kind=choices("transfer"), start_at=start, mode=choices(*MODES), route_id=nullable(ID)),
        object_schema(kind=choices("visit", "meal"), start_at=start, duration_minutes=duration,
                      activity_index=fields["activity_index"]["anyOf"][0]),
        object_schema(kind=choices("rest", "check_in", "check_out", "buffer", "luggage_drop", "luggage_pickup"),
                      start_at=start, duration_minutes=duration),
    ]
    decision = object_schema(**{key: spec for key, spec in DECISION_SCHEMAS.items() if key != "itinerary"},
                             itinerary=object_schema(events=array_schema({"anyOf": variants}, 50)))
    return object_schema(status=choices("completed", "insufficient_data"), decision=nullable(decision),
                         unresolved=array_schema(STRING, 10))


def expand_joint_events(data):
    """Translate the smaller wire shape to the existing itinerary contract without making decisions."""
    defaults = dict(activity_index=None, start_at=None, duration_minutes=None, mode=None, route_id=None)
    return {"events": [{**defaults, **row} for row in data["events"]]}


def submission_schema(stage):
    return object_schema(status=choices("completed", "insufficient_data"),
                         decision=nullable(DECISION_SCHEMAS[stage]), unresolved=array_schema(STRING, 10))


@dataclass(frozen=True)
class DecisionIssue:
    code: str
    stage: str
    field: tuple[str | int, ...]
    actual: object
    expected: str
    reference_id: str | None = None
    repairable: bool = True
    details: dict | None = None


@dataclass(frozen=True)
class StageResult:
    stage: str
    status: Literal["completed", "insufficient_data", "invalid_decision", "resource_limit", "provider_error"]
    version: int = 0
    decision: Decision | None = None
    diagnostics: tuple[DecisionIssue, ...] = ()
    unresolved: tuple[str, ...] = ()
    tool_refs: tuple[int, ...] = ()
    partial: dict | None = None


@dataclass
class WorkflowState:
    request: Scenario
    request_version: int
    answers: dict = field(default_factory=dict)
    revealed_preferences: dict = field(default_factory=dict)
    stages: dict[str, StageResult] = field(default_factory=dict)
    itinerary_binding: str | None = None

    def decision(self, stage):
        return self.stages[stage].decision

    def project(self, stage, policy):
        dependencies = {"clarification": (), "transport": (), "stay": ("transport",),
                        "activities": ("transport", "stay"), "itinerary": ("transport", "stay", "activities")}
        request = jsonable(self.request)
        request["budget_minor"] = request.pop("budget_kopecks")
        return {"request_version": self.request_version, "request": request,
                "snapshot_policy": policy, "revealed_preferences": self.revealed_preferences,
                "answers": self.answers, "decisions": {
                    name: {"version": self.stages[name].version, "choice": self.decision(name),
                           "unresolved": self.stages[name].unresolved, "tool_refs": self.stages[name].tool_refs}
                    for name in dependencies[stage]
                }}


class ArgumentIssue(ValueError):
    """A rejected edit has no side effects on the submitted plan or its parent."""

    def __init__(self, message, path, *, code="invalid_arguments", **detail):
        super().__init__(message)
        self.diagnostic = dict(code=code, path=list(path), applied=False, **detail)


def require_shape(name, value, schema):
    issues = schema_issues(name, value, schema)
    if issues:
        issue = issues[0]
        raise ArgumentIssue(f"schema_error: {issue.field}: {issue.expected}", issue.field,
                            code="schema_error", expected=issue.expected,
                            retry="Use JSON objects for supplied parts and literal null for inherited parts."
                            if name == "submit_intent" else "Correct this field and resubmit.")


def schema_issues(stage, value, schema, path=()):
    """Validate the small JSON Schema subset used by the decision contracts."""
    if "anyOf" in schema:
        variants = schema["anyOf"]
        if len(variants) == 2 and variants[1] == {"type": "null"}:
            return [] if value is None else schema_issues(stage, value, variants[0], path)
        for variant in variants:
            kinds = variant.get("properties", {}).get("kind", {}).get("enum", ())
            if isinstance(value, dict) and value.get("kind") in kinds:
                return schema_issues(stage, value, variant, path)
        return [DecisionIssue("invalid_event_variant", stage, path, value,
                              "An event matching one of the specified kinds")]
    kind = schema["type"]
    if isinstance(kind, list):
        if value is None and "null" in kind and None in schema.get("enum", [None]):
            return []
        kind, = (t for t in kind if t != "null")
    expected_type = {"object": dict, "array": list, "string": str, "integer": int}[kind]
    valid = type(value) is expected_type
    if valid and kind == "object":
        properties = schema["properties"]
        failures = [DecisionIssue("unexpected_fields", stage, path, sorted(value.keys() - properties.keys()),
                                  "Only schema fields are accepted")] if value.keys() - properties.keys() else []
        for name, child in properties.items():
            field_path = (*path, name)
            if name in value:
                failures.extend(schema_issues(stage, value[name], child, field_path))
            else:
                failures.append(DecisionIssue("missing_field", stage, field_path, None, "Required field"))
        return failures
    if valid and kind == "array":
        if schema.get("minItems", 0) <= len(value) <= schema.get("maxItems", float("inf")):
            return [issue for i, item in enumerate(value)
                    for issue in schema_issues(stage, item, schema["items"], (*path, i))]
        valid = False
    if valid and kind == "string":
        valid = bool(value.strip()) and schema.get("minLength", 0) <= len(value) <= schema.get("maxLength", float("inf"))
        valid = valid and ("enum" not in schema or value in schema["enum"])
    if valid and kind == "integer":
        valid = schema["minimum"] <= value <= schema.get("maximum", float("inf"))
    return [] if valid else [DecisionIssue("invalid_field", stage, path, value,
                                          f"Expected {schema.get('enum', kind)} within schema bounds")]

