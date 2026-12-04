"""Field selection for native Python response helpers."""

import json
import re
from pathlib import Path
from types import SimpleNamespace

from .wire import decode

_MISSING = object()  # Keep the original index of an absent array field.
_INVALID = object()  # A present, malformed value distinct from JSON null.
_SAFE_INTEGER = 2**53 - 1
_STATUS = "transactionResponse.responseCode"
_MESSAGES = "messages.message[].code"
_RESULT = "messages.resultCode"


def _values(body, field):
    """Walk a field path, retaining array positions for indexed lookups."""
    values = [body]
    for component in field.split("."):
        is_array = component.endswith("[]")
        key = component[:-2] if is_array else component
        next_values = []
        for value in values:
            if value is _MISSING:
                next_values.append(_MISSING)
                continue
            if not isinstance(value, dict):
                next_values.append(_INVALID)
                continue

            if key not in value:
                next_values.append(_MISSING)
            elif not is_array:
                next_values.append(value[key])
            elif isinstance(value[key], list):
                next_values.extend(value[key])
            else:
                next_values.append(_INVALID)
        values = next_values
    return values


def _order_values(order, field):
    if field == "status":
        return _values(order, field)

    units = order.get("purchase_units")
    if not isinstance(units, list):
        return []

    values = []
    for unit in units:
        if not isinstance(unit, dict):
            return [_INVALID]
        if "payments" not in unit:
            continue
        payments = unit["payments"]
        if not isinstance(payments, dict):
            return [_INVALID]
        for group in ("authorizations", "captures"):
            if group not in payments:
                continue
            if not isinstance(payments[group], list):
                return [_INVALID]
            for payment in payments[group]:
                values.extend(_values(payment, field))
    return values


def _nested(body, parent, key):
    node = body.get(parent)
    return node.get(key) if isinstance(node, dict) else None


def _response_body(name, spec, raw):
    body = decode(raw, spec.get("format", "json"))
    if not isinstance(body, dict):
        return None

    wrapper = spec.get("wrapper")
    if wrapper is not None and wrapper in body:
        if len(body) != 1 or not isinstance(body[wrapper], dict):
            return None
        body = body[wrapper]

    if name == "authorizeNet.getTransactionDetails" and "messages" in body:
        if _nested(body, "messages", "resultCode") != "Ok":
            return None
    if name == "nuvei.sale" and "transactionType" in body:
        if body["transactionType"] != "Sale":
            return None
    if name == "braintree.transaction":
        return body.get("transaction", body)
    return body


def _priority(name, body, primary):
    if name == "authorizeNet.transaction":
        result = _nested(body, "messages", "resultCode")
        status = _nested(body, "transactionResponse", "responseCode")
        if status == "1" and result != "Ok":
            return (_MESSAGES, _RESULT) if result == "Error" else ()
        if result == "Error":
            return (_STATUS, _MESSAGES, _RESULT)
        return (_STATUS,)

    if name == "affiniPay.charge":
        if body.get("status") == "FAILED":
            return ("failure_code", "status")
        return ("status", "messages[].code", "failure_code")

    if name == "jpmorgan.payment":
        status = body.get("responseStatus")
        if status == "DENIED":
            return ("responseCode", "responseStatus")
        if status == "SUCCESS":
            return ("transactionState", "responseStatus")
        return ("responseStatus", "transactionState")

    if name == "stax.transaction":
        if body.get("message") == "terminalservice.waiting":
            return ("status", "message")
        return ("status", "success")
    return primary


def _integer(value, low, high):
    return (
        type(value) in (int, float)
        and low <= value <= high
        and int(value) == value
    )


def _normalize(name, field, value, body):
    if name == "authorizeNet.transaction" and field == _STATUS and value == "1":
        if _nested(body, "messages", "resultCode") == "Ok":
            return value
        return _INVALID
    if name == "checkout.payment" and field == "response_code":
        if _integer(value, 10_000, 99_999):
            return str(int(value))
    if name == "usaEpay.transaction" and field in ("errorcode", "error_code"):
        if _integer(value, -_SAFE_INTEGER, _SAFE_INTEGER):
            return str(int(value))
    if name == "stax.transaction" and field == "success":
        return str(value).lower() if type(value) is bool else _INVALID
    return value


def _multiple_matches(field, indices):
    result = {
        "error": "multiple_matches",
        "field": field,
        "count": len(indices),
    }
    if indices != list(range(len(indices))):
        result["indices"] = indices
    return result


def _operation(name, spec, lookup):
    scope = {"processor": spec["processor"], "api": spec["api"]}
    primary = spec["primary"]
    if name == "authorizeNet.status":

        def status(body=None):
            code = None
            if isinstance(body, dict) and body.keys() == {"code"}:
                code = body["code"]
            return lookup({**scope, "field": primary[0], "code": code})

        return status

    allowed = set(primary).union(spec.get("extra", ()))
    nullable = spec.get("nullable", ())
    known_only = spec.get("knownOnly", ())
    read = _order_values if name == "paypal.order" else _values

    def interpret(body=None, *, field=_MISSING, index=_MISSING, **unexpected):
        if unexpected:
            return {"error": "invalid_input"}
        if index is not _MISSING and not _integer(index, 0, _SAFE_INTEGER):
            return {"error": "invalid_input"}
        if field is not _MISSING and (
            not isinstance(field, str) or field not in allowed
        ):
            return {"error": "invalid_input"}

        body = _response_body(name, spec, body)
        if not isinstance(body, dict):
            return {"error": "invalid_input"}

        automatic = field is _MISSING
        candidates = _priority(name, body, primary) if automatic else (field,)
        for selected in candidates:
            values = read(body, selected)
            indices = [
                i for i, value in enumerate(values) if value is not _MISSING
            ]
            if not indices:
                continue
            if index is _MISSING and len(indices) > 1:
                return _multiple_matches(selected, indices)

            position = indices[0] if index is _MISSING else int(index)
            value = values[position] if position < len(values) else _INVALID
            if value is None and automatic and selected in nullable:
                continue

            code = _normalize(name, selected, value, body)
            result = lookup({**scope, "field": selected, "code": code})
            if selected in known_only and "sources" not in result:
                continue
            return result
        return {"error": "invalid_input"}

    return interpret


def response_helpers(lookup):
    manifest = Path(__file__).resolve().parents[2] / "operations.json"
    operations = json.loads(manifest.read_text(encoding="utf-8"))
    namespaces = {}
    for name, spec in operations.items():
        snake_name = re.sub(r"([a-z])([A-Z])", r"\1_\2", name).lower()
        provider, method = snake_name.split(".")
        if provider not in namespaces:
            namespaces[provider] = SimpleNamespace()
        setattr(namespaces[provider], method, _operation(name, spec, lookup))
    return SimpleNamespace(**namespaces)
