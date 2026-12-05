"""Project a supported Stripe card error to reviewed checkout copy."""

import json
from functools import lru_cache


@lru_cache(maxsize=1)
def _policy(path):
    return json.loads(path.read_text(encoding="utf-8"))


def customer_text(inspect, path, input=None):
    required = {"processor", "response"}
    if not isinstance(input, dict):
        return None
    if not required <= input.keys() <= required | {"operation"}:
        return None
    if input["processor"] != "stripe" or input.get("operation", "error") != "error":
        return None

    body = input["response"]
    if not isinstance(body, dict) or body.keys() != {"error"}:
        return None

    error = body["error"]
    policy = _policy(path)
    fields = ("type", "code", "decline_code")
    allowed = {*fields, *policy["diagnosticFields"]}
    if not isinstance(error, dict) or error.keys() - allowed:
        return None

    if any(error.get(key) is not None and not isinstance(error[key], str)
           for key in policy["diagnosticFields"]):
        return None

    # Only catalog fields enter inspection.
    codes = {key: error.get(key) for key in fields}
    if not all(isinstance(value, str) for value in codes.values()):
        return None
    if codes["type"] != "card_error":
        return None
    if codes["code"] not in ("card_declined", codes["decline_code"]):
        return None

    report = inspect({
        "processor": "stripe", "operation": "error", "response": {"error": codes}
    })
    primary = report.get("primary")
    if not primary or primary["field"] != "error.decline_code":
        return None
    signals = report["signals"]
    if len(signals) != 3 or not all(signal["result"].get("sources") for signal in signals):
        return None

    key = policy["declines"].get(primary["code"])
    return policy["messages"].get(key)
