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
    values = [body]
    for component in field.split("."):
        many = component.endswith("[]")
        key = component[:-2] if many else component
        following = []
        for value in values:
            if value is _MISSING or (isinstance(value, dict) and key not in value):
                following.append(_MISSING)
            elif not isinstance(value, dict):
                following.append(_INVALID)
            elif not many:
                following.append(value[key])
            elif isinstance(value[key], list):
                following.extend(value[key])
            else:
                following.append(_INVALID)
        values = following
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


def _prepare(name, body):
    if (
        name == "authorizeNet.getTransactionDetails"
        and "messages" in body
        and _nested(body, "messages", "resultCode") != "Ok"
    ):
        return None
    if (
        name == "nuvei.sale"
        and "transactionType" in body
        and body["transactionType"] != "Sale"
    ):
        return None
    if name == "braintree.transaction":
        return body.get("transaction", body)
    return body


def _priority(name, body, primary):
    if name == "authorizeNet.transaction":
        result = _nested(body, "messages", "resultCode")
        if (
            _nested(body, "transactionResponse", "responseCode") == "1"
            and result != "Ok"
        ):
            return (_MESSAGES, _RESULT) if result == "Error" else ()
        return (_STATUS, _MESSAGES, _RESULT) if result == "Error" else (_STATUS,)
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
    return type(value) in (int, float) and low <= value <= high and int(value) == value


def _normalize(name, field, value, body):
    if name == "authorizeNet.transaction" and field == _STATUS and value == "1":
        return value if _nested(body, "messages", "resultCode") == "Ok" else _INVALID
    if (
        name == "checkout.payment"
        and field == "response_code"
        and _integer(value, 10000, 99999)
    ):
        return str(int(value))
    if (
        name == "usaEpay.transaction"
        and field in ("errorcode", "error_code")
        and _integer(value, -_SAFE_INTEGER, _SAFE_INTEGER)
    ):
        return str(int(value))
    if name == "stax.transaction" and field == "success":
        return str(value).lower() if type(value) is bool else _INVALID
    return value


def _operation(name, spec, lookup):
    scope = {"processor": spec["processor"], "api": spec["api"]}
    primary = spec["primary"]
    if name == "authorizeNet.status":

        def status(body=None):
            code = (
                body["code"]
                if isinstance(body, dict) and body.keys() == {"code"}
                else None
            )
            return lookup({**scope, "field": primary[0], "code": code})

        return status

    allowed = set(primary).union(spec.get("extra", ()))
    read = _order_values if name == "paypal.order" else _values

    def interpret(body=None, *, field=_MISSING, index=_MISSING, **unexpected):
        if unexpected or (
            index is not _MISSING and not _integer(index, 0, _SAFE_INTEGER)
        ):
            return {"error": "invalid_input"}
        if field is not _MISSING and (
            not isinstance(field, str) or field not in allowed
        ):
            return {"error": "invalid_input"}
        body = decode(body, spec.get("format", "json"))
        wrapper = spec.get("wrapper")
        if isinstance(body, dict) and wrapper is not None and wrapper in body:
            if len(body) != 1 or not isinstance(body[wrapper], dict):
                return {"error": "invalid_input"}
            body = body[wrapper]
        if isinstance(body, dict):
            body = _prepare(name, body)
        if not isinstance(body, dict):
            return {"error": "invalid_input"}

        candidates = _priority(name, body, primary) if field is _MISSING else (field,)
        for selected in candidates:
            values = read(body, selected)
            indices = [i for i, value in enumerate(values) if value is not _MISSING]
            if not indices:
                continue
            if index is _MISSING and len(indices) > 1:
                result = {
                    "error": "multiple_matches",
                    "field": selected,
                    "count": len(indices),
                }
                if indices != list(range(len(indices))):
                    result["indices"] = indices
                return result
            position = indices[0] if index is _MISSING else int(index)
            value = values[position] if position < len(values) else _INVALID
            if (
                value is None
                and field is _MISSING
                and selected in spec.get("nullable", ())
            ):
                continue
            code = _normalize(name, selected, value, body)
            result = lookup({**scope, "field": selected, "code": code})
            if selected in spec.get("knownOnly", ()) and "sources" not in result:
                continue
            return result
        return {"error": "invalid_input"}

    return interpret


def response_helpers(lookup):
    manifest = Path(__file__).resolve().parents[2] / "operations.json"
    operations = json.loads(manifest.read_text(encoding="utf-8"))
    namespaces = {}
    for name, spec in operations.items():
        provider, method = re.sub(r"([a-z])([A-Z])", r"\1_\2", name).lower().split(".")
        if provider not in namespaces:
            namespaces[provider] = SimpleNamespace()
        setattr(namespaces[provider], method, _operation(name, spec, lookup))
    return SimpleNamespace(**namespaces)
