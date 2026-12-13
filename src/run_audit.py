"""Reconcile sealed planning journals without trusting the displayed score."""
from collections import Counter
import json
from math import isclose

from .contracts import digest, jsonable, read_json


def denied_attempts(events):
    """A limit inside an admitted delegation must not refund the parent."""
    attempts, used, denied = {}, set(), set()
    for event in events:
        kind, parent = event["kind"], event.get("parent_id")
        if kind == "tool_attempt":
            attempts[event["seq"]] = event
        elif kind in {"tool_call", "tool_rejected"}:
            used.add(parent)
        elif kind == "tool_attempt_limit":
            attempt = attempts.get(parent)
            if not attempt or (attempt["actor"], attempt["name"]) != (event["actor"], event["name"]):
                raise ValueError("Unbound tool limit")
            # Older runners recorded the limit immediately after failed admission.
            if event.get("admitted", event["seq"] != parent + 1) is False:
                if parent in denied:
                    raise ValueError("Duplicate tool denial")
                denied.add(parent)
    if used & denied:
        raise ValueError("Denied tool was executed")
    return len(denied)


def verify_journal(directory, manifest, profile, result, details):
    events = [json.loads(line) for line in (directory / "events.jsonl").read_bytes().splitlines()]
    for row in (result, *events):
        if row.get("run_id") != manifest["run_id"]:
            raise ValueError("Mixed run IDs in journal")
    if any(e["seq"] != i for i, e in enumerate(events, 1)):
        raise ValueError("Journal sequence mismatch")
    if any(result.get(key) != manifest[key] for key in ("architecture", "scenario_id", "mode", "snapshot_hash")):
        raise ValueError("Result identity mismatch")
    if digest(read_json(directory / "request.json")) != manifest["request_hash"]:
        raise ValueError("Saved request differs")
    resources = result["resources"]
    if resources["limits"] != manifest["limits"]:
        raise ValueError("Saved limits differ")
    counts = Counter(e["kind"] for e in events)
    if counts["submission"]:
        submissions = [e["submission"] for e in events if e["kind"] == "submission"]
        if (len(submissions) != 1 or submissions[0]["plans"] != details["submitted_plans"]
                or details["selection_v2"] is None):
            raise ValueError("Submission or selection mismatch")
    elif details["submitted_plans"] or result["snapshot_plans"] or result["plans"]:
        raise ValueError("Missing submission evidence")
    answers, allowed = {}, jsonable(profile.answers())
    for event in events:
        if event["kind"] != "tool_result" or event["name"] != "ask_user":
            continue
        reply = event["result"]
        if reply.get("status") not in {"answered", "unknown"}:
            continue
        call = events[event["parent_id"]-1]
        topic = reply["topic"]
        if (call["kind"] != "tool_call" or call["name"] != "ask_user" or call["seq"] >= event["seq"]
                or call["arguments"] != {"topic": topic} or allowed.get(topic) != reply["answer"]
                or (reply["status"] == "answered") != (reply["answer"] is not None)):
            raise ValueError("Invalid disclosure in journal")
        answers[topic] = reply["answer"]
    if (len(answers) != resources["questions"] or
            {k: v for k, v in answers.items() if v is not None} != details["revealed"]):
        raise ValueError("Disclosures differ from actual questions")
    if manifest["mode"] != "real":
        return
    expected = dict(llm_attempts=counts["llm_request"], tools=counts["tool_call"],
                    valhalla_http_attempts=counts["valhalla_http_attempt"],
                    route_cache_hits=counts["route_cache_hit"],
                    invalid_tool_attempts=counts["tool_rejected"] + counts["batch_rejected"],
                    tool_attempts=counts["tool_attempt"] - denied_attempts(events) + counts["batch_rejected"] +
                    sum(e["kind"] == "tool_call" and not e["parent_id"] for e in events))
    requests, replied, ids, outcomes = {}, set(), set(), set()
    logical = 0
    tokens = Counter()
    provider, reserved, estimated = 0., 0., 0.
    price = manifest["pricing"]
    for e in events:
        if e["kind"] == "llm_request":
            logical += int(e["attempt"] == 1)
            requests[e["seq"]] = e
            if (e.get("physical_attempt", len(requests)) != len(requests)
                    or e.get("logical_call", logical) != logical or e["model"] != manifest["model"]["model"]):
                raise ValueError("Invalid LLM attempt sequence")
        if e["kind"] not in {"llm_response", "llm_http_outcome"}:
            continue
        parent = e["parent_id"]
        if parent not in requests or requests[parent]["actor"] != e["actor"]:
            raise ValueError("Orphan LLM outcome")
        if e["kind"] == "llm_http_outcome":
            if e.get("known_usage") or e.get("http_status") in {400, 401, 403, 404, 413, 422, 429}:
                outcomes.add(parent)
            continue
        if parent in replied or not e["response_id"] or e["response_id"] in ids:
            raise ValueError("Duplicate LLM response")
        replied.add(parent)
        ids.add(e["response_id"])
        usage = e.get("usage") or {}
        if "input_tokens" not in usage or "output_tokens" not in usage:
            if resources["token_usage_complete"]:
                raise ValueError("Missing usage in journal")
            continue
        incoming, outgoing = usage["input_tokens"], usage["output_tokens"]
        cached = (usage.get("input_tokens_details") or {}).get("cached_tokens") or 0
        if any(type(n) is not int or n < 0 for n in (incoming, outgoing, cached)) or cached > incoming:
            raise ValueError("Invalid token usage")
        tokens.update(input_tokens=incoming, output_tokens=outgoing, cached_input_tokens=cached)
        for key in ("reasoning_tokens", "visible_output_tokens"):
            tokens[key] += usage.get(key) or 0
        local = ((incoming-cached)*price["input_per_million"] + cached*price["cached_input_per_million"]
                 + outgoing*price["output_per_million"])/1e6
        cost = usage.get("provider_cost_usd")
        provider += cost or 0
        estimated += local
        tokens["provider_cost_reports"] += int(cost is not None)
        reserved += max(local, cost or 0)
    if resources["usage_complete"] and requests.keys() - replied - outcomes:
        raise ValueError("Unaccounted LLM attempt")
    expected["llm_calls"] = logical
    expected.update({k: v for k, v in tokens.items()
                     if k not in resources or resources[k] is not None or k in ("input_tokens", "output_tokens")})
    for key, value in expected.items():
        if resources.get(key, 0) != value:
            raise ValueError("Journal count differs: " + key)
    if resources["usage_complete"] != (resources.get("cost_usd") is not None):
        raise ValueError("Inconsistent cost completeness")
    for key, value in (("cost_usd", reserved), ("reported_provider_cost_usd", provider),
                       ("estimated_cost_usd", estimated)):
        if resources.get(key) is not None and not isclose(value, resources[key], abs_tol=1e-10):
            raise ValueError("Journal cost differs: " + key)
    if "mas_roles" in resources and "llm_accounting" in manifest:
        from .architectures.simple_mas import usage
        roles = usage(events)
        if manifest["architecture"] == "blackboard":
            del roles["coordinator"]
            activations = Counter(e["actor"] for e in events if e["kind"] == "board_activation")
            for role in roles:
                roles[role]["activations"] = activations[role]
        if roles != resources["mas_roles"]:
            raise ValueError("Role totals differ from journal")
