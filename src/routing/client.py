"""Small JSON HTTP client for the Valhalla API."""

from __future__ import annotations

import json
from base64 import b64encode
from contextlib import contextmanager
from contextvars import ContextVar
from http.client import HTTPException
from hashlib import sha256
from math import isfinite
from time import sleep
from urllib.error import HTTPError, URLError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .exceptions import InvalidRequest, InvalidResponse, RouteNotFound, ServerUnavailable, ValhallaError


routing_meter = ContextVar("routing_meter", default=None)


@contextmanager
def meter_routing(runtime):
    token = routing_meter.set(runtime)
    try:
        yield
    finally:
        routing_meter.reset(token)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _reject_constant(value: str) -> None:
    raise ValueError(f"Invalid JSON constant: {value}")


def _record_response(meter, action, attempt, payload, status, raw, *, truncated=False):
    if meter is not None and meter.path is not None and action in {"route", "sources_to_targets"}:
        meter.event("routing", "valhalla_http_response", action=action, attempt=attempt, request=payload,
                    http_status=status, response_b64=b64encode(raw).decode("ascii"),
                    response_sha256=sha256(raw).hexdigest(), truncated=truncated)


class ValhallaClient:
    def __init__(self, base_url: str = "http://127.0.0.1:8002", *, timeout: float = 10,
                 retries: int = 2, retry_delay: float = 0.1) -> None:
        parts = urlsplit(base_url)
        if (parts.scheme not in {"http", "https"} or not parts.hostname or parts.username is not None
                or parts.query or parts.fragment):
            raise InvalidRequest("base_url must be an HTTP(S) endpoint without credentials, query or fragment")
        if type(timeout) not in (int, float) or not isfinite(timeout) or timeout <= 0:
            raise InvalidRequest("HTTP timeout must be positive and finite")
        if type(retries) is not int or retries < 0 or retries > 5:
            raise InvalidRequest("HTTP retries must be between 0 and 5")
        if type(retry_delay) not in (int, float) or not 0 <= retry_delay <= 5:
            raise InvalidRequest("Retry delay must be between 0 and 5 seconds")
        self.base_url = base_url.rstrip("/")
        self.timeout = timeout
        self.retries = retries
        self.retry_delay = retry_delay
        self._opener = build_opener(ProxyHandler({}), _NoRedirect())

    def request(self, action: str, payload: dict) -> object:
        if action not in {"status", "route", "sources_to_targets", "locate"}:
            raise InvalidRequest(f"Unknown Valhalla action: {action}")
        try:
            data = json.dumps(payload, allow_nan=False).encode("utf-8")
        except (ValueError, TypeError) as exc:
            raise InvalidRequest(f"Invalid Valhalla payload: {exc}") from exc
        request = Request(f"{self.base_url}/{action}", data=data,
                          headers={"Content-Type": "application/json", "Accept": "application/json"})
        for attempt in range(self.retries + 1):
            meter = routing_meter.get()
            timeout = meter.routing_attempt(action, attempt + 1, self.timeout) if meter else self.timeout
            try:
                with self._opener.open(request, timeout=timeout) as response:
                    raw = response.read()
                    status = getattr(response, "status", None)
            except HTTPError as exc:
                with exc:
                    raw = exc.read(65537)
                _record_response(meter, action, attempt + 1, payload, exc.code, raw[:65536],
                                 truncated=len(raw) > 65536)
                raw = raw[:65536]
                if exc.code not in {408, 429, 500, 502, 503, 504}:
                    self._raise_response_error(action, exc.code, raw)
                failure = exc
            except (URLError, OSError, HTTPException) as exc:
                failure = exc
            else:
                _record_response(meter, action, attempt + 1, payload, status, raw)
                try:
                    return json.loads(raw, parse_constant=_reject_constant)
                except (ValueError, UnicodeError) as exc:
                    raise InvalidResponse(f"/{action}: invalid JSON response") from exc
            if attempt < self.retries:
                sleep(min(self.retry_delay * 2**attempt, 5))
        raise ServerUnavailable(f"/{action}: Valhalla unavailable after {self.retries + 1} attempt(s): {failure}") from failure

    @staticmethod
    def _raise_response_error(action: str, status: int, raw: bytes) -> None:
        try:
            parsed = json.loads(raw)
        except (ValueError, UnicodeError):
            parsed = None
        body = parsed if isinstance(parsed, dict) else {}
        error_code = body.get("error_code")
        error_code = error_code if type(error_code) is int else None
        diagnostic = body.get("error")
        message = diagnostic if isinstance(diagnostic, str) else f"HTTP {status}"
        error = RouteNotFound if error_code in {171, 442} else ValhallaError
        raise error(f"/{action}: {message}", http_status=status, error_code=error_code)
