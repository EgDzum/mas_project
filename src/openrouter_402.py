"""Allowlisted OpenRouter payment diagnostics. Never serialize the SDK exception."""
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from hashlib import sha256
import math
import re

MAX_RETRIES = 2
IN_FLIGHT = "openrouter_in_flight_budget"
LABELS = {IN_FLIGHT, "openrouter_credits", "openrouter_key_limit", "openrouter_workspace_budget",
          "openrouter_guardrail_budget", "in_flight_budget_exhausted", "weight_exceeds_budget",
          "payment_required", "insufficient_credits", "key_limit_exceeded", "credit_limit_exceeded"}


def delay(value):
    """Retry-After is either delta-seconds or an HTTP date."""
    if not isinstance(value, str):
        return None, None
    value = value.strip()
    if re.fullmatch(r"[0-9]{1,10}", value):
        return value, int(value)
    if re.fullmatch(r"[A-Za-z]{3}, \d{2} [A-Za-z]{3} \d{4} \d{2}:\d{2}:\d{2} GMT", value):
        try:
            seconds = (parsedate_to_datetime(value)-datetime.now(timezone.utc)).total_seconds()
            return value, max(0, math.ceil(seconds))
        except (ValueError, OverflowError, TypeError):
            pass
    return "invalid", None


def payment_details(exc):
    response = getattr(exc, "response", None)
    headers = getattr(response, "headers", {})
    raw, seconds = delay(headers.get("retry-after"))
    try:
        body = response.json()
    except (AttributeError, ValueError, UnicodeError, RecursionError):
        body = None
    error = body.get("error") if isinstance(body, dict) else None
    error = error if isinstance(error, dict) else {}
    meta = error.get("metadata")
    meta = meta if isinstance(meta, dict) else {}
    source = meta.get("limit_source")
    reason = meta.get("reason")
    # No free-form messages, hints, nested provider payloads or arbitrary headers.
    def label(value):
        if value is None:
            return None
        return value if isinstance(value, str) and value in LABELS else "unrecognized"

    code = error.get("code")
    diagnostic = dict(limit_source=label(source), reason=label(reason), error_type=label(meta.get("error_type")),
                      code=code if type(code) is int or code == "402" else None,
                      retry_after=raw, retry_after_seconds=seconds,
                      message_present=bool(error.get("message")), remedy_hint_present=bool(meta.get("remedy_hint")))
    for field, text in (("message", error.get("message")), ("remedy_hint", meta.get("remedy_hint"))):
        if isinstance(text, str):
            diagnostic[field + "_sha256"] = sha256(text.encode("utf-8", errors="replace")).hexdigest()
    for name in ("limit_usd", "used_usd", "remaining_usd", "requested_usd", "available_usd"):
        value = meta.get(name)
        if type(value) in (float, int) and abs(value) < 1e12 and math.isfinite(value):
            diagnostic[name] = value
    for header in ("x-request-id", "x-openrouter-request-id", "cf-ray"):
        value = headers.get(header)
        if value and re.fullmatch(r"(?:req[_-])?[0-9a-fA-F-]{8,64}(?:-[A-Z]{3})?", value):
            diagnostic[header] = value
    # A payment error carrying usage or a generation may still need reconciliation.
    clean = isinstance(body, dict) and not any(k in part for part in (body, error, meta)
                                              for k in ("usage", "choices", "cost", "generation_id"))
    confirmed = (clean and not body.get("id") and code in (402, "402") and source == IN_FLIGHT
                 and reason in (None, "in_flight_budget_exhausted"))
    diagnostic["confirmed_in_flight"] = confirmed
    return diagnostic


def retry_decision(info, attempt, runtime):
    seconds = info["retry_after_seconds"]
    if not info["confirmed_in_flight"]:
        return "unconfirmed"
    # The client checks this delay against the remaining run deadline.
    # OpenRouter can legitimately request 120 seconds even for a single call.
    if seconds is None:
        return "missing_or_invalid_delay"
    if attempt >= MAX_RETRIES:
        return "retry_limit"
    remaining = runtime.limits.llm_attempts - runtime.counts["llm_attempts"]
    if remaining <= 0:
        return "attempt_limit"
    if remaining <= runtime.protected_attempts:
        return "assignment_reserve"
    return "retry"
