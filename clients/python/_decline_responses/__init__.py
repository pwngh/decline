"""Field selection for native Python response helpers."""

import re
import sys
from functools import partial
from types import SimpleNamespace

from .guidance import customer_text
from .wire import decode

_MISSING = object()  # Keep the original index of an absent array field.
_INVALID = object()  # A present, malformed value distinct from JSON null.
_SAFE_INTEGER = 2**53 - 1
_STATUS = "transactionResponse.responseCode"
_MESSAGES = "messages.message[].code"
_RESULT = "messages.resultCode"
_BRAINTREE_CONTEXT = (
    "gatewayRejectionReason",
    "processorSettlementResponseCode",
    "processorResponseType",
)


def _values(body, field, *, singleton_lists=(), optional=False):
    """Walk a field path, retaining array positions for indexed lookups.

    Gateways send None or "" for a detail they did not return, so an optional
    field is missing when anything on its path is blank.
    """

    def absent(value):
        return value is _MISSING or (optional and (value is None or (type(value) is str and value == "")))

    values = [body]
    components = field.split(".")
    for depth, component in enumerate(components, start=1):
        is_array = component.endswith("[]")
        key = component[:-2] if is_array else component
        singleton = is_array and ".".join(components[:depth]) in singleton_lists
        next_values = []
        for value in values:
            if absent(value):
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
            elif singleton and isinstance(value[key], dict):
                next_values.append(value[key])
            else:
                next_values.append(_MISSING if absent(value[key]) else _INVALID)
        values = next_values
    return [_MISSING if absent(value) else value for value in values]


def _order_values(order, field, *, strict=False):
    if field == "status":
        return _values(order, field)
    path = field.replace("payment.", "")

    # Every field below status is optional, so inspection skips a blank section.
    def blank(value):
        return strict and (value is None or (type(value) is str and value == ""))

    units = order.get("purchase_units", [])
    if blank(units):
        return []
    if not isinstance(units, list):
        return None if strict else []

    invalid_group = None if strict else [_INVALID]
    values = []
    for unit in units:
        if blank(unit):
            continue
        if not isinstance(unit, dict):
            return invalid_group
        if "payments" not in unit or blank(unit["payments"]):
            continue
        payments = unit["payments"]
        if not isinstance(payments, dict):
            return invalid_group
        for group in ("authorizations", "captures"):
            if group not in payments or blank(payments[group]):
                continue
            if not isinstance(payments[group], list):
                return invalid_group
            for payment in payments[group]:
                values.extend(_values(payment, path, optional=strict))
    return values


def _nested(body, parent, key):
    node = body.get(parent)
    return node.get(key) if isinstance(node, dict) else None


def _stored_fields(body, paths):
    """Read only the declared paths from a decoded record's underlying storage."""
    if body is None or (type(body) is str and body == ""):
        return body
    if not issubclass(type(body), dict):
        return _INVALID
    groups = {}
    for path in paths:
        part, _, rest = path.partition(".")
        children = groups.setdefault(part, [])
        if rest:
            children.append(rest)

    result = {}
    for part, children in groups.items():
        is_array = part.endswith("[]")
        key = part[:-2] if is_array else part
        value = dict.get(body, key, _MISSING)
        if value is _MISSING:
            continue
        if children:
            if is_array and issubclass(type(value), list):
                value = [_stored_fields(item, children) for item in list.__iter__(value)]
            else:
                value = _stored_fields(value, children)
        elif issubclass(type(value), str):
            value = str.__str__(value)
        elif type(value) not in (int, float, bool, type(None)):
            value = _INVALID
        result[key] = value
    return result


def _inspect_wrapper(body, wrappers, paths=()):
    if not issubclass(type(body), dict):
        return None
    names = [key for key in wrappers if dict.__contains__(body, key)]
    rule = None
    if names:
        if dict.__len__(body) != 1:
            return None
        name, = names
        body = dict.__getitem__(body, name)
        rule = wrappers[name]
        if rule is False or not issubclass(type(body), dict):
            return None
        if any(dict.__contains__(body, key) for key in wrappers):
            return None
    if paths:
        body = _stored_fields(body, paths)
    if isinstance(rule, dict) and any(_values(body, field) != [value] for field, value in rule.items()):
        return None
    return body


def _data_at(body, path):
    for key in path.split("."):
        if not isinstance(body, dict):
            return _MISSING
        body = body.get(key, _MISSING)
    return body


def _event_body(body, spec):
    rule = spec["inspectEvent"]
    kind = body.get("type")
    data = body.get("data")
    matched = isinstance(data, dict) and all(data.get(key) == value for key, value in rule["data"].items())
    if not isinstance(kind, str) or "." not in kind:
        return None if matched else body

    fields = (*spec["primary"], *spec.get("extra", ()))
    if any(field.partition(".")[0].partition("[]")[0] in body for field in fields):
        return None
    if kind != rule["type"]:
        return body
    return data if matched else None


def _own_error_source(body, sources):
    kind = body.get("object")
    return sources.get(kind) if isinstance(kind, str) else None


def _other_error_source(body, sources, source):
    """Another source's marker or tag means the body mixes two error sources."""
    for other in sources.values():
        if other is source:
            continue
        if _data_at(body, other["marker"]) is not _MISSING:
            return True
        if any(_data_at(body, path) == value for path, value in other.get("when", {}).items()):
            return True
    return False


def _competing_error_source(body, sources):
    """The top level of a body read as a resource must not also carry an API error or another error source."""
    return "error" in body or _other_error_source(body, sources, _own_error_source(body, sources))


def _projected_error(body, sources):
    source = _own_error_source(body, sources)
    api_error = "error" in body
    if api_error and "object" in body:
        return None
    if not api_error and source is None:
        return body

    if _other_error_source(body, sources, source):
        return None
    if source is None or any(_data_at(body, field) != value for field, value in source.get("when", {}).items()):
        return body
    error = _data_at(body, source["path"])
    if error is _MISSING or error is None or (isinstance(error, list) and not error):
        return {}
    return {"error": error} if isinstance(error, dict) else None


def _nested_error(body, spec):
    """A direct API error, a stored Item error and an Item webhook must never supply competing codes."""
    sources = []
    for source in spec["inspectNestedErrors"]:
        if "when" in source:
            found = ((_data_at(body, key), value) for key, value in source["when"].items())
            matched = all(type(actual) is type(value) and actual == value for actual, value in found)
        else:
            matched = source["path"].partition(".")[0] in body
        if matched:
            sources.append(source["path"])
    direct = any(re.split(r"[.\[]", field, maxsplit=1)[0] in body for field in spec["primary"])
    if len(sources) + direct > 1:
        return None
    if not sources:
        return body
    parent_path, _, leaf = sources[0].rpartition(".")
    parent = _data_at(body, parent_path) if parent_path else body
    # The PHP client reads an empty list as an empty object. Match it.
    if type(parent) is list and not parent:
        return {}
    if not isinstance(parent, dict):
        return None
    error = parent.get(leaf)
    if error is None or (type(error) is list and not error):
        return {}
    return error if isinstance(error, dict) else None


def _plaid_sdk_error(value):
    # The host's SDK has already loaded these classes when it returns an error.
    api_error = getattr(sys.modules.get("plaid.core.api_error"), "ApiError", None)
    if api_error is not None and issubclass(type(value), api_error):
        value = value.body

    model = getattr(sys.modules.get("plaid.types.plaid_error"), "PlaidError", None)
    if model is None or type(value) is not model:
        return None
    kind = value.error_type
    if not isinstance(kind, str) or not kind.strip():
        return None
    return {"error_code": value.error_code}


def _response_body(name, spec, raw, *, inspection=False):
    body = decode(raw, spec.get("format", "json"))
    if body is None and name == "plaid.authError":
        return _plaid_sdk_error(raw)
    if not isinstance(body, dict):
        return None

    # A code shared by several event families is read only from the declared family.
    for path, value in spec.get("require", {}).items():
        actual = _data_at(body, path)
        if type(actual) is not type(value) or actual != value:
            return None
    if inspection and "inspectNestedErrors" in spec:
        return _nested_error(body, spec)
    if inspection and "inspectErrorSources" in spec:
        return _projected_error(body, spec["inspectErrorSources"])
    if inspection and "inspectEvent" in spec:
        return _event_body(body, spec)
    wrapper = spec.get("wrapper")
    if inspection and "inspectWrappers" in spec:
        # Status, detail and verification must describe the same transaction.
        paths = (*spec["primary"], *spec.get("extra", ())) if name == "authorizeNet.transaction" else ()
        body = _inspect_wrapper(body, spec["inspectWrappers"], paths)
        if body is None:
            return None
    elif wrapper is not None and wrapper in body:
        if len(body) != 1 or not isinstance(body[wrapper], dict):
            return None
        body = body[wrapper]

    if (name == "authorizeNet.getTransactionDetails" and "messages" in body
            and not (inspection and "requestEnvelope" in spec)):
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


def _field_applies(body, spec, field):
    """A null alternative also allows absence. Compare types so 0 never stands in for False."""
    if "extraWhen" not in spec or field not in spec["extra"]:
        return True
    for path, allowed in spec["extraWhen"].items():
        value, = _values(body, path)
        if value is _MISSING:
            value = None
        if not any(type(value) is type(item) and value == item for item in allowed):
            return False
    if field.startswith("processing."):
        processing, = _values(body, "processing")
        if processing is None or (type(processing) is list and not processing):
            return False
    return True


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

        scoped = "extraWhen" in spec and field in spec["extra"]
        body = _response_body(name, spec, body, inspection=scoped)
        if not isinstance(body, dict) or not _field_applies(body, spec, field):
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


def _primary_rule(spec, primary):
    rule = spec.get("detailPrimary")
    if rule and rule["whenField"] == primary["field"] and primary["code"] in rule["whenCodes"]:
        return rule
    return spec.get("stageDetails", {}).get(primary["field"], {}).get(primary["code"])


def _detail_primary(rule, primary, signals):
    if not rule:
        return primary
    veto = rule.get("unless", {})
    detail = None
    for signal in signals:
        result = signal["result"]
        if signal["field"] == veto.get("field") and result.get("code") == veto["code"]:
            return primary
        if signal["field"] != rule["field"]:
            continue
        if "sources" not in result or not result["code"].startswith(rule.get("codePrefix", "")):
            return primary
        if result["reason"] in rule.get("conflictingReasons", ()):
            return primary
        if result["reason"] in rule.get("genericReasons", ()):
            continue
        if detail and detail["code"] != result["code"]:
            return primary
        detail = result
    return detail or primary


def _inspect_response(name, spec, body, lookup):
    scope = {"processor": spec["processor"], "api": spec["api"]}
    priority = _priority(name, body, spec["primary"])
    if name == "braintree.transaction" and all(body.get(key) in (None, "") for key in _BRAINTREE_CONTEXT):
        priority = [*priority, "processorResponseCode"]
    envelope = spec.get("requestEnvelope", {})
    envelope_fields = envelope.get("fields", ())
    prefix_by_field = {}
    # A field that can decide the outcome stays visible when it is blank.
    required = {*spec["primary"]}
    if envelope and envelope["status"].split(".", 1)[0] in body:
        status, = _values(body, envelope["status"])
        if envelope.get("useRequestOutcome") and status not in (envelope["ok"], envelope["error"]):
            return {"error": "invalid_input"}
        if status == envelope["error"]:
            if envelope.get("useRequestOutcome"):
                priority = envelope_fields
            required.update(envelope_fields)
            prefix_by_field[envelope_fields[0]] = envelope["errorPrefix"]
    fields = dict.fromkeys([*priority, *spec["primary"], *spec.get("extra", ()), *envelope_fields])
    nullable = spec.get("nullable", ())
    known_only = spec.get("knownOnly", ())
    singleton_lists = spec.get("singletonLists", ())
    integer_fields = spec.get("integerFields", ())
    detail_rule = None
    primary = None
    signals = []

    for field in fields:
        if not _field_applies(body, spec, field):
            continue
        indexed = "[]" in field or (name == "paypal.order" and field != "status")
        field_signals = []
        if name == "paypal.order":
            values = _order_values(body, field, strict=True)
        else:
            values = _values(body, field, singleton_lists=singleton_lists, optional=field not in required)
        if values is None:
            return {"error": "invalid_input"}
        for index, value in enumerate(values):
            if value is _MISSING or (value is None and field in nullable):
                continue
            code = _normalize(name, field, value, body)
            if field in integer_fields and _integer(code, -_SAFE_INTEGER, _SAFE_INTEGER):
                code = str(int(code))
            result = lookup({**scope, "field": field, "code": code})
            if field in known_only and "sources" not in result:
                continue
            signal = {"field": field, "result": result}
            if indexed:
                signal["index"] = index
            field_signals.append(signal)

        if detail_rule and field == detail_rule["field"] and len(field_signals) != len(values):
            detail_rule = None
        if not signals and field in priority and len(field_signals) == 1:
            result = field_signals[0]["result"]
            if "sources" in result and result["code"].startswith(prefix_by_field.get(field, "")):
                primary = result
                detail_rule = _primary_rule(spec, primary)
                refusal = detail_rule and detail_rule.get("refusal")
                if refusal:
                    # PayPal completes an order even when it refuses a payment. The order status is then no outcome.
                    statuses = _order_values(body, refusal["field"], strict=True) or ()
                    if any(status in refusal["codes"] for status in statuses):
                        primary = None
                    else:
                        detail_rule = None
        signals.extend(field_signals)

    return {
        **scope,
        "operation": name.split(".", 1)[1],
        "primary": _detail_primary(detail_rule, primary, signals),
        "signals": signals,
    }


def _inspect(by_processor, make_lookup, request=None):
    if not issubclass(type(request), dict):
        return {"error": "invalid_input"}
    required = {"processor", "response"}
    if not required <= dict.keys(request) <= required | {"operation"}:
        return {"error": "invalid_input"}
    processor = dict.__getitem__(request, "processor")
    if not isinstance(processor, str) or processor not in by_processor:
        return {"error": "invalid_input"}

    operations = by_processor[processor]
    raw = dict.__getitem__(request, "response")
    if dict.__contains__(request, "operation"):
        method = dict.__getitem__(request, "operation")
        if not isinstance(method, str) or method not in operations:
            return {"error": "invalid_input"}
    elif len(operations) == 1:
        method = next(iter(operations))
    else:
        method = next((key for key, (_, spec) in operations.items() if spec.get("defaultOperation")), None)
        # A tagged webhook must not fall through to the default API error reader.
        if method is not None and issubclass(type(raw), str):
            raw = decode(raw, "json")
        if method is None or any(key != method and spec.get("require") and _detection_match(raw, spec["require"])
                                 for key, (_, spec) in operations.items()):
            return {"error": "operation_required", "operations": list(operations)}

    name, spec = operations[method]
    resource = _resource_error(spec, raw)
    if resource is None:
        return {"error": "invalid_input"}
    if resource is not _MISSING:
        # The resource's own field conditions replace the API error conditions.
        spec = {key: value for key, value in spec.items() if key not in ("extraWhen", "inspectErrorSources")}
        raw = resource
    body = _response_body(name, spec, raw, inspection=True)
    if not isinstance(body, dict):
        return {"error": "invalid_input"}
    return _inspect_response(name, spec, body, make_lookup())


def _detection_value(body, path):
    for key in path.split("."):
        if issubclass(type(body), dict):
            body = dict.get(body, key, _MISSING)
        elif type(body) is list and re.fullmatch(r"0|[1-9][0-9]*", key):
            index = int(key)
            body = list.__getitem__(body, index) if index < list.__len__(body) else _MISSING
        else:
            return _MISSING
    return body


def _detection_match(body, conditions, spec=None):
    for path, expected in conditions.items():
        if spec and not _field_applies(body, spec, path):
            return False
        value = _detection_value(body, path)
        if type(expected) is dict:
            # A pattern must match the whole string, anchored like the catalog's code patterns.
            if type(value) is not str or not re.fullmatch(expected["pattern"], value, re.ASCII):
                return False
        elif expected is True:
            if value is _MISSING or value is None:
                return False
        elif type(value) is not type(expected) or value != expected:
            return False
    return True


def _resource_fields(resource, conditions):
    """True requires a present, non-null value. A list allows its values, and None in it also allows absence."""
    for path, allowed in conditions.items():
        value = _detection_value(resource, path)
        if allowed is True:
            if value is _MISSING or value is None:
                return False
            continue
        if value is _MISSING:
            value = None
        if not any(type(value) is type(item) and value == item for item in allowed):
            return False
    return True


def _resource_match(value, rule):
    """Each whenObjects path must hold a non-empty object. Associative PHP decoding cannot tell {} from []."""
    if not _detection_match(value, rule["when"]):
        return False
    for path in rule.get("whenObjects", ()):
        item = _detection_value(value, path)
        if not issubclass(type(item), dict) or not dict.__len__(item):
            return False
    return True


def _resource_target(body, rule):
    if _resource_match(body, rule):
        return body
    event = rule.get("event")
    if event and _detection_match(body, event["when"]):
        resource = _detection_value(body, event["path"])
        if _resource_match(resource, rule):
            return resource
    return None


def _project_resource(resource, rule):
    """Copy only the declared fields, under the catalog field names they carry."""
    error = {}
    for field, path in rule["fields"].items():
        if not _resource_fields(resource, rule.get("fieldsWhen", {}).get(field, {})):
            continue
        value = _detection_value(resource, path)
        if value is not _MISSING:
            error[field.partition(".")[2]] = value
    return {"error": error}


def _resource_error(spec, raw):
    """_MISSING for another shape, None for a resource mixed with another error source, else the projection."""
    rule = spec.get("inspectResource")
    if rule is None:
        return _MISSING
    body = decode(raw, spec.get("format", "json"))
    resource = _resource_target(body, rule) if isinstance(body, dict) else None
    if resource is None:
        return _MISSING
    if _competing_error_source(body, spec.get("inspectErrorSources", {})):
        return None
    return _project_resource(resource, rule)


def _usable_primary(spec, body):
    """Empty or diagnostic-only errors cannot distinguish operations. Unknown and invalid values can."""
    for field in spec["primary"]:
        value = _detection_value(body, field)
        if value is not _MISSING and (value is not None or field not in spec.get("nullable", ())):
            return True
    return False


def _detects_operation(body, spec):
    if any(_detection_match(body, rule, spec) for rule in spec.get("detect", ())):
        return True
    resource_rule = spec.get("inspectResource")
    resource = _resource_target(body, resource_rule) if resource_rule else None
    if resource is not None and _usable_primary(spec, _project_resource(resource, resource_rule)):
        return True
    wrappers = spec.get("inspectWrappers", {spec["wrapper"]: True} if "wrapper" in spec else {})
    for name, rule in wrappers.items():
        wrapped = _detection_value(body, name)
        if rule and type(wrapped) is dict and (rule is True or _detection_match(wrapped, rule)):
            return True
    event = spec.get("inspectEvent")
    if event and _detection_match(body, {"type": event["type"]}):
        if _detection_match(_detection_value(body, "data"), event["data"]):
            return True
    for source in (*spec.get("inspectErrorSources", {}).values(), *spec.get("inspectNestedErrors", ())):
        error = _detection_value(body, source["path"])
        if type(error) is not dict or not _detection_match(body, source.get("when", {})):
            continue
        if _usable_primary(spec, {"error": error} if "inspectErrorSources" in spec else error):
            return True
    return False


_BLOCKED_KEYS = frozenset({"__proto__", "constructor", "prototype"})


def _valid_boundary_data(value, depth=0):
    if depth > 128:
        return False
    if type(value) is dict:
        return all(type(key) is str and key not in _BLOCKED_KEYS and _valid_boundary_data(child, depth + 1)
                   for key, child in value.items())
    if type(value) is list:
        return all(_valid_boundary_data(child, depth + 1) for child in value)
    return type(value) in (type(None), bool, int, float, str)


def _detect_and_inspect(operations, inspect, body):
    if type(body) is not dict:
        return {"error": "invalid_input" if isinstance(body, dict) else "unrecognized_operation"}
    if not _valid_boundary_data(body):
        return {"error": "invalid_input"}
    candidates = sorted(name for name, spec in operations.items()
                        if name != "authorizeNet.status" and _detects_operation(body, spec))
    if not candidates:
        return {"error": "unrecognized_operation"}
    if len(candidates) > 1:
        return {"error": "ambiguous_operation", "candidates": candidates}
    name = candidates[0]
    result = inspect({"processor": operations[name]["processor"], "operation": name.split(".", 1)[1], "response": body})
    return {**result, "detectedOperation": name}


def response_helpers(lookup, operations, manifest, make_lookup, lookup_in):
    namespaces = {}
    by_processor = {}
    for name, spec in operations.items():
        snake_name = re.sub(r"([a-z])([A-Z])", r"\1_\2", name).lower()
        provider, method = snake_name.split(".")
        if provider not in namespaces:
            namespaces[provider] = SimpleNamespace()
        setattr(namespaces[provider], method, _operation(name, spec, lookup))
        if name != "authorizeNet.status":
            methods = by_processor.setdefault(spec["processor"], {})
            methods[name.split(".", 1)[1]] = (name, spec)
    def inspect(request, catalog):
        resolve = make_lookup if catalog is None else lambda: partial(lookup_in, catalog=catalog)
        return _inspect(by_processor, resolve, request)

    def inspect_many(items, catalog):
        if type(items) is not list or len(items) > 1000:
            return {"error": "invalid_input"}
        if not items:
            return []
        lookup_snapshot = make_lookup() if catalog is None else partial(lookup_in, catalog=catalog)
        return [_inspect(by_processor, lambda: lookup_snapshot, item) if _valid_boundary_data(item)
                else {"error": "invalid_input"} for item in items]

    def detect(body, catalog):
        return _detect_and_inspect(operations, lambda request: inspect(request, catalog), body)

    def guidance(request, inspect):
        return customer_text(inspect, manifest.with_name("customer-text.json"), request)

    return SimpleNamespace(**namespaces, _inspect=inspect, _inspect_many=inspect_many,
                           _detect_and_inspect=detect, customer_text=guidance)
