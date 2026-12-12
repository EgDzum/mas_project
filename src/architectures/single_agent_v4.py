"""One autonomous conversation with optional multi-part submissions."""
from . import single_agent_v2 as base
from . import single_agent_v3 as prior


def definitions(registry):
    tools = prior.definitions(registry)
    tools.extend(t for t in registry.definitions if t["name"] == "submit_intent")
    for tool in tools:
        if tool["name"] == "ask_user":
            tool["description"] = "Ask one useful preference topic. Never repeat an answered topic."
        if tool["name"].startswith("set_"):
            tool["description"] = "Replace this part in a child of parent."
    return tools


class Progress(prior.Progress):
    prompt = "single_agent_v4.txt"
    tools = staticmethod(definitions)

    @staticmethod
    def memory(registry):
        data = prior.Progress.memory(registry)
        reads = {}
        for event in registry.runtime.events:
            if event["kind"] == "detail_read" and event["request_version"] == registry.request_version:
                reads[event["offer"]] = [event["first"], event["last"], event["reads"],
                                         event["result_hash"][:12], event["new_facts"]]
        if reads:
            data["details"] = dict(request_version=registry.request_version,
                                   columns=["first", "last", "reads", "sha256_prefix", "new_facts"], rows=reads)
        for version in data["versions"].values():
            change = version["change"]
            if isinstance(change, dict) and "program" in change:
                program = change["program"]
                change["program"] = [[s["day"], s["kind"], s.get("offer_id"), s.get("meal_type"),
                                      s["minutes"], s["mode"]] for s in program["stops"]] + [program["return_mode"]]
        return data

    @staticmethod
    def view(rt, name, result):
        if name == "get_item" and "id" in result:
            read = rt.events[-1]
            response = dict(id=result["id"], already_read=read["reads"] > 1, new_facts=read["new_facts"],
                            first=read["first"], last=read["last"])
            if read["new_facts"] or read["view"] == "full":
                response["detail"] = result
            else:
                response["unchanged"] = True
            return response
        if name == "submit_intent":
            if "error" in result:
                return dict(result, issue=result.get("message", "").split(":")[0])
            return prior.Progress.view(rt, "schedule_state", result)
        return prior.Progress.view(rt, name, result)


def run(client, registry):
    return base.run(client, registry, progress=Progress)
