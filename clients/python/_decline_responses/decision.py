"""Cited next steps for a field-qualified code and optional verification result."""

import re
from copy import deepcopy


_REQUIRED = {"processor", "code"}
_ALLOWED = _REQUIRED | {"api", "field", "avs"}
_ENTRY_FIELDS = ("processor", "api", "field", "code", "reason", "errorKind", "audience", "cardStatus")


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


def field_decision(request, load_catalog, lookup, load_policy):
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
    policy = load_policy()
    decision = _base_decision(entry, policy)
    if "error" in decision or "avs" not in request:
        return decision
    if not _supports_avs(entry, policy):
        return _invalid("unsupported_context")
    avs = lookup({
        "processor": entry["processor"], "api": entry["api"],
        "field": policy["field"], "code": request["avs"],
    }, catalog)
    if "sources" not in avs:
        return _invalid("invalid_avs")
    return _apply_avs(decision, entry, avs, policy)


def response_decision(report, load_policy):
    """Describe the inspected primary field, retaining every signal and its scope."""
    if "error" in report:
        return report
    stops = []
    for index, signal in enumerate(report["signals"]):
        action = signal["result"].get("baseAction")
        if action in ("stop", "stop_recurring"):
            stops.append({"signalIndex": index, "action": action})
    primary = report["primary"]
    if primary is None:
        return {"primaryDecision": None, "stops": stops, "report": report}

    policy = load_policy()
    decision = _base_decision(primary, policy)
    if "error" not in decision and _supports_avs(primary, policy):
        observations = [s["result"] for s in report["signals"] if s["field"] == policy["field"]]
        if len(observations) == 1 and "sources" in observations[0]:
            decision = _apply_avs(decision, primary, observations[0], policy)
    return {"primaryDecision": decision, "stops": stops, "report": report}


def _supports_avs(entry, policy):
    return (
        entry["processor"] == policy["processor"]
        and entry["api"] == policy["api"]
        and entry["code"] in policy["primaryFields"].get(entry["field"], ())
    )


def _base_decision(entry, policy):
    if _needs_rules(entry):
        return {"error": "decision_unavailable"}
    decision = {
        **{key: entry[key] for key in _ENTRY_FIELDS},
        "action": entry["baseAction"], "usedContext": [], "wouldChangeWith": [],
        "staffText": entry["processorText"],
        "sources": deepcopy(entry["sources"]), "dataVersion": entry["dataVersion"],
    }
    for key in ("processorDeclineType", "networkDeclineCategory", "tested"):
        if key in entry:
            decision[key] = deepcopy(entry[key])
    if _supports_avs(entry, policy):
        decision["wouldChangeWith"].append({"field": "avs", "changes": ["staffText", "sources"]})
    return decision


def _apply_avs(decision, entry, avs, policy):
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
    decision["wouldChangeWith"].clear()
    for source in avs["sources"]:
        if source not in decision["sources"]:
            decision["sources"].append(deepcopy(source))
    return decision
