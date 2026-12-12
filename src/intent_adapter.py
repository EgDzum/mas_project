"""Lossless conversion from ordered content to internal stop instances."""
from copy import deepcopy
from .contracts import digest, jsonable


def content_schema(decision):
    schema = deepcopy(decision)
    for name in ("stops", "meals"):
        if name in schema["properties"]:
            item = schema["properties"][name]["items"]
            for variant in item.get("anyOf", [item]):
                del variant["properties"]["key"]
                variant["required"].remove("key")
    return schema


def project(value):
    content = deepcopy(value)
    for name in ("stops", "meals"):
        for row in content.get(name, []):
            row.pop("key", None)
    return content


def bind(value, scope, prior=None):
    """Food anchors are exact keys from one immutable parent, never offer IDs."""
    result = deepcopy(value)
    for name in ("stops", "meals"):
        if name not in result:
            continue
        prefix = digest([scope, name, value])[:16]
        anchors = [stop.key for stop in prior.stops] if prior else []
        if name == "meals" and (not prior or len(set(anchors)) != len(anchors) or "return" in anchors):
            raise ValueError("ambiguous_anchors")
        last = -1
        for i, row in enumerate(result[name]):
            if "key" in row:
                raise ValueError("unexpected_technical_key")
            if name == "meals":
                ref = row["before_key"]
                order = anchors + ["return"]
                if ref not in order:
                    raise ValueError(f"unknown_or_stale_anchor: {ref}")
                if order.index(ref) < last:
                    raise ValueError("meals_out_of_anchor_order")
                last = order.index(ref)
            row["key"] = f"{name[0]}-{prefix}-{i+1}"
    if project(result) != value:
        raise ValueError("content_projection_mismatch")
    return result


def semantic_hash(stage, intent):
    data = jsonable(intent)
    return digest([stage, project(data)])
