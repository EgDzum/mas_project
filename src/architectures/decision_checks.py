"""Check decision postconditions against the public request and pinned evidence."""

from collections import Counter
from dataclasses import replace
from datetime import date, datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from .decisions import (ActivitiesDecision, ActivityChoice, DecisionIssue, ItineraryDecision,
                        ItineraryEvent, StayDecision, TransportDecision)
from ..routing.evidence import MODES
from ..routing.exceptions import RoutingError
from ..routing.models import RouteStatus


class DecisionChecks:
    def __init__(self, state, registry, *, check_saved_routes=True):
        self.state = state
        self.request = state.request
        self.registry = registry
        self.catalogs = {kind: {item.id: item for item in doc.items} for kind, doc in registry.catalogs.items()}
        self.zone = ZoneInfo(self.request.timezone)
        self.check_saved_routes = check_saved_routes

    def validate(self, stage, data):
        issues = []

        def issue(code, path, actual, expected, ref=None, *, repairable=True, details=None):
            issues.append(DecisionIssue(code, stage, path, actual, expected, ref, repairable, details))

        decision = getattr(self, stage)(data, issue)
        if stage == "activities" and not issues:
            self._activity_coverage(decision.activities, issue)
        return (None if issues else decision), issues

    def _lookup(self, kind, ref, path, issue):
        item = self.catalogs[kind].get(ref)
        if item is None:
            code = "wrong_catalog" if any(ref in rows for rows in self.catalogs.values()) else "unknown_id"
            issue(code, path, ref, f"Existing ID from {kind}", ref)
        elif getattr(item, "availability_status", None) == "unavailable":
            issue("unavailable_offer", path, "unavailable", "Offer not marked unavailable", ref)
        return item

    def _inventory(self, item, keys, count, path, issue):
        for key in keys:
            available = item.source.original_fields.get(key)
            if type(available) is int and available < count:
                issue("insufficient_inventory", path, available, f"At least {count} in inventory", item.id)
                break

    def _cost(self, item, units):
        # This is a quoted-price lower bound, excluding unknown prices and city travel.
        return (item.price.amount_minor or 0) * units if item.price.currency == self.request.currency else 0

    def _budget(self, cost, path, issue):
        budget = self.request.budget_minor
        if budget is not None and cost > budget:
            issue("quoted_budget_exceeded", path, cost, f"Quoted subtotal ≤ {budget} minor units")

    def transport(self, data, issue):
        r = self.request
        pair = []
        for field, direction, day, cities in (
            ("outbound_id", "outbound", r.start_date, (r.origin_city, r.destination_city)),
            ("return_id", "return", r.end_date, (r.destination_city, r.origin_city)),
        ):
            ref = data[field]
            item = self._lookup("transport", ref, (field,), issue)
            if item is None:
                continue
            pair.append(item)
            if item.direction != direction or (item.from_station.city, item.to_station.city) != cities:
                issue("transport_direction", (field,), item.direction, f"{direction}, {cities}", ref)
            if item.service_date != day or (item.departure_at and item.departure_at.astimezone(self.zone).date() != day):
                issue("transport_date", (field,), item.service_date, str(day), ref)
            if not item.departure_at or not item.arrival_at or item.departure_at >= item.arrival_at:
                issue("transport_timetable", (field,), ref, "Known increasing timetable", ref)
            terminal = item.to_station if direction == "outbound" else item.from_station
            self._location(terminal.id, (field,), ref, issue)
            self._inventory(item, ("available_seats", "reported_available_seats"), r.adults, (field,), issue)
        if len(pair) == 2:
            if pair[0].arrival_at and pair[1].departure_at and pair[0].arrival_at >= pair[1].departure_at:
                issue("incompatible_transport_times", ("return_id",), pair[1].departure_at,
                      "Departure after outbound arrival", pair[1].id)
            self._budget(sum(self._cost(item, r.adults) for item in pair), ("return_id",), issue)
        return TransportDecision(**data)

    def _location(self, location_id, path, ref, issue):
        try:
            location = self.registry.route_evidence.locations.resolve(location_id) if location_id else None
        except RoutingError:
            location = None
        if location is None or location.city != self.request.destination_city:
            issue("unknown_location", path, location_id, "Known destination-city physical location", ref)
        return location_id

    def stay(self, data, issue):
        r = self.request
        ref, rooms = data["offer_id"], data["rooms"]
        item = self._lookup("stays", ref, ("offer_id",), issue)
        if item is not None:
            if (item.check_in_date, item.check_out_date, item.city) != (r.start_date, r.end_date, r.destination_city):
                issue("stay_dates", ("offer_id",), [item.check_in_date, item.check_out_date, item.city],
                      "Stay covers scenario city and exact dates", ref)
            if item.room_capacity_adults is None or item.room_capacity_adults * rooms < r.adults:
                issue("stay_capacity", ("offer_id",), item.room_capacity_adults, f"Known capacity for {r.adults} adults", ref)
            if item.requested_adults != r.adults:
                issue("stay_party", ("offer_id",), item.requested_adults, f"Quote for {r.adults} adults", ref)
            if item.requested_rooms != rooms:
                issue("stay_rooms", ("rooms",), rooms, f"Selected offer covers {item.requested_rooms} rooms", ref)
            self._location(item.location_id, ("offer_id",), ref, issue)
            self._inventory(item, ("available_rooms", "reported_available_rooms"), rooms, ("offer_id",), issue)
            if not item.check_in_from or not item.check_out_until:
                issue("stay_time_unknown", ("offer_id",), [item.check_in_from, item.check_out_until],
                      "Known check-in and check-out times", ref)
            transport = self.state.decision("transport")
            subtotal = sum(self._cost(self.catalogs["transport"][id_], r.adults)
                           for id_ in (transport.outbound_id, transport.return_id))
            units = rooms * r.nights if item.price.price_unit == "room_night" else 1
            self._budget(subtotal + self._cost(item, units), ("offer_id",), issue)
        return StayDecision(**data)

    @staticmethod
    def _hours(item, day):
        return next((hours for hours in item.opening_hours if hours.date == day), None)

    @staticmethod
    def _intersection(hours, arrival, cutoff):
        windows = [(max(slot.start_at, arrival or slot.start_at), min(slot.end_at, cutoff or slot.end_at))
                   for slot in hours.intervals]
        return [(start, end) for start, end in windows if start < end]

    @staticmethod
    def _minutes(windows):
        return max(((end.astimezone(timezone.utc) - start.astimezone(timezone.utc)).total_seconds() / 60
                    for start, end in windows), default=0)

    def _activity_window(self, item, day, travel):
        hours = self._hours(item, day)
        minimum = item.recommended_duration_minutes
        if hours is None or hours.status != "open" or minimum is None:
            return None
        rows = self.catalogs["transport"]
        arrival = rows[travel.outbound_id].arrival_at.astimezone(self.zone) if travel else None
        departure = rows[travel.return_id].departure_at.astimezone(self.zone) if travel else None
        buffer = self.request.constraints.min_departure_buffer_minutes if departure else 0
        cutoff = departure - timedelta(minutes=buffer) if departure else None
        available = self._intersection(hours, arrival, cutoff)
        best = self._minutes(available)
        if best >= minimum:
            return {"fits": True}
        legs = []
        if travel and self._minutes(self._intersection(hours, None, None)) >= minimum:
            if arrival and self._minutes(self._intersection(hours, None, cutoff)) >= minimum:
                legs.append("outbound_id")
            if cutoff and self._minutes(self._intersection(hours, arrival, None)) >= minimum:
                legs.append("return_id")
            if not legs:
                legs = ["outbound_id", "return_id"]
        return {"fits": False, "date": day.isoformat(), "offer_id": item.id,
                "opening_hours": [(slot.start_at, slot.end_at) for slot in hours.intervals],
                "minimum_minutes": minimum, "outbound_arrival": arrival, "return_departure": departure,
                "departure_buffer_minutes": buffer, "return_cutoff": cutoff,
                "available_intersections": available, "longest_available_minutes": best,
                "missing_minutes": minimum - best, "transport_decision": travel,
                "transport_stage_version": self.state.stages["transport"].version if travel else None,
                "related_stage": "transport" if legs else None, "affected_transport_fields": legs,
                "classification": "selected_activity_clipped_by_transport" if legs else "activity_window_too_short"}

    def classify_activity_windows(self, raw, issues, evidence):
        """Diagnose the observed offers on a required date without certifying catalog infeasibility."""
        if not any(issue.code == "activity_window_too_short" for issue in issues) or not self.state.stages.get("transport"):
            return issues
        constraints = self.request.constraints
        travel = self.state.decision("transport")
        observed = {card["id"] for page in evidence for card in page.get("items", ()) if "id" in card}
        classified = []
        for issue in issues:
            if issue.code != "activity_window_too_short":
                classified.append(issue)
                continue
            row = raw["activities"][issue.field[1]]
            visit = row["kind"] == "visit"
            exact = visit and row["offer_id"] in constraints.required_place_ids
            required_meal = not visit and row["meal_type"] in constraints.required_meals
            daily = (constraints.activities_on_both_dates or constraints.min_visit_minutes_per_day
                     if visit else constraints.meals_on_both_dates or required_meal)
            if not (exact or daily):
                classified.append(replace(issue, repairable=True))
                continue
            day = date.fromisoformat(row["date"])
            offers = self.catalogs["places" if visit else "food"]
            visible = {row["offer_id"]} if exact else observed & offers.keys()
            windows = {}
            for ref in sorted(visible):
                offer = offers[ref]
                if getattr(offer, "availability_status", None) == "unavailable":
                    continue
                if not visit and (not offer.meal_types or required_meal and row["meal_type"] not in offer.meal_types):
                    continue
                hours = self._hours(offer, day)
                if hours is None or hours.status != "closed":
                    windows[ref] = self._activity_window(offer, day, travel)
            fitting = [ref for ref, window in windows.items() if window and window["fits"]]
            blocked = {ref: window["affected_transport_fields"] for ref, window in windows.items()
                       if window and not window["fits"] and window["affected_transport_fields"]}
            unknown = [ref for ref, window in windows.items() if window is None]
            classification = ("replace_activity" if fitting else "insufficient_evidence" if unknown or not visible else
                              "transport_conflict_for_observed_offers" if blocked else "no_fit_among_observed_offers")
            conflict = classification == "transport_conflict_for_observed_offers"
            # Only revise a bound that clips every observed alternative. Different blocked bounds
            # leave the cause ambiguous and must not trigger the fixed transition.
            affected = sorted(set.intersection(*(set(fields) for fields in blocked.values()))) if conflict else []
            if conflict and not affected:
                classification, conflict = "insufficient_evidence", False
            details = {**issue.details, "classification": classification, "observed_offer_ids": sorted(visible),
                       "fitting_offer_ids": fitting, "unknown_offer_ids": unknown, "transport_blocked_offers": blocked,
                       "blocked_transport_fields": affected, "search_scope": "observed_offers",
                       "related_stage": "transport" if conflict else issue.details["related_stage"]}
            classified.append(replace(issue, details=details, repairable=not conflict))
        return classified

    def activities(self, data, issue):
        selected = tuple(ActivityChoice(**row) for row in data["activities"])
        seen = set()
        r = self.request
        travel = self.state.decision("transport") if "transport" in self.state.stages else None
        for index, choice in enumerate(selected):
            path = ("activities", index)
            try:
                day = date.fromisoformat(choice.date)
                if choice.date != day.isoformat() or not r.start_date <= day <= r.end_date:
                    raise ValueError
            except ValueError:
                issue("activity_date", (*path, "date"), choice.date, "Local date within the trip", choice.offer_id)
                continue
            key = (day, choice.kind, choice.offer_id, choice.meal_type)
            if key in seen:
                issue("duplicate_activity", path, choice.offer_id, "Distinct activity choice", choice.offer_id)
            seen.add(key)
            item = self._lookup("places" if choice.kind == "visit" else "food", choice.offer_id, (*path, "offer_id"), issue)
            if item is None:
                continue
            self._location(item.id, (*path, "offer_id"), item.id, issue)
            hours = self._hours(item, day)
            if not hours or hours.status == "unknown":
                issue("opening_hours_unknown", path, "unknown", "Known opening window", item.id)
            elif hours.status == "closed":
                issue("activity_closed", path, choice.date, "Date with an open window", item.id)
            elif item.recommended_duration_minutes is None:
                issue("duration_unknown", path, None, "Known minimum duration", item.id)
            else:
                window = self._activity_window(item, day, travel)
                if not window["fits"]:
                    issue("activity_window_too_short", path, choice.date,
                          "A confirmed opening interval must fit between arrival and the return buffer", item.id,
                          repairable=not window["affected_transport_fields"], details=window)
            if choice.kind == "visit":
                if choice.meal_type is not None:
                    issue("visit_meal_type", (*path, "meal_type"), choice.meal_type, "null for visits", item.id)
            elif not item.meal_types or choice.meal_type not in item.meal_types:
                issue("meal_type_unavailable", (*path, "meal_type"), choice.meal_type, str(item.meal_types), item.id)
            self._booking(choice, item, day, path, issue)
        if not selected:
            issue("empty_activities", ("activities",), [], "At least one selected activity")
        return ActivitiesDecision(selected)

    def _booking(self, choice, item, day, path, issue):
        required = (item.booking_required if choice.kind == "visit" else
                    item.reservation_required and self.registry.snapshot_policy is None)
        if choice.booking_id is None and not required:
            return
        booking = next((b for b in item.booking_confirmations if b.id == choice.booking_id), None)
        if (booking is None or booking.adults != self.request.adults
                or booking.start_at.astimezone(self.zone).date() != day):
            issue("booking_not_available", (*path, "booking_id"), choice.booking_id,
                  "Saved booking covering the group and chosen date", item.id)

    def _activity_coverage(self, selected, issue):
        visited = {(choice.date, choice.offer_id) for choice in selected if choice.kind == "visit"}
        meals = {(choice.date, choice.meal_type) for choice in selected if choice.kind == "meal"}
        r = self.request
        for place in sorted(set(r.constraints.required_place_ids) - {ref for _, ref in visited}):
            issue("required_visit_missing", ("activities",), None, f"Include required visit {place}", place)
        for i in range((r.end_date - r.start_date).days + 1):
            day = (r.start_date + timedelta(days=i)).isoformat()
            if (r.constraints.activities_on_both_dates or r.constraints.min_visit_minutes_per_day) and not any(
                    d == day for d, _ in visited):
                issue("daily_visit_missing", ("activities",), None, f"Include a visit on {day}")
            if r.constraints.meals_on_both_dates and not any(d == day for d, _ in meals):
                issue("daily_meal_missing", ("activities",), None, f"Include a meal on {day}")
            for meal in r.constraints.required_meals:
                if (day, meal) not in meals:
                    issue("required_meal_missing", ("activities",), None, f"Include {meal} on {day}")

    def itinerary(self, data, issue):
        activities = self.state.decision("activities").activities
        transport = self.state.decision("transport")
        stays = self.state.decision("stay")
        stay = self.catalogs["stays"][stays.offer_id]
        rows = data["events"]
        kinds = [row["kind"] for row in rows]
        required = ("outbound", "check_in", "check_out", "return")
        if any(kinds.count(kind) != 1 for kind in required) or [k for k in kinds if k in required] != list(required):
            issue("itinerary_anchors", ("events",), kinds, "Exactly one outbound, check-in, checkout and return, in order")
        elif kinds[0] != "outbound" or kinds[-1] != "return":
            issue("itinerary_bounds", ("events",), kinds, "Start with outbound and end with return")
        events, locations, times = [], [], []
        used = Counter()
        visit_minutes = Counter()
        for index, row in enumerate(rows):
            path = ("events", index)
            start, end, location = None, None, None
            kind, activity = row["kind"], row["activity_index"]
            if kind in {"outbound", "return"}:
                offer = self.catalogs["transport"][transport.outbound_id if kind == "outbound" else transport.return_id]
                start, end = offer.departure_at, offer.arrival_at
                location = offer.to_station.id if kind == "outbound" else offer.from_station.id
                if row["start_at"] is not None or row["duration_minutes"] is not None:
                    issue("copied_transport_times", path, row, "Transport times and duration are derived")
            else:
                start = self._event_start(row["start_at"], path, issue)
                duration = row["duration_minutes"]
                if start and duration:
                    end = (start.astimezone(timezone.utc) + timedelta(minutes=duration)).astimezone(self.zone)
                if kind in {"visit", "meal", "rest", "buffer"} and duration is None:
                    issue("duration_required", (*path, "duration_minutes"), None, "Positive duration")
                if kind in {"check_in", "check_out", "rest", "luggage_drop", "luggage_pickup"}:
                    location = stay.location_id
                if start and kind == "check_in" and (start.date() != stay.check_in_date or
                                                     start.strftime("%H:%M") < stay.check_in_from):
                    issue("check_in_window", (*path, "start_at"), start, f"{stay.check_in_date} from {stay.check_in_from}")
                if start and kind == "check_out" and (start.date() != stay.check_out_date or
                                                      start.strftime("%H:%M") > stay.check_out_until):
                    issue("check_out_window", (*path, "start_at"), start, f"{stay.check_out_date} by {stay.check_out_until}")
            if kind in {"visit", "meal"}:
                if activity is None or activity >= len(activities) or activities[activity].kind != kind:
                    issue("invalid_activity_index", (*path, "activity_index"), activity, f"Index of selected {kind}")
                else:
                    used[activity] += 1
                    choice = activities[activity]
                    location = choice.offer_id
                    self._activity_timing(choice, start, end, path, issue)
                    if kind == "visit" and start and end:
                        visit_minutes[start.date()] += row["duration_minutes"]
            elif activity is not None:
                issue("unexpected_activity_index", (*path, "activity_index"), activity, "null on this event")
            if kind == "transfer":
                if row["mode"] is None:
                    issue("missing_mode", (*path, "mode"), None, "Select a transfer mode")
                if row["duration_minutes"] is not None:
                    issue("copied_route_duration", (*path, "duration_minutes"), row["duration_minutes"], "null, derived from route")
            elif row["mode"] is not None or row["route_id"] is not None:
                issue("unexpected_route", path, row, "Mode and route ID are only used by transfers")
            event_start = None if kind in {"outbound", "return"} else start
            events.append(ItineraryEvent(**{**row, "start_at": event_start}))
            locations.append(location)
            times.append((start, end))
        if not set(range(len(activities))) <= used.keys() or any(count != 1 for count in used.values()):
            issue("itinerary_activity_coverage", ("events",), dict(used), "Each selected activity scheduled exactly once")
        for offset in range((self.request.end_date - self.request.start_date).days + 1):
            day = self.request.start_date + timedelta(days=offset)
            minimum = self.request.constraints.min_visit_minutes_per_day
            if visit_minutes[day] < minimum:
                issue("daily_visit_duration", ("events",), visit_minutes[day], f"At least {minimum} visit minutes on {day}")
        if len(events) >= 2 and events[-2].kind == "buffer" and events[-1].kind == "return":
            locations[-2] = locations[-1]
        self._itinerary_sequence(events, locations, times, issue)
        return ItineraryDecision(tuple(events))

    def _event_start(self, value, path, issue):
        try:
            start = datetime.fromisoformat(value)
            if "T" not in value or start.utcoffset() is None or start.second or start.microsecond:
                raise ValueError
            local = start.astimezone(self.zone)
            if not self.request.start_date <= local.date() <= self.request.end_date:
                raise ValueError
            return local
        except (ValueError, TypeError):
            issue("event_start", (*path, "start_at"), value, "ISO 8601 exact minute with offset within trip")
            return None

    def _activity_timing(self, choice, start, end, path, issue):
        if not start or not end:
            return
        item = self.catalogs["places" if choice.kind == "visit" else "food"][choice.offer_id]
        hours = self._hours(item, start.date())
        if start.date().isoformat() != choice.date or not hours or not any(
                start >= slot.start_at and end <= slot.end_at for slot in hours.intervals or ()):
            issue("activity_window", (*path, "start_at"), start, f"Within confirmed opening hours on {choice.date}", item.id)
        if (end - start).total_seconds() < item.recommended_duration_minutes * 60:
            issue("activity_duration", (*path, "duration_minutes"), (end - start).total_seconds() / 60,
                  f"At least {item.recommended_duration_minutes} minutes", item.id)
        if choice.booking_id:
            booking = next(b for b in item.booking_confirmations if b.id == choice.booking_id)
            if not booking.start_at <= start <= end <= booking.end_at:
                issue("booking_window", (*path, "start_at"), start, "Within saved booking window", item.id)

    def _itinerary_sequence(self, events, locations, times, issue):
        previous_place = None
        pending_transfer = None
        rest = Counter()
        occupied = False
        for index, event in enumerate(events):
            start, end = times[index]
            path = ("events", index)
            if event.kind == "check_in":
                occupied = True
            if event.kind == "check_out":
                occupied = False
            if event.kind == "rest" and start and end:
                if not occupied:
                    issue("rest_outside_stay", path, event.kind, "Rest between check-in and checkout")
                rest[start.date()] += event.duration_minutes
            if event.kind == "transfer":
                if previous_place is None or pending_transfer is not None:
                    issue("transfer_origin", path, event.kind, "Transfer after a known anchor")
                pending_transfer = index
            elif event.kind == "buffer" and locations[index] is None:
                if pending_transfer is not None:
                    issue("unanchored_buffer", path, None, "Place a buffer at an existing stop or directly before return")
            if locations[index] is not None:
                if pending_transfer is not None:
                    self._transfer(events[pending_transfer], previous_place, locations[index],
                                   start, pending_transfer, issue)
                    pending_transfer = None
                elif previous_place and previous_place != locations[index]:
                    issue("missing_transfer", ("events",), [previous_place, locations[index]], "Explicit transfer between physical points")
                previous_place = locations[index]
            if index and start and times[index-1][0]:
                previous = times[index-1][1] or times[index-1][0]
                if previous.astimezone(timezone.utc) > start.astimezone(timezone.utc):
                    issue("event_order", path, start, f"At or after {previous.isoformat()}")
        if pending_transfer is not None:
            issue("transfer_destination", ("events", pending_transfer), None, "Transfer before a known anchor")
        r = self.request
        for offset in range(r.nights):
            day = r.start_date + timedelta(days=offset)
            if rest[day] < max(r.constraints.min_rest_minutes_per_night, int(r.constraints.rest_required)):
                issue("night_rest_missing", ("events",), rest[day], f"Required rest on {day}")
        if r.constraints.luggage_required:
            kinds = [e.kind for e in events]
            if "luggage_drop" not in kinds or "luggage_pickup" not in kinds or kinds.index("luggage_drop") >= kinds.index("luggage_pickup"):
                issue("luggage_sequence", ("events",), None, "Luggage drop and later pickup")
        if events and events[-1].kind == "return" and r.constraints.min_departure_buffer_minutes:
            i = len(events) - 2
            minimum = r.constraints.min_departure_buffer_minutes
            if self.registry.workflow_contract == "joint_decision":
                previous_end, departure = times[i][1], times[-1][0]
                if i < 0 or previous_end is None or departure is None:
                    return  # The independent check uses materialized route arrival when it is unknown here.
                sufficient_gap = (departure.astimezone(timezone.utc) - previous_end.astimezone(timezone.utc)
                                  >= timedelta(minutes=minimum))
                explicit = any(event.kind == "buffer" and loc == locations[-1] and end == departure
                               and (event.duration_minutes or 0) >= minimum
                               for event, loc, (_, end) in zip(events[:-1], locations[:-1], times[:-1], strict=True))
                if not sufficient_gap and not explicit:
                    issue("departure_buffer", ("events", i), previous_end,
                          f"At least {minimum} minutes after the preceding event, or an explicit terminal buffer "
                          "of that duration ending exactly at return departure", details={
                              "return_departure": departure, "minimum_minutes": minimum})
                return
            if i < 0 or events[i].kind != "buffer" or (events[i].duration_minutes or 0) < minimum:
                issue("departure_buffer", ("events",), None, f"Dedicated buffer of at least {minimum} minutes before return")
            elif times[i][1] and times[i+1][0] and times[i][1] > times[i+1][0]:
                issue("departure_buffer", ("events", i), times[i][1], "Buffer ends by return departure")

    def _transfer(self, event, origin, destination, next_start, index, issue):
        path = ("events", index)
        if origin == destination:
            issue("same_transfer_endpoint", path, origin, "Distinct physical endpoints")
        if event.route_id is None or not self.check_saved_routes:
            return
        try:
            route = self.registry.route_evidence.resolve(event.route_id)
        except RoutingError:
            issue("unknown_route", (*path, "route_id"), event.route_id, "Existing saved route ID", event.route_id)
            return
        if route.status not in {RouteStatus.OK, RouteStatus.WALK_ONLY}:
            issue("infeasible_saved_route", (*path, "route_id"), str(route.status), "Usable saved route", event.route_id)
        if ((route.origin_id, route.destination_id) != (origin, destination)
                or route.requested_mode != MODES.get(event.mode) or route.departure_at != event.start_at
                or (next_start and route.arrival_at and route.arrival_at > next_start)):
            issue("route_mismatch", path, event.route_id, "Saved route matching endpoints, mode and event times", event.route_id)

