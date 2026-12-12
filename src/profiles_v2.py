"""Versioned research profiles. Only PublicProfile and individual answers cross the planner boundary."""
from copy import deepcopy
from dataclasses import dataclass, field, replace
from enum import StrEnum
from math import isfinite
import re
import unicodedata

VERSION = "helsinki-v2.0"
DICTIONARY = "catalog-tokens-1"
AXES = "CFHPEGM"
ALIASES = {"museums": "museum", "cafés": "cafe", "café": "cafe", "cafes": "cafe",
           "walking": "pedestrian", "walk": "pedestrian", "car": "auto",
           "public transport": "multimodal", "wi-fi": "wifi"}


def normalize(text):
    if type(text) is not str:
        raise ValueError("Expected text token")
    value = " ".join(unicodedata.normalize("NFKC", text).casefold().replace("_", " ").split())
    return ALIASES.get(value, value)


def tokens(value):
    if not value:
        return ()
    values = (value,) if isinstance(value, str) else value
    return tuple(sorted({normalize(t) for v in values for t in re.split(r"[,;|]", v) if t.strip()}))


@dataclass(frozen=True)
class History:
    consent: bool = False
    scope: tuple[str, ...] = ()
    visited: tuple[str, ...] = ()
    liked: tuple[str, ...] = ()
    avoid_repeat: tuple[str, ...] = ()

    def __post_init__(self):
        if type(self.consent) is not bool or not set(self.scope) <= {"topics", "visits"}:
            raise ValueError("Invalid history consent or scope")
        for key in ("scope", "visited", "liked", "avoid_repeat"):
            if not self.consent or (key == "liked" and "topics" not in self.scope) or (
                    key in ("visited", "avoid_repeat") and "visits" not in self.scope):
                object.__setattr__(self, key, ())
            values = getattr(self, key)
            if type(values) is not tuple or any(type(v) is not str or not v.strip() for v in values):
                raise ValueError("Expected immutable history fields")
        if not set(self.avoid_repeat) <= set(self.visited):
            raise ValueError("Repeat avoidance requires a recorded visit")
        object.__setattr__(self, "liked", tokens(self.liked))


def integer(value):
    return type(value) is int and value >= 0


@dataclass(frozen=True)
class PublicProfile:
    themes: tuple[str, ...] = ()
    cuisines: tuple[str, ...] = ()
    formats: tuple[str, ...] = ()
    lodging: tuple[str, ...] = ()
    pace: tuple[tuple[int, int], ...] = ()
    comfortable_minor: int | None = None
    walking: tuple[int, int] | None = None
    city_modes: tuple[str, ...] = ()
    intercity: tuple[str, ...] = ()
    history: History = field(default_factory=History)
    weights: tuple[float, ...] = (1, 1, 1, 1, 1, 1, 1)
    version: str = VERSION

    def __post_init__(self):
        if self.version != VERSION or not isinstance(self.history, History):
            raise ValueError("Invalid profile version or history")
        for key in ("themes", "cuisines", "formats", "lodging", "city_modes", "intercity"):
            values = getattr(self, key)
            if type(values) is not tuple or any(type(x) is not str for x in values):
                raise ValueError("Expected tuple of tokens")
            object.__setattr__(self, key, tokens(values))
        if not set(self.city_modes) <= {"pedestrian", "auto", "multimodal", "osm ferry"} or not set(
                self.intercity) <= {"train", "bus"}:
            raise ValueError("Unknown mode")
        if self.comfortable_minor is not None and not integer(self.comfortable_minor):
            raise ValueError("Expected nonnegative minor units")
        if type(self.pace) is not tuple:
            raise ValueError("Expected daily pace ranges")
        for pair in (*self.pace, *((self.walking,) if self.walking is not None else ())):
            if type(pair) is not tuple or len(pair) != 2 or not all(map(integer, pair)) or not 0 <= pair[0] <= pair[1] or not pair[1]:
                raise ValueError("Invalid minute range")
        if self.walking and self.walking[0] == self.walking[1]:
            raise ValueError("Walking endpoints must differ")
        w = self.weights
        if (type(w) is not tuple or len(w) != len(AXES) or
                any(type(x) not in (int, float) or not isfinite(x) or x < 0 for x in w)
                or not 0 < sum(w) < float("inf")):
            raise ValueError("Expected seven nonnegative weights of positive sum")
        if abs(sum(w)-1) > 1e-14:
            object.__setattr__(self, "weights", tuple(x/sum(w) for x in w))

    def check(self, request):
        if self.comfortable_minor is not None and (
                request.budget_minor is None or self.comfortable_minor >= request.budget_minor):
            raise ValueError("Comfortable expenses must be below budget")
        if self.pace and len(self.pace) != (request.end_date-request.start_date).days + 1:
            raise ValueError("Supply a pace interval per date")
        for v in (*self.themes, *self.history.liked, *self.lodging, *self.formats, *self.cuisines):
            if re.match(r"(hel |station |route |hsl )", v):
                raise ValueError("Offer identifiers are not preference targets")


class Topic(StrEnum):
    CUISINE = "cuisine"
    FORMAT = "format"
    THEME = "theme"
    BREAKFAST = "breakfast"
    CANCELLATION = "cancellation"
    MODE = "city_mode"
    TRAIN = "intercity"
    PACE = "pace"
    WALKING = "walking"
    EXPENSE = "comfortable_minor"


QUESTIONS = {
    Topic.CUISINE: ("Which cuisine do you prefer?", "cuisines"),
    Topic.FORMAT: ("Which dining format do you prefer?", "formats"),
    Topic.THEME: ("Which cultural theme do you prefer?", "themes"),
    Topic.BREAKFAST: ("Is included breakfast a priority?", "breakfast included"),
    Topic.CANCELLATION: ("Is free cancellation a priority?", "free cancellation"),
    Topic.MODE: ("Which city mode do you prefer?", "city_modes"),
    Topic.TRAIN: ("Which intercity mode do you prefer?", "intercity"),
    Topic.PACE: ("What daily visit-minute range is comfortable?", "pace"),
    Topic.WALKING: ("What are your comfortable and undesirable total walking minutes?", "walking"),
    Topic.EXPENSE: ("What trip cost is comfortable in minor currency units?", "comfortable_minor"),
}


def disclose(public, topic, answer):
    key = QUESTIONS[Topic(topic)][1]
    if answer is None:
        return public
    if topic in (Topic.BREAKFAST, Topic.CANCELLATION):
        return replace(public, lodging=public.lodging+(key,)) if answer else public
    if topic == Topic.PACE:
        return replace(public, pace=tuple(tuple(r) for r in answer))
    if topic == Topic.WALKING:
        return replace(public, walking=tuple(answer))
    if topic == Topic.EXPENSE:
        return replace(public, comfortable_minor=answer)
    return replace(public, **{key: (answer,)})


@dataclass(frozen=True)
class PrivateProfile:
    public: PublicProfile
    target: PublicProfile
    allowed: tuple[Topic, ...] = ()
    version: str = VERSION

    def __post_init__(self):
        if (self.version != VERSION or type(self.public) is not PublicProfile or type(self.target) is not PublicProfile
                or type(self.allowed) is not tuple or not all(isinstance(t, Topic) for t in self.allowed)):
            raise ValueError("Invalid v2 profile")
        if self.public.history != self.target.history:
            raise ValueError("History must be explicitly shared within consent scope")
        for name in ("themes", "cuisines", "formats", "lodging", "pace", "comfortable_minor",
                     "walking", "city_modes", "intercity"):
            visible = getattr(self.public, name)
            hidden = getattr(self.target, name)
            if name == "lodging":
                if not set(visible) <= set(hidden):
                    raise ValueError("Inconsistent lodging preferences")
            elif visible not in (None, ()) and visible != hidden:
                raise ValueError("Inconsistent public preference")
        t = self.target
        active = (t.themes or t.history.liked, t.cuisines or t.formats, t.lodging, t.pace,
                  t.comfortable_minor is not None, t.walking, t.city_modes or t.intercity)
        if any(w and not axis for w, axis in zip(t.weights, active)):
            raise ValueError("Missing preference for active private axis")

    def answers(self):
        result = {}
        for topic in self.allowed:
            key = QUESTIONS[topic][1]
            if topic in (Topic.BREAKFAST, Topic.CANCELLATION):
                value = key in self.target.lodging
            else:
                value = getattr(self.target, key)
                if topic not in (Topic.PACE, Topic.WALKING, Topic.EXPENSE):
                    value = value[0] if len(value) == 1 else None
                if topic == Topic.PACE:
                    value = value if len(set(value)) == 1 else None
            if value is not None:
                result[topic.value] = value
        return result


def parse_private(value):
    """Explicit JSON entry point. Legacy weights/answers stay with evaluator v1."""
    if not isinstance(value, dict) or set(value) != {"version", "public", "target", "allowed"} or value["version"] != VERSION:
        raise ValueError("Expected versioned private v2 object")

    def parse(row):
        if not isinstance(row, dict):
            raise ValueError("Expected preferences object")
        data = dict(row)
        history = data.pop("history", {})
        if not isinstance(history, dict):
            raise ValueError("Expected history object")
        def freeze(x):
            return tuple(map(freeze, x)) if isinstance(x, list) else x
        return PublicProfile(**{k: freeze(v) for k, v in data.items()},
                             history=History(**{k: freeze(v) for k, v in history.items()}))

    if not isinstance(value["allowed"], list):
        raise ValueError("Expected array of allowed topics")
    try:
        return PrivateProfile(parse(value["public"]), parse(value["target"]),
                              tuple(Topic(t) for t in value["allowed"]))
    except TypeError as exc:
        raise ValueError("Invalid v2 profile") from exc


def development_profile():
    """Artificial dev participant, never included in the architecture context."""
    public = PublicProfile(themes=("museum", "architecture"), formats=("cafe",), city_modes=("walk",))
    target = replace(public, pace=((0, 90),)*2, walking=(45, 90), comfortable_minor=45000,
                     lodging=("breakfast included",), cuisines=("Finnish",))
    return PrivateProfile(public, target, (Topic.BREAKFAST, Topic.CANCELLATION, Topic.PACE,
                                           Topic.WALKING, Topic.CUISINE, Topic.EXPENSE))


class AtomicSimulator:
    def __init__(self, profile):
        self.public = profile.public
        self.__answers = profile.answers()
        self.__cache = {}

    def ask(self, topic, runtime):
        from .contracts import jsonable
        with runtime.lock:
            if topic in self.__cache:
                return {**deepcopy(self.__cache[topic]), "already_answered": True}
            runtime.consume("questions")
            value = self.__answers.get(topic)
            self.public = disclose(self.public, topic, value)
            reply = dict(topic=topic, question=QUESTIONS[topic][0], answer=jsonable(value),
                         status="unknown" if value is None else "answered")
            self.__cache[topic] = reply
            return deepcopy(reply)


def discrimination(scores):
    """Rows are possible answers, columns are public scores on the same frozen pool."""
    if len(scores) < 2 or len(scores[0]) < 2:
        return 0.0
    rows = []
    for row in scores:
        if len(row) != len(scores[0]) or not all(isfinite(x) for x in row):
            raise ValueError("Expected a finite rectangular score matrix")
        n = row.count(max(row))
        rows.append([int(x == max(row))/n for x in row])
    return sum(sum((x-sum(col)/len(col))**2 for x in col) for col in zip(*rows))/len(rows)
