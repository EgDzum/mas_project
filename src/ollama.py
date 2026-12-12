"""Local Ollama chat adapter. Only installed non-cloud tags can be used."""

from __future__ import annotations

import json
import math
import time
from urllib.error import HTTPError, URLError
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .llm import APIUnavailable, OpenAIClient, Reply
from .runtime import LimitExceeded


LOCAL_ENDPOINT = "http://127.0.0.1:11434"
LOCAL_PRICING = dict(input_per_million=0, cached_input_per_million=0, output_per_million=0)


class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


class OllamaClient:
    mode = "real"

    def __init__(self, config):
        self.config = config
        if config.get("provider") != "ollama" or config.get("base_url") != LOCAL_ENDPOINT:
            raise APIUnavailable("Ollama must use the pinned IPv4 loopback endpoint")
        self.model = config.get("model")
        if not isinstance(self.model, str) or not self.model or "cloud" in self.model.lower() or "/" in self.model:
            raise APIUnavailable("An installed local Ollama model tag is required")
        self.context = config.get("num_ctx", 8192)
        self.timeout = config.get("timeout_seconds", 240)
        if type(self.context) is not int or not 1024 <= self.context <= 32768:
            raise ValueError("Invalid local context length")
        if type(self.timeout) not in {int, float} or not math.isfinite(self.timeout) or self.timeout <= 0:
            raise ValueError("Invalid Ollama timeout")
        self.opener = build_opener(ProxyHandler({}), _NoRedirect())
        installed = self.request_json("/api/tags", timeout=min(10, self.timeout)).get("models", [])
        found = next((m for m in installed if m.get("name") == self.model and m.get("size", 0) > 0
                      and not m.get("remote_host") and not m.get("remote_model")), None)
        if found is None:
            raise APIUnavailable(f"Ollama tag {self.model!r} is not installed locally; no pull was attempted")
        self.model_digest = found["digest"]

    def request_json(self, path, payload=None, *, timeout):
        if path not in {"/api/tags", "/api/chat"}:
            raise ValueError("Unsupported local Ollama path")
        data = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8") if payload is not None else None
        req = Request(LOCAL_ENDPOINT + path, data=data, headers={"Content-Type": "application/json"})
        try:
            with self.opener.open(req, timeout=timeout) as response:
                result = json.load(response)
        except HTTPError as exc:
            with exc:
                detail = exc.read(2048).decode("utf-8", errors="replace")
            raise APIUnavailable(f"Local Ollama HTTP {exc.code}: {detail}") from exc
        except (URLError, OSError, ValueError) as exc:
            raise APIUnavailable(f"Local Ollama request failed: {exc}") from exc
        if not isinstance(result, dict) or result.get("error"):
            raise APIUnavailable(f"Invalid local Ollama response: {result}")
        return result

    @staticmethod
    def messages(messages):
        result = OpenAIClient._chat_messages(messages)
        names = {}
        for item in result:
            for call in item.get("tool_calls", []):
                name = call["function"]["name"]
                names[call["id"]] = name
                try:
                    arguments = json.loads(call["function"]["arguments"])
                except json.JSONDecodeError:
                    arguments = {}
                call["function"]["arguments"] = arguments if isinstance(arguments, dict) else {}
            if item["role"] == "tool":
                item["tool_name"] = names[item.pop("tool_call_id")]
        return result

    def generate(self, messages, tools, runtime, actor, schema=None):
        history = self.messages(messages)
        generation = self.config.get("generation", {})
        if set(generation) - {"temperature", "seed", "top_p", "num_thread"}:
            raise ValueError("Unsupported Ollama generation option")
        reservation = len(json.dumps([history, tools, schema], ensure_ascii=False).encode("utf8")) // 3 + 256
        remaining = self.context - reservation
        if remaining < 256:
            runtime.event(actor, "llm_reservation_rejected", budget="context", reason="ollama_context_reservation",
                          context_limit=self.context, estimated_input_tokens=reservation,
                          remaining_output_tokens=remaining, minimum_output_tokens=256)
            raise LimitExceeded("ollama_context_reservation")
        maximum = min(runtime.reserve_llm(reservation, actor=actor), remaining)
        payload = {"model": self.model, "stream": False, "messages": history,
                   "options": {"num_ctx": self.context, "num_predict": maximum, **generation},
                   "keep_alive": self.config.get("keep_alive", "5m")}
        if tools:
            payload["tools"] = OpenAIClient._chat_tools([{k: v for k, v in t.items() if k != "strict"} for t in tools])
            if schema:
                # The structured-output grammar can prevent emitting native tool calls.
                guidance = "Use tools if still needed. If finishing, return one JSON object with this schema: " + json.dumps(schema)
                if history and history[0]["role"] == "system":
                    payload["messages"] = [{**history[0], "content": history[0]["content"] + "\n" + guidance}, *history[1:]]
                else:
                    payload["messages"] = [{"role": "system", "content": guidance}, *history]
        elif schema:
            payload["format"] = schema
        if "think" in self.config:
            payload["think"] = self.config["think"]
        runtime.counts["llm_calls"] += 1
        parent = runtime.event(actor, "llm_request", provider="ollama", transport="native_chat", model=self.model, input=payload,
                               estimated_global_input_tokens=reservation, estimated_context_input_tokens=reservation,
                               context_limit=self.context, remaining_context_output_tokens=remaining)
        started = time.monotonic()
        wall_left = runtime.limits.seconds - (started - runtime.started)
        if wall_left <= 0:
            raise LimitExceeded("wall_time")
        try:
            result = self.request_json("/api/chat", payload, timeout=min(self.timeout, wall_left))
        except APIUnavailable as exc:
            runtime.counts["errors"] += 1
            runtime.event(actor, "llm_error", parent_id=parent, error_type=type(exc).__name__, detail=str(exc))
            raise
        usage = {"input_tokens": result.get("prompt_eval_count"), "output_tokens": result.get("eval_count")}
        runtime.event(actor, "llm_response", parent_id=parent, duration=time.monotonic()-started,
                      model=result.get("model"), usage=usage, status=result.get("done_reason"), raw=result)
        runtime.record_usage(usage)
        message = result.get("message")
        if result.get("done") is not True or not isinstance(message, dict):
            raise APIUnavailable("Ollama returned an incomplete response")
        if result.get("done_reason") == "length":
            raise LimitExceeded("ollama_output_length")
        text = message.get("content") or ""
        if not isinstance(text, str):
            raise APIUnavailable("Ollama content must be text")
        calls = []
        json_fields = {
            tool["name"]: {key for key, spec in tool.get("parameters", {}).get("properties", {}).items()
                           if key.endswith("_json") and spec.get("type") == "string"}
            for tool in tools or ()
        }
        for i, call in enumerate(message.get("tool_calls") or []):
            function = call.get("function") or {}
            arguments = function.get("arguments")
            if not isinstance(function.get("name"), str) or not isinstance(arguments, (str, dict)):
                raise APIUnavailable("Malformed Ollama function call")
            name = function["name"]
            if isinstance(arguments, str):
                try:
                    arguments = json.loads(arguments)
                except json.JSONDecodeError:
                    pass
            if isinstance(arguments, dict):
                encoded = sorted(key for key in json_fields.get(name, ())
                                 if isinstance(arguments.get(key), (dict, list)))
                if encoded:
                    arguments = {**arguments, **{key: json.dumps(arguments[key], ensure_ascii=False) for key in encoded}}
                    runtime.event(actor, "ollama_json_argument_encoding", parent_id=parent, tool=name, fields=encoded)
            calls.append({"type": "function_call", "name": name,
                          "arguments": arguments if isinstance(arguments, str) else json.dumps(arguments, ensure_ascii=False),
                          "call_id": call.get("id") or f"local-{parent}-{i}"})
        output = calls or ([{"role": "assistant", "content": text}] if text else [])
        return Reply(output, text, usage, result.get("model", self.model))
