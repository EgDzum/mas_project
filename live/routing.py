"""Private Live Mode routing and deterministic offline MOTIS replay."""

from datetime import datetime, timezone, timedelta
from math import isfinite
from zoneinfo import ZoneInfo
from urllib.parse import parse_qsl

from .common import save, load
from .core.contracts import digest
from .core.routing.models import (
    ActualMode,
    RouteStatus,
    RoutingMode,
    RouteRequest,
    RouteResult,
    TransitSegment,
    TransitStop,
    Provenance,
    LocationValidation,
    MatrixCell,
    MatrixResult,
)
from .core.routing.service import RoutingService
from .core.routing.exceptions import (
    RoutingError,
    InvalidRequest,
    InvalidResponse,
    DatasetMismatch,
    RouteNotFound,
    UnsupportedOperation,
    UnknownRoute,
)
from .transitous import Transitous, API, plan_params

UTC = timezone.utc
MODES = {
    RoutingMode.PEDESTRIAN: "WALK",
    RoutingMode.AUTO: "CAR",
    RoutingMode.MULTIMODAL: "TRANSIT",
}
RAIL = {
    "HIGHSPEED_RAIL",
    "LONG_DISTANCE",
    "NIGHT_RAIL",
    "REGIONAL_RAIL",
    "REGIONAL_FAST_RAIL",
    "RAIL",
    "SUBURBAN",
}
VERSION = "motis-v6-live-1"


def point(c, sep=","):
    return f"{c.latitude}{sep}{c.longitude}"


def instant(value):
    dt = datetime.fromisoformat(value)
    if dt.tzinfo is None:
        raise InvalidResponse("MOTIS timestamp without offset")
    return dt.astimezone(UTC)


def local(stop, at):
    return (
        instant(at).astimezone(ZoneInfo(stop["tz"])) if stop.get("tz") else instant(at)
    )


def valid_time(request):
    dt = request.departure_at
    if (
        dt is None
        or dt.second
        or dt.microsecond
        or dt.astimezone(UTC).astimezone(dt.tzinfo).replace(tzinfo=None)
        != dt.replace(tzinfo=None)
    ):
        raise InvalidRequest(
            "Use a valid local departure with an offset and exact minute"
        )
    if request.options.transit_preferences():
        raise UnsupportedOperation(
            "Valhalla preference weights have no MOTIS equivalent"
        )
    return dt


def provenance(receipt):
    # The shared store has legacy field names. No Valhalla build or local graph is claimed.
    return Provenance(None, None, None, None, None, "transitous:" + digest(receipt))


def checked(receipt, request, start, end, mode):
    params = plan_params(point(start), point(end), valid_time(request), mode)
    url, _, query = receipt["url"].partition("?")
    pairs = parse_qsl(query, keep_blank_values=True)
    actual = dict(pairs)
    if mode == "RAIL" and actual.get("numItineraries") == "1":
        params["numItineraries"] = 1  # historic timetable proof
    if mode == "WALK" and "maxDirectTime" not in actual:
        params.pop("maxDirectTime", None)  # historical receipts used the server default
    for k in ("fromPlace", "toPlace"):
        actual[k] = ",".join(str(float(x)) for x in actual[k].split(","))
    if (
        receipt["status"] != 200
        or url != API + "v6/plan"
        or len(pairs) != len(params)
        or actual != {k: str(v) for k, v in params.items()}
    ):
        raise DatasetMismatch("MOTIS request does not match route")
    instant(receipt["checked_at"])
    body = receipt["body"]
    for field, c in (("from", start), ("to", end)):
        if not all(isfinite(body[field][k]) for k in ("lat", "lon")):
            raise InvalidResponse("Invalid coordinates")
        if (
            abs(body[field]["lat"] - c.latitude) > 0.00001
            or abs(body[field]["lon"] - c.longitude) > 0.00001
        ):
            raise DatasetMismatch("MOTIS endpoint mismatch")
    return body


def number(x):
    if type(x) not in (int, float) or not isfinite(x) or x < 0:
        raise InvalidResponse("Missing or negative MOTIS measurement")
    return x


def segment(leg):
    a, b = leg["from"], leg["to"]
    dep, arr = local(a, leg["startTime"]), local(b, leg["endTime"])
    if (
        leg.get("scheduled") is not True
        or leg.get("cancelled")
        or not leg.get("tripId")
        or a.get("cancelled")
        or b.get("cancelled")
        or not a.get("stopId")
        or not b.get("stopId")
        or a.get("pickupType") not in (None, "NORMAL")
        or b.get("dropoffType") not in (None, "NORMAL")
        or dep >= arr
        or instant(a["departure"]) != dep
        or instant(b["arrival"]) != arr
    ):
        raise InvalidResponse("Unverified boarding, cancellation or schedule")
    return TransitSegment(
        leg.get("routeId"),
        leg.get("displayName") or leg.get("routeShortName"),
        None,
        leg["mode"].lower(),
        leg.get("routeType"),
        TransitStop(a["stopId"], a["name"], None, dep, False),
        TransitStop(b["stopId"], b["name"], arr, None, False),
        bool(leg.get("interlineWithPreviousLeg")),
        tuple(s.get("stopId") for s in [a, *leg.get("intermediateStops", []), b]),
        leg.get("agencyId"),
    )


def itinerary(receipt, i, request, start, end, mode):
    departure = valid_time(request)
    t0 = departure.astimezone(UTC)
    first = instant(i["startTime"])
    end_time = instant(i["endTime"])
    if first < t0 or end_time < first or not i["legs"]:
        raise InvalidResponse("Inapplicable itinerary time")
    legs = i["legs"]
    segments = []
    walk = walk_sec = continuous = longest = 0
    lengths = []
    previous = first
    for leg in legs:
        begin, finish = instant(leg["startTime"]), instant(leg["endTime"])
        if (
            begin < previous
            or finish < begin
            or finish > end_time
            or leg.get("cancelled")
        ):
            raise InvalidResponse("Inconsistent MOTIS leg")
        previous = finish
        distance = leg.get("distance")
        lengths.append(None if distance is None else number(distance))
        kind = leg["mode"]
        if mode in ("WALK", "CAR") and kind != mode:
            raise InvalidResponse("Unexpected direct mode")
        if kind == "WALK":
            walk += number(distance)
            continuous += distance
            longest = max(longest, continuous)
            walk_sec += number(leg["duration"])
        else:
            continuous = 0
            if kind != "CAR":
                if mode == "RAIL" and kind not in RAIL | {"SUBWAY", "TRAM", "BUS"}:
                    raise InvalidResponse("Unsupported rail feeder")
                segments.append(segment(leg))
            elif mode != "CAR":
                raise InvalidResponse("Unexpected car leg")
    if previous != end_time or instant(legs[0]["startTime"]) != first:
        raise InvalidResponse("Itinerary and legs disagree")
    if mode == "RAIL":
        # MOTIS rail itineraries may start/end with local transit.
        trains = [n for n, s in enumerate(segments) if s.transport_type.upper() in RAIL]
        if not trains or any(
            s.transport_type.upper() not in RAIL
            for s in segments[trains[0] : trains[-1] + 1]
        ):
            raise InvalidResponse("Missing continuous rail connection")
        if len(trains) < len(segments) and not any(
            s.transport_type.upper()
            in {"HIGHSPEED_RAIL", "LONG_DISTANCE", "NIGHT_RAIL"}
            for s in segments
        ):
            raise InvalidResponse("Unverified main rail leg")
    if mode in ("RAIL", "TRANSIT") and not segments:
        raise InvalidResponse("No transit boarding")
    transfers = max(0, sum(not s.remain_on for s in segments) - 1)
    if transfers != i["transfers"] or segments and segments[0].remain_on:
        raise InvalidResponse("Inconsistent transfers")
    # MOTIS timestamps can be minute-truncated. Include initial waiting once.
    elapsed = (
        max(number(i["duration"]), (end_time - first).total_seconds())
        + (first - t0).total_seconds()
    )
    if elapsed <= 0:
        raise InvalidResponse("Empty route")
    arrival = (t0 + timedelta(seconds=elapsed)).astimezone(
        ZoneInfo(legs[-1]["to"]["tz"]) if legs[-1]["to"].get("tz") else departure.tzinfo
    )
    distance = round(sum(lengths)) if None not in lengths else None
    opts = request.options
    exceeded = any(
        bound is not None and value > bound
        for value, bound in [
            (walk, opts.max_walking_distance_m),
            (longest, opts.max_continuous_walking_distance_m),
            (walk_sec, opts.max_walking_duration_seconds),
        ]
    )
    rid = "route_" + digest(
        [VERSION, request, start, end, mode, digest(receipt), digest(i)]
    )
    return RouteResult(
        rid,
        request.origin_id,
        request.destination_id,
        start,
        end,
        request.mode,
        ActualMode(request.mode.value),
        departure,
        arrival,
        elapsed,
        distance,
        round(walk),
        round(longest),
        walk_sec,
        transfers,
        tuple(segments),
        any(s.transport_type == "ferry" for s in segments),
        provenance(receipt),
        opts,
        RouteStatus.WALKING_LIMIT_EXCEEDED if exceeded else RouteStatus.OK,
        ("transit_distance_not_reported",) if distance is None else (),
        tuple(
            l["legGeometry"]["points"]
            for l in legs
            if l.get("legGeometry", {}).get("points")
        )
        or None,
    )


def parse(receipt, request, start, end, mode, *, screening=None):
    try:
        body = checked(receipt, request, start, end, mode)
        rows = body["direct" if mode in ("WALK", "CAR") else "itineraries"]
        results = []
        for i in rows:
            try:
                route = itinerary(receipt, i, request, start, end, mode)
                if screening is not None:
                    from .boarding import interchanges

                    screening[route.route_id] = interchanges(i["legs"])
                results.append(route)
            except (InvalidResponse, KeyError, ValueError, TypeError):
                continue
        if not results:
            if rows:
                raise InvalidResponse("No complete uncancelled MOTIS evidence")
            raise RouteNotFound(
                f"No MOTIS {mode} route in requested search window",
                http_status=200,
                error_code=None,
            )
        return sorted(
            results,
            key=lambda r: (r.status != RouteStatus.OK, r.duration_seconds, r.transfers),
        )
    except RoutingError:
        raise
    except (KeyError, TypeError, AttributeError, OverflowError, ValueError) as exc:
        raise InvalidResponse("Malformed MOTIS reply") from exc


def archive(store, receipt):
    folder = store.path.parent / "motis"
    folder.mkdir(exist_ok=True)
    file = folder / (digest(receipt) + ".json")
    if not file.exists():
        save(file, receipt)
    if digest(load(file)) != digest(receipt):
        raise DatasetMismatch("Changed MOTIS evidence")


def replay_route(evidence, rid):
    route = evidence.store.get(rid)
    if not route:
        raise UnknownRoute("No saved route")
    evidence.check_provenance(route.provenance)
    key = route.provenance.source.split(":")[1]
    try:
        receipt = load(evidence.store.path.parent / "motis" / (key + ".json"))
    except (OSError, ValueError) as exc:
        raise DatasetMismatch("Missing MOTIS proof") from exc
    if digest(receipt) != key:
        raise DatasetMismatch("Changed MOTIS proof")
    a, b = [
        evidence.locations.resolve(k) for k in (route.origin_id, route.destination_id)
    ]
    if {a.city, b.city} != {evidence.manifest["pilot"]["destination"]}:
        raise DatasetMismatch("Not a city transfer")
    req = RouteRequest(
        a.id, b.id, route.requested_mode, route.departure_at, route.options
    )
    rebuilt = parse(receipt, req, a.coordinates, b.coordinates, MODES[req.mode])[0]
    if digest(rebuilt) != digest(route):
        raise DatasetMismatch("Route normalization differs from evidence")
    return route


class LiveRoutingService:
    """Common planner-facing factory; Valhalla is reused unchanged."""

    @staticmethod
    def open(ds, settings, store, city=None):
        from .region import valhalla
        from .core.routing.store import RouteStore

        if settings.get("provider") == "transitous":
            if ds.manifest["routing"].get("provider") != "transitous":
                raise DatasetMismatch("Wrong provider")
            pilot = ds.manifest["pilot"]
            remote=MotisService(
                ds.locations,
                RouteStore(store),
                client_for(store, settings),
                city or pilot["destination"],
                pilot["timezone"],
            )
            if settings.get("walking") and remote.city==pilot["destination"]:
                remote.walking=valhalla(ds,settings["walking"],store,city)
            return remote
        return valhalla(ds, settings, store, city)


def client_for(store, settings):
    return Transitous(
        online=settings.get("online", False),
        session=store.parent,

    )


class MotisService:
    compare_routes = RoutingService.compare_routes
    get_route_details = RoutingService.get_route_details
    _coordinates = RoutingService._coordinates

    def __init__(self, locations, store, client, city, timezone_name):
        self.locations, self.store, self.client, self.city = (
            locations,
            store,
            client,
            city,
        )
        self.timezone = ZoneInfo(timezone_name)

    def get_route(self, request):
        if hasattr(self,"walking") and request.mode!=RoutingMode.MULTIMODAL:
            return self.walking.get_route(request)
        when = valid_time(request)
        a, b = (
            self._coordinates(request.origin_id),
            self._coordinates(request.destination_id),
        )
        mode = MODES[request.mode]
        if hasattr(self,"walking") and not self.client.online:
            from .core.routing.exceptions import ServerUnavailable
            try:
                receipt=self.client.plan(point(a),point(b),when,mode)
            except ServerUnavailable:
                key=(request.origin_id,request.destination_id,when.isoformat(),mode)
                declined=self.__dict__.setdefault("_declined",set())
                if key in declined:
                    raise
                names=[self.locations.resolve(k).name for k in (request.origin_id, request.destination_id)]
                if input(f"Transitous {names[0]} → {names[1]}, {when}. Request public transport now? [y/N] ").strip().lower()!="y":
                    declined.add(key)
                    raise
                api=Transitous(online=True,session=self.client.session,budget=self.client.budget)
                receipt=api.plan(point(a),point(b),when,mode)
        else:
            receipt = self.client.plan(point(a), point(b), when, mode)
        route = parse(receipt, request, a, b, mode)[0]
        archive(self.store, receipt)
        return self.store.save(route)

    def get_route_matrix(self, origin_ids, destination_ids, mode):
        if hasattr(self,"walking") and mode!=RoutingMode.MULTIMODAL:
            return self.walking.get_route_matrix(origin_ids,destination_ids,mode)
        if mode == RoutingMode.MULTIMODAL:
            raise UnsupportedOperation("No transit matrix")
        if (
            not origin_ids
            or not destination_ids
            or len(origin_ids) * len(destination_ids) > 36
        ):
            raise InvalidRequest("Expected 1–36 street matrix cells")
        reverse = len(origin_ids) > len(destination_ids)
        fixed, many = (
            (destination_ids, origin_ids) if reverse else (origin_ids, destination_ids)
        )
        rows = []
        receipts = []
        for name in fixed:
            receipt = self.client.get(
                "v1/one-to-many",
                dict(
                    one=point(self._coordinates(name), ";"),
                    many=",".join(point(self._coordinates(i), ";") for i in many),
                    arriveBy=str(reverse).lower(),
                    withDistance="true",
                    mode=MODES[mode],
                    max=3600,
                    maxMatchingDistance=50,
                ),
            )
            receipts.append(digest(receipt))
            values = receipt["body"]
            if (
                not isinstance(values, list)
                or len(values) != len(many)
                or any(v is not None and not isinstance(v, dict) for v in values)
            ):
                raise InvalidResponse("Malformed matrix")
            rows.append(
                tuple(
                    MatrixCell(None, None)
                    if not v or v.get("duration") is None
                    else MatrixCell(
                        round(number(v.get("distance"))), number(v["duration"])
                    )
                    for v in values
                )
            )
            archive(self.store, receipt)
        receipt = dict(
            matrix_sources=receipts,
            origin_ids=origin_ids,
            destination_ids=destination_ids,
            mode=mode.value,
        )
        archive(self.store, receipt)
        return MatrixResult(
            tuple(origin_ids),
            tuple(destination_ids),
            mode,
            tuple(zip(*rows)) if reverse else tuple(rows),
            provenance(receipt),
        )

    def validate_location(self, key):
        if hasattr(self,"walking"):
            return self.walking.validate_location(key)
        p = self._coordinates(key)
        # Geocoding is not street snapping. A real plan still requires each actual journey.
        return LocationValidation(
            key,
            p,
            RoutingMode.PEDESTRIAN,
            "geocoded",
            diagnostic="street_access_unchecked",
        )
