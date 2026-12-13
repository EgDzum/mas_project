"""Private live namespace. Fall through to unchanged, relative-import modules."""

from pathlib import Path
import sys
from src import runtime, llm, profiles_v2

sys.modules[__name__ + ".profiles_v2"] = profiles_v2

SOURCE = Path(__file__).resolve().parents[2] / "src"
__path__.append(str(SOURCE))
# Same accounting and exception types as the funded client.
sys.modules[__name__ + ".runtime"] = runtime
sys.modules[__name__ + ".llm"] = llm
from . import schemas

# Only two-decimal currencies. Never reinterpret a currency as another.
schemas.CURRENCIES = set(
    "EUR RUB USD CAD GBP CHF CNY AUD NZD SEK NOK DKK PLN CZK UAH MXN BRL INR TRY SGD HKD AED ZAR THB ILS RON HUF".split()
)

# This module instance is loaded as live.core.schemas only.
from dataclasses import dataclass
from typing import Literal


@dataclass(frozen=True)
class LiveTransport(schemas.TransportItem):
    mode: Literal["train", "bus", "flight"]


_parse_surface = schemas.parse_transport


def parse_transport(value, path):
    if not isinstance(value, dict) or value.get("mode") != "flight":
        return _parse_surface(value, path)
    # Share every non-mode field validator, then construct the actual flight record.
    from dataclasses import fields

    common = _parse_surface(dict(value, mode="train"), path)
    return LiveTransport(
        **{f.name: getattr(common, f.name) for f in fields(common) if f.name != "mode"},
        mode="flight",
    )


schemas.parse_transport = schemas.ITEM_PARSERS["transport"] = parse_transport
