"""Validate recurring local opening hours and resolve calendar-date exceptions."""

from datetime import date, datetime, time, timedelta, timezone
import re

from .schemas import OpeningHours, OpeningInterval, SchemaError


WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
DAY = timedelta(days=1)


def _minutes(value, path, *, end=False):
    if end and value == "24:00":
        return 1440
    if not isinstance(value, str) or not re.fullmatch(r"(?:[01][0-9]|2[0-3]):[0-5][0-9]", value):
        raise SchemaError(path, "expected HH:MM (24:00 is allowed only as the end)")
    return int(value[:2]) * 60 + int(value[3:])


def _periods(value, path):
    if value is None:
        return None
    if not isinstance(value, list):
        raise SchemaError(path, "expected a list of intervals or null")
    periods = []
    for index, pair in enumerate(value):
        label = f"{path}[{index}]"
        if not isinstance(pair, list) or len(pair) != 2:
            raise SchemaError(label, "expected [open, close]")
        start, end = _minutes(pair[0], label), _minutes(pair[1], label, end=True)
        if start == end:
            raise SchemaError(label, "ambiguous zero-length interval")
        periods.append((start, end if end > start else end + 1440))
    return _ordered(periods, path)


def _ordered(periods, path):
    periods = sorted(periods)
    for first, second in zip(periods, periods[1:]):
        if first[1] > second[0]:
            raise SchemaError(path, "overlapping opening intervals")
    return periods


def _on_date(day, minute, zone, path):
    wall = datetime.combine(day, time.min) + timedelta(minutes=minute)
    first, second = wall.replace(tzinfo=zone), wall.replace(tzinfo=zone, fold=1)
    if first.utcoffset() != second.utcoffset():
        raise SchemaError(path, f"ambiguous or nonexistent local time: {wall}")
    return first


def materialize_schedule(value, start, end, zone, path="opening_hours"):
    """Return existing date-specific OpeningHours with half-open intervals."""
    if value is None:
        value = {}
    if not isinstance(value, dict) or set(value) - {"weekly", "exceptions"}:
        raise SchemaError(path, "expected an object containing weekly and/or exceptions")
    weekly, exceptions = value.get("weekly", {}), value.get("exceptions", {})
    if not isinstance(weekly, dict) or not set(weekly) <= set(WEEKDAYS) or not isinstance(exceptions, dict):
        raise SchemaError(path, "invalid weekly keys or exceptions object")
    weekly = {key: _periods(row, f"{path}.weekly.{key}") for key, row in weekly.items()}
    special = {}
    for key, row in exceptions.items():
        try:
            day = date.fromisoformat(key)
            if day.isoformat() != key:
                raise ValueError
        except (ValueError, TypeError) as exc:
            raise SchemaError(path, "exception keys must be YYYY-MM-DD") from exc
        special[day] = _periods(row, f"{path}.exceptions.{key}")

    def effective(day, overrides):
        return overrides.get(day, weekly.get(WEEKDAYS[day.weekday()]))

    def combine(day, overrides):
        today = effective(day, overrides)
        carry = [(0, last - 1440) for _, last in effective(day - DAY, overrides) or ()
                 if last > 1440 and day not in overrides]
        ends = [(first, min(last, 1440) if day + DAY in overrides else last)
                for first, last in today or ()]
        periods = _ordered(carry + ends, f"{path}.{day}")
        merged = []
        for first, last in periods:
            if merged and merged[-1][1] == first:
                merged[-1] = (merged[-1][0], last)
            else:
                merged.append((first, last))
        return today, merged

    # Validate the weekly cycle even for weekdays absent from the pilot range.
    for i in range(7):
        combine(date(2026, 1, 5) + i * DAY, {})
    for day in sorted(special):
        for candidate in (day - DAY, day, day + DAY):
            combine(candidate, special)

    result = []
    for offset in range((end - start).days + 1):
        day = start + offset * DAY
        today, periods = combine(day, special)
        intervals = [OpeningInterval(_on_date(day, a, zone, path), _on_date(day, b, zone, path))
                     for a, b in periods]
        if any(i.start_at.astimezone(timezone.utc) >= i.end_at.astimezone(timezone.utc) for i in intervals):
            raise SchemaError(path, f"invalid absolute interval on {day}")
        result.append(OpeningHours(day, "open" if intervals else "unknown" if today is None else "closed",
                                   intervals if today is not None or intervals else None))
    return result
