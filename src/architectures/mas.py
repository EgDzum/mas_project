import json
from .common import DOMAIN_TOOLS, PROPOSAL_SCHEMA, session, public_task, SUMMARY_SCHEMA
from ..tools import function

SPECIALISTS = {"transport", "stay", "places", "logistics", "verification"}


class MAS:
    def run(self, client, registry):
        if getattr(registry.runtime, "implementation_version", None) in {"simple_mas_v1", "simple_mas_v2"}:
            from .simple_mas import Team
            return Team(client, registry).run()
        histories = {role: [] for role in SPECIALISTS}
        delegated = set()
        city = registry.route_evidence is not None
        handoffs = {}
        base_task = public_task(registry)
        task = base_task
        properties = {"specialist": {"type": "string", "enum": sorted(SPECIALISTS)}, "task": {"type": "string"}}
        if city:
            properties["handoff_ids"] = {"type": "array", "items": {"type": "string"}, "maxItems": 5,
                                        "description": "IDs of prior specialist results to send with this subtask; use [] if none."}
        delegate = function("delegate", "Assign an addressed subtask; the specialist chooses tools and returns evidence.", properties, list(properties))

        def dispatch(name, args, *, candidates=None, parent_id=None):
            if (not isinstance(args, dict) or set(args) != set(properties) or not isinstance(args["specialist"], str)
                    or args["specialist"] not in SPECIALISTS or not isinstance(args["task"], str)):
                raise ValueError("Invalid addressed subtask")
            ids = args.get("handoff_ids", [])
            if not isinstance(ids, list) or len(ids) > 5 or any(not isinstance(id, str) or id not in handoffs for id in ids):
                raise ValueError("Provide at most five prior handoff IDs")
            registry.runtime.consume("tools")
            role = args["specialist"]
            delegated.add(role)
            parent = registry.runtime.event("coordinator", "delegation", specialist=role, task=args["task"],
                                            handoff_ids=ids, parent_id=parent_id)
            payload = {**base_task, "subtask": args["task"], "revealed_preferences": dict(registry.revealed)}
            if city:
                payload.update(handoffs=[handoffs[id] for id in ids])
                if candidates is not None:
                    payload["candidates"] = candidates
            value = session(client, registry, role, payload, schema=PROPOSAL_SCHEMA if city else SUMMARY_SCHEMA,
                            allowed=DOMAIN_TOOLS[role] | {"ask_user", "get_route_details"} if city else None, history=histories[role])
            if city:
                id = f"proposal-{parent}"
                value = {"handoff_id": id, "specialist": role, **value}
                handoffs[id] = value
            registry.runtime.event(role, "specialist_result", parent_id=parent, result=value)
            return value

        history = []
        def reviewed(plan):
            key = registry.verification_key(plan)
            return key in registry.verification_receipts or (city and key in registry.conditional_receipts)

        while True:
            result = session(client, registry, "coordinator", task, history=history, extra_tools=[delegate], dispatch=dispatch)
            missing = SPECIALISTS-delegated
            if result["status"] != "completed":
                return result
            if missing:
                task = {"instruction": "Before completing, request the missing specialties", "missing": sorted(missing)}
                continue
            unchecked = [p for p in result["plans"] if not reviewed(p)]
            if unchecked:
                instruction = "Validate EACH exact candidate using validate_plan. Do not merely assert verification."
                verification = (dispatch("delegate", {"specialist": "verification", "task": instruction, "handoff_ids": []}, candidates=unchecked)
                                if city else dispatch("delegate", {"specialist": "verification", "task": instruction + " Candidates: " + json.dumps(unchecked)}))
                unchecked = [p for p in result["plans"] if not reviewed(p)]
                if unchecked:
                    task = {"instruction": "Final candidates lack successful verification tool receipts. Repair the issues, then reverify exact repaired candidates.",
                            "candidates": unchecked, "verification_feedback": verification}
                    continue
            return result
