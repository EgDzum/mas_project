"""Lazy OpenAI adapter. Constructing a client never performs a request."""
from __future__ import annotations
from dataclasses import dataclass, field
from .runtime import AssignmentReserve, LimitExceeded
from .openrouter_402 import MAX_RETRIES, payment_details, retry_decision
import json
import math
import os
import time


class APIUnavailable(RuntimeError):
    pass


def validate_strict_schema(schema):
    """Check the closed subset emitted by the diagnostic contracts."""
    kinds = {"object", "array", "string", "integer", "number", "boolean", "null"}
    allowed = {"type", "properties", "required", "additionalProperties", "items", "anyOf", "enum",
               "description", "minimum", "maximum", "minLength", "maxLength", "minItems", "maxItems"}

    def visit(node, path, *, root=False):
        if not isinstance(node, dict) or node.keys() - allowed:
            raise APIUnavailable(f"Unsupported structured schema at {path}")
        if "anyOf" in node:
            variants = node["anyOf"]
            if root or "type" in node or not isinstance(variants, list) or not variants:
                raise APIUnavailable(f"Invalid anyOf at {path}")
            for index, variant in enumerate(variants):
                visit(variant, f"{path}.anyOf[{index}]")
            return
        kind = node.get("type")
        types = kind if isinstance(kind, list) else [kind]
        if (not types or any(not isinstance(value, str) or value not in kinds for value in types)
                or (len(types) > 1 and (len(types) != 2 or "null" not in types))
                or (root and kind != "object")):
            raise APIUnavailable(f"Unsupported structured type at {path}")
        if "object" in types:
            properties, required = node.get("properties"), node.get("required")
            if (not isinstance(properties, dict) or not isinstance(required, list) or
                    any(not isinstance(name, str) for name in required) or len(required) != len(properties) or
                    set(required) != set(properties) or node.get("additionalProperties") is not False):
                raise APIUnavailable(f"Structured object must require all fields and close its properties at {path}")
            for name, child in properties.items():
                visit(child, f"{path}.{name}")
        if "array" in types:
            visit(node.get("items"), f"{path}[]")

    visit(schema, "$", root=True)


def _reasoning_projection(message, events, *, require_accounting=False):
    """Estimate only. Keep the actual assistant message and ciphertext intact."""
    details = message.get("reasoning_details")
    if message.get("role") != "assistant" or not isinstance(details, list):
        return message, 0
    projected = [dict(d, data="") if isinstance(d, dict) and d.get("type") == "reasoning.encrypted"
                 and d.get("format") == "openai-responses-v1" and isinstance(d.get("data"), str)
                 else d for d in details]
    if projected == details:
        return message, 0
    accounted = set()
    for event in reversed(events):
        if event["kind"] == "llm_usage_accounted" and event.get("parent_id") is not None:
            accounted.add((event.get("run_id"), event.get("actor"), event["parent_id"]))
        if (event["kind"] != "llm_response" or event.get("provider_upstream") != "OpenAI"
                or event.get("model") not in {"openai/gpt-5.4", "openai/gpt-5.4-2026-03-05"}):
            continue
        usage = event.get("usage") or {}
        tokens, total = usage.get("reasoning_tokens"), usage.get("output_tokens")
        choices = (event.get("raw") or {}).get("choices") or []
        if require_accounting:
            cost = usage.get("provider_cost_usd")
            if ((event.get("run_id"), event.get("actor"), event.get("parent_id")) not in accounted
                    or type(cost) not in (int, float) or not math.isfinite(cost) or cost < 0
                    or type(tokens) is not int or tokens <= 0):
                continue
        if (type(tokens) is int and type(total) is int and 0 <= tokens <= total
                and isinstance(choices, list) and len(choices) == 1 and isinstance(choices[0], dict)
                and isinstance(choices[0].get("message"), dict)
                and choices[0]["message"].get("reasoning_details") == details):
            return dict(message, reasoning_details=projected), tokens
    return message, 0


def input_reservations(payload, encoder=None, *, events=(), verified_cost=False):
    serialized = json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    conservative = len(serialized.encode("utf-8")) + 1024
    estimated = math.ceil(len(encoder.encode_ordinary(serialized)) * 1.25) + 1024 if encoder else conservative
    monetary = max(estimated, conservative)
    if encoder and payload.get("model") == "openai/gpt-5.4" and events:
        # Ciphertext is transport metadata. Only discount previously accounted
        # assistant blocks, charging their originating reasoning usage instead.
        messages, charge = [], 0
        for original in payload.get("messages", []):
            message, tokens = _reasoning_projection(original, events, require_accounting=verified_cost)
            charge += tokens
            messages.append(message)
        if messages != payload.get("messages", []):
            projected = json.dumps(dict(payload, messages=messages), ensure_ascii=False, separators=(",", ":"),
                                   allow_nan=False)
            estimated = min(estimated, math.ceil((len(encoder.encode_ordinary(projected)) + charge) * 1.25) + 1024)
            if verified_cost:
                # Bound every remaining byte as before, plus 125% of the original
                # reasoning tokens on every occurrence, even if already billed.
                bound = len(projected.encode("utf-8")) + 1024 + math.ceil(charge * 1.25)
                monetary = max(estimated, min(monetary, bound))
    return estimated, monetary


def load_tokenizer(name):
    if not name:
        return None
    try:
        import tiktoken
    except ImportError:
        return None
    return tiktoken.get_encoding(name)


@dataclass
class Reply:
    output: list[dict] = field(default_factory=list)
    text: str = ""
    usage: dict | None = None
    model: str = "scripted-test-client"


class ScriptedClient:
    """Explicit test double, never a fallback for real experiments."""
    mode = "test"

    def __init__(self, replies):
        self.replies = iter(replies)
        self.requests = []

    def generate(self, messages, tools, runtime, actor, schema=None):
        runtime.reserve_llm(0)
        runtime.counts["llm_calls"] += 1
        self.requests.append({"messages": json.loads(json.dumps(messages)), "tools": tools, "schema": schema})
        reply = next(self.replies)
        if not isinstance(reply, Reply):
            raise TypeError("Scripted replies must be Reply objects")
        runtime.record_usage(reply.usage or {"input_tokens": 0, "output_tokens": 0})
        runtime.event(actor, "llm_response", mode="test", output=reply.output, text=reply.text, usage=reply.usage)
        return reply


class OpenAIClient:
    mode = "real"

    def __init__(self, config, allow_api=False):
        if not allow_api or not config.get("api_enabled", False):
            raise APIUnavailable("Real API calls are disabled. Supply --allow-api and api_enabled=true only after authorization.")
        if not config.get("model"):
            raise APIUnavailable("Set an exact model ID before real runs")
        provider = config.get("provider", "openai")
        if provider not in {"openai", "openrouter"}:
            raise APIUnavailable("Unsupported LLM provider")
        expected = ({"transport": "chat_completions", "base_url": "https://openrouter.ai/api/v1",
                     "api_key_env": "OPENROUTER_API_KEY"} if provider == "openrouter" else
                    {"transport": "responses", "base_url": None, "api_key_env": "OPENAI_API_KEY"})
        for key, value in expected.items():
            if config.get(key, value) != value:
                raise APIUnavailable(f"Invalid {provider} {key}")
        key_env = expected["api_key_env"]
        api_key = os.environ.get(key_env)
        if not api_key:
            raise APIUnavailable(f"{key_env} is required; no simulated fallback")
        if set(config.get("generation", {})) - {"temperature", "top_p", "reasoning"}:
            raise APIUnavailable("Generation config may only contain temperature, top_p, reasoning")
        timeout = config.get("timeout_seconds", 60)
        if type(timeout) not in (int, float) or not math.isfinite(timeout) or timeout <= 0:
            raise APIUnavailable("timeout_seconds must be positive and finite")
        attempts = config.get("max_attempts", 3)
        backoff = config.get("retry_backoff_seconds", 1)
        if type(attempts) is not int or not 1 <= attempts <= 3:
            raise APIUnavailable("max_attempts must be an integer from one to three")
        if type(backoff) not in (int, float) or not math.isfinite(backoff) or not 0 <= backoff <= 10:
            raise APIUnavailable("retry_backoff_seconds must be finite and between zero and ten")
        routing = config.get("provider_routing", {})
        if provider == "openrouter":
            if set(routing) - {"order", "only", "allow_fallbacks", "require_parameters"}:
                raise APIUnavailable("Unsupported OpenRouter provider routing option")
            if (not isinstance(routing.get("order"), list) or
                    not routing["order"] or not all(isinstance(v, str) and v for v in routing["order"]) or
                    type(routing.get("allow_fallbacks")) is not bool or
                    type(routing.get("require_parameters")) is not bool):
                raise APIUnavailable("OpenRouter routing must explicitly define order, fallbacks and parameter support")
            only = routing.get("only", routing["order"])
            if not isinstance(only, list) or not only or not all(isinstance(v, str) and v for v in only):
                raise APIUnavailable("Invalid OpenRouter provider allowlist")
        try:
            import openai
        except ImportError as exc:
            raise APIUnavailable("Install the api dependency: pip install -e '.[api]'") from exc
        self.sdk = openai
        client_args = {"api_key": api_key, "max_retries": 0, "timeout": timeout}
        if expected["base_url"]:
            client_args["base_url"] = expected["base_url"]
        self.client = openai.OpenAI(**client_args)
        self.config = config
        self.provider = provider
        self.transport = expected["transport"]
        self.encoder = load_tokenizer(config.get("tokenizer"))

    @staticmethod
    def _chat_tools(tools):
        return [{"type": "function", "function": {key: tool[key] for key in
                 ("name", "description", "parameters", "strict") if key in tool}} for tool in tools]

    @staticmethod
    def _chat_messages(messages):
        result = []
        index = 0
        while index < len(messages):
            item = messages[index]
            if item.get("type") == "function_call":
                calls = []
                while index < len(messages) and messages[index].get("type") == "function_call":
                    call = messages[index]
                    calls.append({"id": call["call_id"], "type": "function",
                                  "function": {"name": call["name"], "arguments": call["arguments"]}})
                    index += 1
                previous = item.get("assistant_context", {})
                result.append({"role": "assistant", "content": None, "tool_calls": calls,
                               **{k: previous[k] for k in ("reasoning_details", "reasoning", "content")
                                  if k in previous}})
                continue
            if item.get("type") == "function_call_output":
                result.append({"role": "tool", "tool_call_id": item["call_id"], "content": item["output"]})
            elif item.get("role") in {"system", "user", "assistant"}:
                result.append(item)
            else:
                raise APIUnavailable("Unsupported message shape for OpenRouter chat transport")
            index += 1
        return result

    @staticmethod
    def _chat_usage(usage):
        if not isinstance(usage, dict):
            return None
        details = usage.get("prompt_tokens_details") or {}
        return {"input_tokens": usage.get("prompt_tokens"), "output_tokens": usage.get("completion_tokens"),
                "provider_cost_usd": usage.get("cost"),
                "input_tokens_details": {"cached_tokens": details.get("cached_tokens", 0) if isinstance(details, dict) else None}}

    def payload(self, messages, tools, schema, maximum):
        generation = self.config.get("generation", {})
        if self.transport == "responses":
            args = {"model": self.config["model"], "input": messages, "tools": tools,
                    "max_output_tokens": maximum, "store": False, "truncation": "disabled", **generation}
            if schema:
                args["text"] = {"format": {"type": "json_schema", "name": "result", "strict": True, "schema": schema}}
            return args
        diagnostic = self.config.get("diagnostic_wire_checks", False)
        if diagnostic:
            if schema and tools:
                raise APIUnavailable("Discovery tools and submission schema require separate requests")
            if schema:
                validate_strict_schema(schema)
            for tool in tools:
                validate_strict_schema(tool["parameters"])
        generation = dict(generation)
        extra = {"provider": self.config["provider_routing"]}
        if self.config["model"] == "deepseek/deepseek-v4-pro":
            # Enforce the promotional rate on every request, even after preflight.
            extra["provider"] = dict(extra["provider"], max_price={
                "prompt": 0.20787, "completion": 0.41574, "request": 0})
        if self.config["model"] == "deepseek/deepseek-v4.1-flash-1017":
            extra["provider"] = dict(extra["provider"], max_price={"prompt": .02, "completion": .50, "request": 0})
        if "reasoning" in generation:
            extra["reasoning"] = generation.pop("reasoning")
        args = {"model": self.config["model"], "messages": self._chat_messages(messages),
                "max_tokens": maximum, "stream": False, **generation,
                "extra_body": extra}
        if tools or not diagnostic:
            args["tools"] = self._chat_tools(tools)
        if schema:
            args["response_format"] = {"type": "json_schema", "json_schema": {
                "name": "result", "strict": True, "schema": schema}}
        return args

    def _decode_reply(self, response, value, usage):
        if self.transport == "responses":
            if value.get("status") != "completed":
                raise APIUnavailable("Provider response did not complete")
            return Reply(value.get("output"), response.output_text, usage, value.get("model"))
        choices = value.get("choices")
        if not isinstance(choices, list) or len(choices) != 1 or not isinstance(choices[0], dict):
            raise APIUnavailable("OpenRouter response must contain exactly one choice")
        message = choices[0].get("message") or {}
        finish = choices[0].get("finish_reason")
        if finish not in {"stop", "tool_calls"} or not isinstance(message, dict) or message.get("refusal"):
            raise APIUnavailable(f"OpenRouter did not complete the request ({finish})")
        try:
            output = [{"type": "function_call", "name": call["function"]["name"],
                       "arguments": call["function"]["arguments"], "call_id": call["id"]}
                      for call in message.get("tool_calls") or []]
        except (KeyError, TypeError) as exc:
            raise APIUnavailable("Malformed OpenRouter tool call") from exc
        text = message.get("content") or ""
        if not isinstance(text, str) or any(not all(isinstance(v, str) and v for v in
                                                   (item["name"], item["call_id"], item["arguments"])) for item in output):
            raise APIUnavailable("Malformed OpenRouter message")
        if finish == "tool_calls" and not output:
            raise APIUnavailable("OpenRouter finished with tool_calls but sent none")
        if output and "reasoning" in self.config.get("generation", {}):
            output[0]["assistant_context"] = {k: message[k] for k in ("reasoning_details", "reasoning", "content")
                                              if message.get(k) is not None}
        if text and not output:
            output = [{"role": "assistant", "content": text}]
        return Reply(output, text, usage, value.get("model"))

    def generate(self, messages, tools, runtime, actor, schema=None):
        payload = self.payload(messages, tools, schema, runtime.limits.max_output_tokens)
        wire = {**{k: v for k, v in payload.items() if k != "extra_body"}, **payload.get("extra_body", {})}
        verified = getattr(runtime, "reservation_policy", None) == "verified_reasoning_v1"
        estimated, monetary = input_reservations(wire, self.encoder, events=runtime.events, verified_cost=verified)
        context_bound = monetary
        if verified:
            # Keep the original full-wire context check independent of pricing.
            context_bound = input_reservations(wire, self.encoder)[1]
        output_key = "max_tokens" if self.transport == "chat_completions" else "max_output_tokens"
        context = self.config.get("context_window")
        ceiling = min(runtime.limits.max_output_tokens, self.config.get("max_completion_tokens", runtime.limits.max_output_tokens))
        if context is not None:
            ceiling = min(ceiling, context - context_bound)
            if ceiling <= 0:
                runtime.event(actor, "llm_reservation_rejected", budget="context", reason="context_reservation",
                              context_limit=context, estimated_input_tokens=estimated, monetary_input_tokens=monetary)
                raise LimitExceeded("context_reservation")
        send = self.client.responses.create if self.transport == "responses" else self.client.chat.completions.create
        attempts = self.config.get("max_attempts", 3)
        for attempt in range(max(attempts, MAX_RETRIES+1)):
            maximum = runtime.reserve_llm(estimated, actor=actor, monetary_input_tokens=monetary, output_ceiling=ceiling)
            payload[output_key] = wire[output_key] = maximum
            if attempt == 0:
                runtime.counts["llm_calls"] += 1
            start = time.monotonic()
            stage = next((event["stage"] for event in reversed(runtime.events)
                          if event["actor"] == actor and event["kind"] == "stage"), None)
            parent = runtime.event(actor, "llm_request", attempt=attempt+1, provider=self.provider,
                                   logical_call=runtime.counts["llm_calls"], physical_attempt=runtime.counts["llm_attempts"],
                                   transport=self.transport, model=self.config["model"], input=messages, tools=tools, stage=stage,
                                   schema=schema, payload=wire, estimated_global_input_tokens=estimated,
                                   monetary_input_tokens=monetary, reserved_output_tokens=maximum,
                                   context_input_bound=context_bound,
                                   context_limit=context, tokenizer=self.config.get("tokenizer") if self.encoder else None,
                                   remaining_input_tokens=runtime.limits.input_tokens-runtime.counts["input_tokens"],
                                   remaining_output_tokens=runtime.limits.output_tokens-runtime.counts["output_tokens"],
                                   remaining_cost_usd=None if runtime.limits.cost_usd is None else
                                   runtime.limits.cost_usd-runtime.counts["cost_usd"])
            accounted = False
            try:
                remaining = runtime.limits.seconds - (time.monotonic()-runtime.started)
                if remaining <= 0:
                    raise LimitExceeded("wall_time")
                response = send(**payload, timeout=min(self.config.get("timeout_seconds", 60), remaining))
                value = response.model_dump(mode="json")
                usage = self._chat_usage(value.get("usage")) if self.transport == "chat_completions" else value.get("usage")
                if self.transport == "chat_completions" and usage and "reasoning" in self.config.get("generation", {}):
                    prompt = value["usage"].get("prompt_tokens_details") or {}
                    if isinstance(prompt, dict):
                        usage["input_tokens_details"]["cached_tokens"] = prompt.get("cached_tokens")
                    breakdown = value["usage"].get("completion_tokens_details")
                    reasoning = breakdown.get("reasoning_tokens") if isinstance(breakdown, dict) else None
                    total = usage["output_tokens"]
                    known = type(reasoning) is int and type(total) is int and 0 <= reasoning <= total
                    text_only = known and not (breakdown.get("audio_tokens") or breakdown.get("rejected_prediction_tokens"))
                    usage.update(reasoning_tokens=reasoning if known else None,
                                 visible_output_tokens=total-reasoning if text_only else None)
                decoded, decode_error = None, None
                try:
                    decoded = self._decode_reply(response, value, usage)
                except (APIUnavailable, AttributeError, KeyError, TypeError) as exc:
                    decode_error = exc
                response_id = value.get("id") or getattr(response, "id", None)
                choices = value.get("choices")
                finish = (choices[0].get("finish_reason") if isinstance(choices, list) and choices
                          and isinstance(choices[0], dict) else value.get("status"))
                # Persist the generation ID even if usage or the response shape is invalid.
                runtime.event(actor, "llm_response", parent_id=parent, duration=time.monotonic()-start,
                              response_id=response_id, model=value.get("model"), provider_upstream=value.get("provider"),
                              raw=value, usage=usage, stage=stage, finish_reason=finish, output=decoded.output if decoded else [])
                runtime.record_usage(usage)
                accounted = True
                if self.config.get("diagnostic_wire_checks"):
                    cost = usage.get("provider_cost_usd") if usage else None
                    if type(cost) not in {int, float} or not math.isfinite(cost) or cost < 0:
                        runtime.mark_unknown_usage()
                    runtime.event(actor, "llm_usage_accounted", parent_id=parent, stage=stage,
                                  remaining_input_tokens=runtime.limits.input_tokens-runtime.counts["input_tokens"],
                                  remaining_output_tokens=runtime.limits.output_tokens-runtime.counts["output_tokens"],
                                  remaining_cost_usd=None if runtime.limits.cost_usd is None else
                                  runtime.limits.cost_usd-runtime.counts["cost_usd"])
                    if value.get("model") not in {self.config["model"], self.config.get("upstream_model", self.config["model"])}:
                        raise APIUnavailable("Unexpected OpenRouter model")
                    upstream = value.get("provider")
                    allowed = self.config["provider_routing"]["only"]
                    if self.config["model"] == "deepseek/deepseek-v4-pro" and allowed == ["baidu/fp8"]:
                        allowed = ["baidu"]  # Response reports provider name, routing uses endpoint tag.
                    if self.config["model"] == "deepseek/deepseek-v4.1-flash-1017" and allowed == ["relace/prime"]:
                        allowed = ["relace"]
                    if not isinstance(upstream, str) or upstream.casefold() not in allowed:
                        raise APIUnavailable("Unexpected or unreported OpenRouter upstream")
                if response_id is None:
                    if self.config.get("diagnostic_wire_checks"):
                        raise APIUnavailable("OpenRouter response has no generation ID")
                    raise AttributeError("Provider response has no ID")
                if finish == "length":
                    runtime.event(actor, "generation_stop", parent_id=parent, reason="finish_reason:length")
                    raise LimitExceeded("finish_reason:length")
                if self.config.get("generation", {}).get("reasoning", {}).get("enabled") is False:
                    message = choices[0].get("message") or {}
                    if (not usage or usage.get("reasoning_tokens") != 0
                            or message.get("reasoning") or message.get("reasoning_details")):
                        raise APIUnavailable("Reasoning disabled but zero usage not confirmed")
                if decode_error is not None:
                    raise decode_error
                return decoded
            except LimitExceeded:
                raise
            except Exception as exc:
                runtime.counts["errors"] += 1
                runtime.event(actor, "llm_error", parent_id=parent, error_type=type(exc).__name__, attempt=attempt+1)
                # Only explicit rate rejection / client HTTP rejection establishes
                # no generation. Transport, server and decoding failures may bill.
                status = getattr(exc, "status_code", 0) or 0
                if status == 402 and self.provider == "openrouter":
                    info = payment_details(exc)
                    decision = retry_decision(info, attempt, runtime) if not accounted else "already_accounted"
                    wait = max(1, info["retry_after_seconds"] or 0)
                    if decision == "retry" and time.monotonic()-runtime.started+wait >= runtime.limits.seconds:
                        decision = "wall_time"
                    runtime.event(actor, "llm_http_outcome", parent_id=parent, http_status=402,
                                  error_type=type(exc).__name__, attempt=attempt+1, payment=info,
                                  known_usage=accounted or info["confirmed_in_flight"],
                                  retry_decision=decision, wait_seconds=wait if decision == "retry" else 0)
                    if decision == "retry":
                        time.sleep(wait)
                        # The next iteration rechecks all ceilings and consumes a real attempt.
                        continue
                    if not accounted and not info["confirmed_in_flight"]:
                        runtime.mark_unknown_usage()
                    if decision in {"wall_time", "attempt_limit"}:
                        raise LimitExceeded("wall_time" if decision == "wall_time" else "llm_attempts") from None
                    if decision == "assignment_reserve":
                        raise AssignmentReserve(decision) from None
                    raise APIUnavailable("OpenRouter HTTP 402: " + decision) from None
                runtime.event(actor, "llm_http_outcome", parent_id=parent, http_status=status or None,
                              known_usage=accounted, error_type=type(exc).__name__)
                rejected = isinstance(exc, self.sdk.RateLimitError) or status in {400, 401, 403, 404, 413, 422, 429}
                if not accounted and not rejected:
                    runtime.mark_unknown_usage()
                retryable = isinstance(exc, self.sdk.RateLimitError) and not accounted
                if not retryable or attempt >= attempts-1:
                    raise
                time.sleep(self.config.get("retry_backoff_seconds", 1)*(attempt+1))
