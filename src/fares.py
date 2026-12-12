"""Saved HSL fares and date, zone, passenger and ticket-type lookup."""

from dataclasses import dataclass
from datetime import date
from typing import Literal

from .evidence import valid_url
from .schemas import Price, SchemaError, _date, _enum, _integer, _object, _only_keys, _required, _string, parse_price


SINGLE_DURATION = dict(AB=80, BC=80, CD=90, DE=80, ABC=90, BCD=100, CDE=90, ABCD=110, BCDE=100, ABCDE=110)
TICKET_TYPES = {"single", "single_contactless", "day_1", "day_2"}


@dataclass(frozen=True)
class Fare:
    id: str
    operator: str
    ticket_type: Literal["single", "single_contactless", "day_1", "day_2"]
    zones: str
    passenger_type: str
    validity_minutes: int
    price: Price
    valid_from: date
    valid_until: date | None
    additional_info: str | None
    source_url: str
    checked_at: date


def parse_fare(value, path):
    data = _object(value, path)
    _only_keys(data, set(Fare.__dataclass_fields__), path)

    def field(name):
        return _required(data, name, path), f"{path}.{name}"

    zones = _enum(*field("zones"), set(SINGLE_DURATION))
    kind = _enum(*field("ticket_type"), TICKET_TYPES)
    duration = _integer(*field("validity_minutes"), minimum=1)
    expected = {"day_1": 1440, "day_2": 2880}.get(kind, SINGLE_DURATION[zones])
    if duration != expected:
        raise SchemaError(f"{path}.validity_minutes", f"expected {expected} for {kind} {zones}")
    start = _date(*field("valid_from"))
    until, until_path = field("valid_until")
    end = _date(until, until_path) if until is not None else None
    if end is not None and end < start:
        raise SchemaError(f"{path}.valid_until", "precedes valid_from")
    price_data, price_path = field("price")
    _required(_object(price_data, price_path), "amount_minor", price_path)
    price = parse_price(price_data, price_path)
    if (price.price_kind, price.price_unit, price.currency) != ("listed", "adult_ticket", "EUR") or not price.amount_minor:
        raise SchemaError(f"{path}.price", "expected positive published adult EUR fare")
    source = _string(*field("source_url"))
    if not valid_url(source):
        raise SchemaError(f"{path}.source_url", "expected valid HTTP(S) URL")
    return Fare(_string(*field("id")), _enum(*field("operator"), {"HSL"}), kind, zones,
                _enum(*field("passenger_type"), {"adult"}), duration, price, start, end,
                _string(*field("additional_info"), nullable=True), source, _date(*field("checked_at")))


@dataclass(frozen=True)
class FareCatalog:
    items: tuple[Fare, ...]

    def applicable(self, zones: str, travel_date: date, *, passenger_type: str = "adult",
                   ticket_type: str | None = None, required_minutes: int = 0) -> tuple[Fare, ...]:
        """Select products covering the provided zones and validity, without optimizing tickets."""
        if (not isinstance(zones, str) or not zones or not set(zones) <= set("ABCDE")
                or len(zones) != len(set(zones))):
            raise ValueError("Provide distinct HSL zone letters A–E")
        if ticket_type is not None and ticket_type not in TICKET_TYPES:
            raise ValueError("Unknown HSL ticket type")
        if type(travel_date) is not date or type(required_minutes) is not int or required_minutes < 0:
            raise ValueError("Expected travel date and nonnegative duration in minutes")
        return tuple(f for f in self.items if set(zones) <= set(f.zones)
                     and f.valid_from <= travel_date and (f.valid_until is None or travel_date <= f.valid_until)
                     and f.passenger_type == passenger_type and (ticket_type is None or ticket_type == f.ticket_type)
                     and required_minutes <= f.validity_minutes)
