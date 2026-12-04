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
_CONVERGE = (
    "ssl_result",
    "ssl_result_message",
    "ssl_issuer_response",
    "errorCode",
)


def _property(value, *path):
    for key in path:
        if not isinstance(value, dict):
            return None
        value = value.get(key)
    return value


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

    query = value[1:] if value.startswith("?") else value
    # Older urllib versions treat literal semicolons as separators.
    pairs = parse_qsl(query.replace(";", "%3B"), keep_blank_values=True)
    result = {}
    for name, item in pairs:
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
    if node is None or len(node):
        return None
    return node.text or ""


def _portico_int(value):
    if isinstance(value, str):
        lexical = value.strip(" \t\r\n")
        if not re.fullmatch(r"[+-]?[0-9]+", lexical):
            return None
        # Leading zeros don't count toward the signed 32-bit width.
        digits = lexical.lstrip("+-").lstrip("0") or "0"
        if len(digits) > 10:
            return None
        value = -int(digits) if lexical.startswith("-") else int(digits)
    if (
        type(value) in (int, float)
        and -2_147_483_648 <= value <= 2_147_483_647
        and int(value) == value
    ):
        return str(int(value))
    return None


def _heartland_xml_fields(value):
    root = _xml(value)
    for namespace in _SOAP:
        if root.tag == f"{{{namespace}}}Envelope":
            body = _child(root, "Body", namespace)
            root = _child(body, "PosResponse", _PORTICO)
            break
    if root is None or root.tag != f"{{{_PORTICO}}}PosResponse":
        return None, None

    version = _child(root, "Ver1.0", _PORTICO)
    header = _child(version, "Header", _PORTICO)
    transaction = _child(version, "Transaction", _PORTICO)
    query = _child(transaction, "CheckQuery", _PORTICO)
    gateway = _text(_child(header, "GatewayRspCode", _PORTICO))
    status = _text(_child(query, "TransactionStatus", _PORTICO))
    return gateway, status


def _heartland(value):
    if isinstance(value, str):
        gateway, status = _heartland_xml_fields(value)
    else:
        wrapped = _property(value, "PosResponse")
        if wrapped is None:
            wrapped = value
        body = _property(wrapped, "Ver1.0")
        if body is None:
            body = wrapped
        gateway = _property(body, "Header", "GatewayRspCode")
        query = _property(body, "Transaction", "CheckQuery")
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
        if not isinstance(mti, str):
            return None
        if not re.fullmatch(r"0[1-8][1357][0-5]", mti):
            return None

    fields = response.get("fields")
    if fields is None:
        fields = response
    code = _property(fields, "39")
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
