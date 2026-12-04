"""Decode the response formats used by the provider helpers."""

import json
import re
from urllib.parse import parse_qsl
from xml.etree import ElementTree as ET

_PORTICO = "http://Hps.Exchange.PosGateway"
_SOAP = (
    "http://schemas.xmlsoap.org/soap/envelope/",
    "http://www.w3.org/2003/05/soap-envelope",
)
_CONVERGE = ("ssl_result", "ssl_result_message", "ssl_issuer_response", "errorCode")


def _property(value, key):
    return value.get(key) if isinstance(value, dict) else None


def _reject_constant(name):
    raise ValueError("Invalid JSON number")


def _json(value):
    if isinstance(value, str):
        if value.startswith("\ufeff"):
            value = value[1:]
        value = json.loads(value, parse_constant=_reject_constant)
    return value if isinstance(value, dict) else None


def _form(value):
    if not isinstance(value, str):
        return value if isinstance(value, dict) else None
    result = {}
    query = value[1:] if value.startswith("?") else value
    # Escape literal semicolons for urllib versions that treat them as separators.
    for name, item in parse_qsl(query.replace(";", "%3B"), keep_blank_values=True):
        if name not in result:
            result[name] = item
        elif isinstance(result[name], list):
            result[name].append(item)
        else:
            result[name] = [result[name], item]
    return result


class _ResponseTree(ET.TreeBuilder):
    def doctype(self, name, public_id, system_id):
        raise ValueError("Invalid response XML")


def _xml(value):
    return ET.fromstring(value, parser=ET.XMLParser(target=_ResponseTree()))


def _child(parent, name, namespace=None):
    if parent is None:
        return None
    tag = f"{{{namespace}}}{name}" if namespace else name
    matches = parent.findall(tag)
    if len(matches) > 1:
        raise ValueError("Ambiguous response XML")
    return matches[0] if matches else None


def _text(node):
    if node is not None and len(node) == 0:
        return node.text or ""
    return None


def _portico_int(value):
    if isinstance(value, str):
        lexical = value.strip(" \t\r\n")
        if not re.fullmatch(r"[+-]?[0-9]+", lexical):
            return None
        # Trimming zeros also accepts long XML integer spellings without converting huge numbers.
        digits = lexical.lstrip("+-").lstrip("0") or "0"
        if len(digits) > 10:
            return None
        value = -int(digits) if lexical.startswith("-") else int(digits)
    if (
        type(value) in (int, float)
        and -2147483648 <= value <= 2147483647
        and int(value) == value
    ):
        return str(int(value))
    return None


def _heartland(value):
    if isinstance(value, str):
        root = _xml(value)
        for namespace in _SOAP:
            if root.tag == f"{{{namespace}}}Envelope":
                root = _child(_child(root, "Body", namespace), "PosResponse", _PORTICO)
                break
        if root is None or root.tag != f"{{{_PORTICO}}}PosResponse":
            return None
        version = _child(root, "Ver1.0", _PORTICO)
        header = _child(version, "Header", _PORTICO)
        query = _child(_child(version, "Transaction", _PORTICO), "CheckQuery", _PORTICO)
        gateway = _text(_child(header, "GatewayRspCode", _PORTICO))
        status = _text(_child(query, "TransactionStatus", _PORTICO))
    else:
        wrapped = _property(value, "PosResponse")
        if wrapped is None:
            wrapped = value
        body = _property(wrapped, "Ver1.0")
        if body is None:
            body = wrapped
        gateway = _property(_property(body, "Header"), "GatewayRspCode")
        query = _property(_property(body, "Transaction"), "CheckQuery")
        if query is None:
            query = _property(body, "CheckQuery")
        status = _property(query, "TransactionStatus")
    result = {}
    code = _portico_int(gateway)
    if code is not None:
        result["Header"] = {"GatewayRspCode": code}
    if isinstance(status, str):
        result["CheckQuery"] = {"TransactionStatus": status}
    return result or None


def _elavon(value):
    if not isinstance(value, str):
        return None
    root = _xml(value)
    if root.tag != "txn":
        return None
    result = {}
    for name in _CONVERGE:
        field = _text(_child(root, name))
        if field is not None:
            result[name] = field
    return result or None


def _nacha(value):
    if isinstance(value, str):
        match = re.fullmatch(r"799(R[0-9]{2})[ -~]{88}(?:\r?\n)?", value)
        return {"returnCode": match[1]} if match else None
    code = _property(value, "returnCode")
    if isinstance(code, str) and re.fullmatch(r"R[0-9]{2}", code):
        return {"returnCode": code}
    return None


def _iso(value):
    response = _json(value)
    if response is None:
        return None
    if "mti" in response:
        mti = response["mti"]
        if not isinstance(mti, str) or not re.fullmatch(r"0[1-8][1357][0-5]", mti):
            return None
    fields = response.get("fields")
    code = _property(response if fields is None else fields, "39")
    return {"39": code} if isinstance(code, str) else None


_DECODERS = {
    "json": _json,
    "form": _form,
    "heartland": _heartland,
    "elavon": _elavon,
    "nacha": _nacha,
    "iso": _iso,
}


def decode(value, fmt):
    try:
        return _DECODERS[fmt](value)
    except (ValueError, ET.ParseError, RecursionError, LookupError):
        return None
