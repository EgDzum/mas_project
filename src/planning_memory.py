"""Public views over observed evidence only. No ranking or automatic tool calls."""
from datetime import datetime, timedelta, time
from zoneinfo import ZoneInfo

from .contracts import digest

FIELDS = {
    "transport": "direction service_date departure_at arrival_at from_id to_id mode availability_status",
    "stays": ("location_id room_type room_capacity_adults check_in_date check_out_date check_in_from "
              "check_out_until breakfast_included free_cancellation luggage_storage_available availability_status"),
    "places": "category duration_minutes opening_hours ticket_required booking_required price_basis",
    "food": "food_type cuisine meal_types duration_minutes opening_hours price_basis reservation_required",
}


def hours(card, days):
    def window(day):
        slots = card["opening_hours"].get(day)
        if not isinstance(slots, list):
            return slots
        return [[value[11:16] if value[:10] == day and value[16:19] == ":00"
                 else value for value in pair] for pair in slots]
    return [window(day) for day in days]


def fact_table(offers, days):
    tables = {}
    for kind, cards in offers.items():
        if not cards:
            continue
        fields = FIELDS[kind].split()
        if any("terminal_km_direct" in c for c in cards.values()):
            fields.append("terminal_km_direct")
        columns = ["seq", "name", "price", "kind", "fees_included", *fields]
        if kind in {"places", "food"}:
            columns.append("location_id")
        rows = {}
        for ref, card in cards.items():
            price = card.get("price") or {}
            row = [card["evidence_seq"], card["name"], price.get("amount"),
                   price.get("kind"), price.get("mandatory_fees_included")]
            for key in fields:
                value = card.get(key)
                if key == "opening_hours":
                    value = hours(card, days)
                if key in {"departure_at", "arrival_at"} and value and value[:10] == card["service_date"]:
                    if value[16:19] == ":00":
                        value = value[11:16]
                row.append(value)
            if kind in {"places", "food"}:
                row.append(card["location_id"])
            rows[ref] = row
        # Factor out only exact invariants. Endpoints may vary within a direction.
        shared = {}
        if len(rows) >= 3:
            for idx in reversed(range(len(columns))):
                key = columns[idx]
                if key not in {"check_in_date", "check_out_date", "availability_status", "fees_included",
                               "kind", "mode", "service_date", "from_id", "to_id"}:
                    continue
                groups = {}
                for ref, row in rows.items():
                    group = cards[ref]["direction"] if kind == "transport" else "all"
                    if group in groups and groups[group] != row[idx]:
                        break
                    groups[group] = row[idx]
                else:
                    for group, value in groups.items():
                        shared.setdefault(group, {})[key] = value
                    for row in rows.values():
                        row.pop(idx)
                    columns.pop(idx)
        tables[kind] = dict(columns=columns, rows=rows, shared=shared)
    return tables


def shared_rows(rows):
    """Return one copy of identical fields. Never conflate absent, null and false."""
    if len(rows) < 2 or any(not isinstance(row, dict) for row in rows):
        return {}, rows
    shared = {key: value for key, value in rows[0].items()
              if key not in {"id", "offer_id", "version", "key"} and
              all(key in row and digest(row[key]) == digest(value) for row in rows[1:])}
    return shared, [{k: v for k, v in row.items() if k not in shared} for row in rows]


def stage_view(task):
    """Preserve parent handles and instance-specific anchors for Food."""
    view = dict(task)
    parents = task.get("parents", {})
    shared, rows = shared_rows(list(parents.values()))
    if shared:
        view.update(shared_parent_fields=shared, parents=dict(zip(parents, rows, strict=True)))
    shared, rows = shared_rows(task.get("offers", []))
    if shared:
        view.update(shared_offer_fields=shared, offers=rows)
    return view


def compact_history(memory):
    """Point to the ordered facts only if the page can be reconstructed exactly."""
    pages = {}
    for kind, table in memory["facts"].items():
        i = table["columns"].index("seq")
        for ref, row in table["rows"].items():
            pages.setdefault(("search_"+kind, row[i]), []).append(ref)
    for row in memory["searches"]["rows"]:
        if row[6] and row[6] == pages.get((row[1], row[0])):
            row[6] = {"fact_seq": row[0]}


def search_history(events):
    """Use result seq as an evidence pointer, including nested transport searches."""
    calls, exact, pages, known = {}, {}, {}, set()
    rows = []
    for event in events:
        if event["kind"] == "tool_call":
            calls[event["seq"]] = event["arguments"]
        if event["kind"] != "tool_result":
            continue
        name, result, seq = event["name"], event["result"], event["seq"]
        if name == "get_item" and "id" in result:
            known.add(result["id"])
        if not name.startswith("search_"):
            continue
        args = calls[event["parent_id"]]
        filters = result.get("filters")
        if "error" in result:
            filters = args.get("filters_json")
        key = digest([name, filters, args.get("offset"), args.get("limit")])
        ids = [r["id"] for r in result.get("items", [])]
        new = len(set(ids) - known)
        page = (name, tuple(ids))
        flags = {}
        if key in exact:
            flags["repeat_of"] = exact[key]
        elif ids and page in pages:
            flags["same_ids_as"] = pages[page]
        if "error" in result:
            flags["error"] = result["error"]
        elif not ids:
            flags["empty"] = True
        elif not new:
            flags["no_new_ids"] = True
        known.update(ids)
        exact.setdefault(key, seq)
        pages.setdefault(page, seq)
        refs = {"ids_from_seq": pages[page]} if ids and pages[page] != seq else ids
        rows.append([seq, name, filters, args.get("offset"), args.get("limit"),
                     result.get("total"), refs, new, result.get("next_offset"), flags])
    return dict(columns="seq tool filters offset limit total ids new next_offset flags".split(), rows=rows)


def window_risk(cards, day, cutoff):
    """Individual opening windows only. No inference about transfers or the whole day."""
    starts, blocked, shorter, unknown = [], [], [], []
    for ref, card in cards.items():
        slots = card["opening_hours"].get(day)
        minutes = card.get("duration_minutes")
        if slots == "closed" or slots == []:
            blocked.append(ref)
        elif not isinstance(slots, list):
            unknown.append(ref)
        else:
            windows = [(datetime.fromisoformat(a), datetime.fromisoformat(b)) for a, b in slots]
            starts.extend(a for a, _ in windows)
            if not any(a + timedelta(minutes=1) <= min(b, cutoff) for a, b in windows):
                blocked.append(ref)
            elif minutes and not any(a + timedelta(minutes=minutes) <= min(b, cutoff) for a, b in windows):
                shorter.append(ref)
    return dict(earliest_seen_open=min(starts).strftime("%H:%M") if starts else None,
                possible_conflict=True if blocked else None if unknown or not cards else False,
                no_open_time=blocked, shorter_possible=shorter, unknown=unknown)


def checkout_risk(request, offers, stay):
    card = offers["stays"].get(stay.offer_id) if stay else None
    if not card or not card.get("check_out_until"):
        return None
    day = request.end_date.isoformat()
    deadline = datetime.combine(request.end_date, time.fromisoformat(card["check_out_until"]),
                                ZoneInfo(request.timezone))
    return dict(stay=stay.offer_id, checkout_must_finish_by=deadline.isoformat(),
                guidance="Allow extra travel and checkout time. Consider the listed stops AFTER checkout.",
                blocked_even_without_travel_or_checkout_minutes={
                    kind: window_risk(offers[kind], day, deadline)["no_open_time"]
                    for kind in ("places", "food")})


def coverage(request, offers, history, selected_return=None):
    day = request.end_date.isoformat()
    rules = request.constraints
    result = dict(last_day=day, visit=rules.activities_on_both_dates or rules.min_visit_minutes_per_day > 0,
                  meal=rules.meals_on_both_dates or bool(rules.required_meals),
                  buffer_minutes=rules.min_departure_buffer_minutes)
    searches = [row for row in history["rows"] if row[1] == "search_transport"]
    read = {(digest(row[2]), row[3]) for row in searches if row[5] is not None}
    result["unread_next_by_seq"] = {str(seq): nxt for seq, _, flt, _, _, _, _, _, nxt, _ in searches
                                    if nxt is not None and (digest(flt), nxt) not in read}
    for direction in ("outbound", "return"):
        rows = [r for r in offers["transport"].values() if r["direction"] == direction]
        times = [r["departure_at"] for r in rows if r.get("departure_at")]
        clocks = [t[11:16] for t in times]
        result[direction] = dict(count=len(rows), first=min(clocks, default=None), last=max(clocks, default=None))
    returns = [datetime.fromisoformat(r["departure_at"]) for r in offers["transport"].values()
               if r["direction"] == "return" and r["service_date"] == day and r.get("departure_at")]
    if returns:
        cutoff = max(returns) - timedelta(minutes=rules.min_departure_buffer_minutes)
        result["latest_cutoff"] = cutoff.strftime("%H:%M") if cutoff.date() == request.end_date else cutoff.isoformat()
        if selected_return:
            ticket = offers["transport"].get(selected_return)
            if ticket and ticket.get("departure_at") and ticket["service_date"] == day:
                cutoff = datetime.fromisoformat(ticket["departure_at"]) - timedelta(
                    minutes=rules.min_departure_buffer_minutes)
                result.update(selected_return=selected_return, selected_cutoff=cutoff.isoformat())
        result["window_check"] = ("Selected return if shown, otherwise latest seen. Each card alone, "
                                  "before travel. If blocked consider later departures via search_transport.")
        risk = {}
        for kind, required in (("places", result["visit"]), ("food", result["meal"])):
            if not required:
                continue
            risk[kind] = window_risk(offers[kind], day, cutoff)
        result["observed_only"] = risk
    return result


def version_view(session, days, rules, versions):
    roots = []
    for ref, (parent, change, status, code) in list(versions.items()):
        draft = session.versions[ref]
        if parent == "root":
            roots.append(ref)
        meal_days = sorted({s.day.isoformat() for s in draft.stops if s.kind == "meal"})
        missing = [k for k, v in (("transport", draft.transport), ("stay", draft.stay),
                                   ("program", draft.stops)) if not v]
        for index, day in enumerate(days, 1):
            stops = [s for s in draft.stops if s.day.isoformat() == day]
            if rules.meals_on_both_dates and day not in meal_days:
                missing.append(f"meal/day{index}")
            if rules.activities_on_both_dates and not any(s.kind == "visit" for s in stops):
                missing.append(f"visit/day{index}")
            if day != days[-1] and sum(s.minutes for s in stops if s.kind == "rest") < rules.min_rest_minutes_per_night:
                missing.append(f"rest/day{index}")
        for k in ("check_in", "check_out"):
            if not any(s.kind == k for s in draft.stops):
                missing.append(k)
        state = session.states.get(ref, {})
        diagnostic = state.get("diagnostic") or {}
        detail = {k: diagnostic[k] for k in ("deficit_minor", "deficit_minutes", "offer_ids", "required")
                  if diagnostic.get(k)}
        versions[ref] = dict(parent=parent, change=change, transport=bool(draft.transport), stay=bool(draft.stay),
                             program=bool(draft.stops), meal_days=meal_days, status=status,
                             issue=code, detail=detail, pending=state.get("pending", []), missing=missing)
    return roots if len(roots) > 1 else []


def record_detail(runtime, actor, request_version, seq, result, view):
    """Compare complete payloads within one request version, never just IDs."""
    ref = result["id"]
    previous = next((e for e in reversed(runtime.events) if e["kind"] == "detail_read"
                     and e["request_version"] == request_version and e["offer"] == ref), None)
    checksum = digest(result)
    changed = previous is None or previous["result_hash"] != checksum
    runtime.event(actor, "detail_read", parent_id=seq, request_version=request_version,
                  offer=ref, first=previous["first"] if previous else seq, last=seq,
                  reads=previous["reads"]+1 if previous else 1, result_hash=checksum,
                  new_facts=changed, view=view)
