"""Transcribe authored test decisions into the current wire format, with identical values."""
from copy import deepcopy
import json


def events(rows):
    for row in rows:
        for key in ("offer_id", "booking_id", "meal_type"):
            row.setdefault(key, None)


def actions(batches):
    batches = deepcopy(batches)
    for batch in batches:
        for name, args in batch:
            if name == "submit_intent" and args.get("program"):
                events(args["program"]["stops"])
            if name == "return_proposal" and any(k.startswith(("hel_place", "hel_food"))
                                                 for k in args.get("offer_ids", [])):
                args["blocks"] = []
    return batches


def replies(script):
    script = deepcopy(script)
    for reply in script:
        for call in reply.output:
            if call.get("name") == "submit_intent":
                args = json.loads(call["arguments"])
                if args.get("program"):
                    events(args["program"]["stops"])
                    call["arguments"] = json.dumps(args)
        if not reply.text:
            continue
        data = json.loads(reply.text)
        for branch in data.get("branches", []):
            value = branch["decision"]
            events(value.get("stops", []))
            for meal in value.get("meals", []):
                meal["kind"] = "meal"
        reply.text = json.dumps(data)
    return script
