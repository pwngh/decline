"""Cited next steps for a field-qualified code and optional verification result."""

import json
import re
from functools import lru_cache


_REQUIRED = {"processor", "code"}
_ALLOWED = _REQUIRED | {"api", "field", "avs"}
_ENTRY_FIELDS = ("processor", "api", "field", "code", "reason", "errorKind", "audience", "cardStatus")


@lru_cache(maxsize=1)
def _avs_policy(path):
    return json.loads(path.read_text(encoding="utf-8"))["avs"]


def _valid_value(value):
    if not isinstance(value, str) or not 1 <= len(value) <= 128:
        return False
    # The decision endpoint measures strings in UTF-16 code units.
    return value.isascii() or len(value.encode("utf-16-le", errors="surrogatepass")) <= 256


def _invalid(issue):
    return {"error": "invalid_input", "issue": issue}


def _find_entry(request, catalog, lookup):
    processor = request["processor"]
    profiles = [p for p in catalog["processors"] if p["processor"] == processor]
    candidates = [p for p in profiles if "api" not in request or p["api"] == request["api"]]
    if not candidates:
        return _invalid("invalid_lookup")

    field = request.get("field")
    if field is None:
        fields = {name for profile in profiles for name in profile["fields"]}
        if len(fields) != 1:
            return _invalid("field_required")
        field, = fields
    matches = [p for p in candidates if field in p["fields"]]
    if not matches:
        return _invalid("invalid_lookup")
    if len(matches) > 1:
        return _invalid("api_required")
    scope = {"processor": processor, "api": matches[0]["api"], "field": field}
    entry = lookup({**scope, "code": request["code"]}, catalog)
    return _invalid("invalid_lookup") if "error" in entry else entry


def _needs_rules(entry):
    return bool(entry["rules"]) or entry["baseAction"] == "retry"


def field_decision(request, load_catalog, lookup, policy_path):
    if not isinstance(request, dict) or not _REQUIRED <= request.keys() <= _ALLOWED:
        return _invalid("invalid_parameters")
    if not all(_valid_value(value) for value in request.values()):
        return _invalid("invalid_parameters")
    if "avs" in request and not re.fullmatch(r"[A-Z]", request["avs"]):
        return _invalid("invalid_avs")

    catalog = load_catalog()
    entry = _find_entry(request, catalog, lookup)
    if "error" in entry:
        return entry
    if "sources" not in entry:
        return {"reason": "unknown", "dataVersion": entry["dataVersion"]}
    if _needs_rules(entry):
        return {"error": "decision_unavailable"}

    decision = {
        **{key: entry[key] for key in _ENTRY_FIELDS},
        "action": entry["baseAction"], "appliedRules": [], "usedContext": [], "wouldChangeWith": [],
        "staffText": entry["processorText"], "customerText": None,
        "sources": entry["sources"], "dataVersion": entry["dataVersion"],
    }
    if "tested" in entry:
        decision["tested"] = entry["tested"]

    policy = _avs_policy(policy_path)
    supported = (
        entry["processor"] == policy["processor"]
        and entry["api"] == policy["api"]
        and entry["code"] in policy["primaryFields"].get(entry["field"], ())
    )
    if "avs" not in request:
        if supported:
            decision["wouldChangeWith"].append({"field": "avs", "changes": ["staffText", "sources"]})
        return decision
    if not supported:
        return _invalid("unsupported_context")

    avs = lookup({
        "processor": entry["processor"], "api": entry["api"],
        "field": policy["field"], "code": request["avs"],
    }, catalog)
    if "sources" not in avs:
        return _invalid("invalid_avs")
    if _needs_rules(avs):
        return {"error": "decision_unavailable"}

    text = []
    address_error = entry["field"] == policy["errorField"]
    if address_error:
        text.append(policy["errorPrefix"].format(code=entry["code"]))
    observation = policy["observation"].format(code=avs["code"])
    text.extend((entry["processorText"], observation, avs["processorText"]))
    if address_error and avs["reason"] in policy["conflictingReasons"]:
        text.append(policy["conflictText"])
    decision["staffText"] = " ".join(text)
    decision["usedContext"].append("avs")
    for source in avs["sources"]:
        if source not in decision["sources"]:
            decision["sources"].append(source)
    return decision
