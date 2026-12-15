"""Adapt the decision contract to the schema types used by the declaration generators."""

RESULT = ("Decision", "DecisionUnknown", "DecisionInvalid", "DecisionUnavailable")


def decision_types(contract):
    def expand(node):
        ref = node.get("$ref", "")
        if ref.startswith("#/$defs/"):
            return expand(contract["$defs"][ref.split("/")[-1]])
        if ref.startswith("entry.schema.json#/properties/"):
            return {"catalogField": ref.split("/")[-1]}
        if "const" in node:
            value = node["const"]
            if isinstance(value, list):
                return {"tuple": [expand({"const": item}) for item in value]}
            if isinstance(value, dict):
                return {"type": "object", "properties": {k: expand({"const": v}) for k, v in value.items()},
                        "required": list(value)}
        if "properties" in node:
            return {**node, "properties": {key: expand(value) for key, value in node["properties"].items()}}
        if "items" in node:
            return {**node, "items": expand(node["items"])}
        return node

    return {name: expand(contract["$defs"][name]) for name in ("DecisionInput", "DecisionStop", *RESULT)}
