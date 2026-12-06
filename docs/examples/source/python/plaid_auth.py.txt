"""@filename:    examples/python/plaid_auth.py
@description: Plaid Sandbox Auth Get and Item/Auth webhook example.

Interprets Auth Get failures and parsed Item or Auth webhook
payloads with the local Decline catalog. Requires Python 3.11+.
"""

# ------------------------------------------------------------------------
# Plaid Sandbox API
#
# Auth Get    https://sandbox.plaid.com/auth/get
# Reference   https://plaid.com/docs/sandbox/
# ------------------------------------------------------------------------

# ------------------------------------------------------------------------
# Sandbox test scenarios
#
# Bank login       user_good / pass_good
# Login required   Use /sandbox/item/reset_login on a Sandbox Item.
# Test endpoints   https://plaid.com/docs/api/sandbox/
# ------------------------------------------------------------------------

from __future__ import annotations

import json
import ssl
from dataclasses import dataclass
from typing import Callable, TypedDict
from urllib.error import HTTPError
from urllib.request import HTTPRedirectHandler, HTTPSHandler, Request, build_opener

from decline import inspect


# [START result]
class Citation(TypedDict):
    url: str
    checkedAt: str
    quote: str


@dataclass(frozen=True, slots=True)
class GatewayResult:
    ok: bool = False
    reason: str | None = None
    next_step: str | None = None
    base_action: str | None = None
    reconnect_required: bool = False
    audience: str | None = None
    card_status: str | None = None
    sources: tuple[Citation, ...] = ()
    catalog_version: str | None = None
    signals: tuple[dict, ...] = ()
    outcome: str = "unresolved"


def normalized(body, operation, status=200):
    """Interpret a decoded response.

    Args:
        body: Parsed provider response.
        operation: Decline operation for this response.
        status: HTTP status from the same exchange.
    Returns:
        The matched fields and canonical decision, including unresolved signals.
    """
    report = inspect({"processor": PROCESSOR, "operation": operation, "response": body})
    signals = tuple(report.get("signals", ()))
    row = report.get("primary") or {}
    action = row.get("baseAction")
    version = next((s["result"]["dataVersion"] for s in signals if "dataVersion" in s["result"]), None)
    matched = bool(row.get("sources"))
    outcome = "matched" if matched else ("unresolved" if 200 <= status < 300 else "http_error")
    return GatewayResult(reason=row.get("reason"), next_step=action, base_action=action,
                         reconnect_required=action == "reconnect_bank", audience=row.get("audience"),
                         card_status=row.get("cardStatus"), sources=tuple(row.get("sources", ())),
                         catalog_version=version, signals=signals,
                         outcome=outcome)
# [END result]


# [START transport]
class _NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def _pairs(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate JSON key")
        result[key] = value
    return result


def urllib_transport(request):
    if request.type != "https":
        raise ValueError("Gateway transport requires HTTPS")
    context = ssl.create_default_context()
    context.minimum_version = ssl.TLSVersion.TLSv1_3
    try:
        reply = build_opener(_NoRedirect(), HTTPSHandler(context=context)).open(request, timeout=15)
    except HTTPError as error:
        reply = error
    with reply:
        return reply.status, reply.read(1048577)


def exchange(url, method, headers, payload, handler, transport: Callable):
    try:
        request = Request(url, method=method, headers=headers,
                          data=json.dumps(payload).encode() if payload is not None else None)
        status, raw = transport(request)
        if len(raw) > 1048576:
            return GatewayResult(outcome="malformed")
        body = json.loads(raw, object_pairs_hook=_pairs) if raw else {}
        if not isinstance(body, dict):
            return GatewayResult(outcome="malformed")
        return handler(body, status)
    except (ValueError, UnicodeError, RecursionError):
        return GatewayResult(outcome="malformed")
    except Exception:
        return GatewayResult(outcome="transport_error")
# [END transport]

# [START plaid_auth]
PROCESSOR = "plaid"


def auth_get(client_id, secret, access_token, *, transport=urllib_transport):
    """Read the sandbox Auth result without exposing account numbers.

    Args:
        client_id, secret, access_token: Credentials for the configured sandbox Item.
        transport: Injectable request function.
    Returns:
        The local error decision or a successful Auth read.
    """
    def handle(body, status):
        if 200 <= status < 300 and isinstance(body.get("accounts"), list) and "numbers" in body:
            return GatewayResult(ok=True, outcome="auth_data_received")
        return normalized(body, "authError", status)

    return exchange("https://sandbox.plaid.com/auth/get", "POST", {"Content-Type": "application/json"},
                    {"client_id": client_id, "secret": secret, "access_token": access_token}, handle, transport)


def webhook(body):
    """Read a host-verified Item or Auth webhook. Bank verification is distinct from a transfer."""
    if not isinstance(body, dict):
        return GatewayResult()
    if body.get("webhook_type") == "ITEM" and body.get("webhook_code") == "ERROR":
        error = body.get("error")
        return normalized(error, "authError") if isinstance(error, dict) else GatewayResult()
    if body.get("webhook_type") == "AUTH" and body.get("webhook_code") in (
        "AUTOMATICALLY_VERIFIED", "VERIFICATION_EXPIRED", "DEFAULT_UPDATE", "SMS_MICRODEPOSITS_VERIFICATION"
    ):
        return GatewayResult(outcome="auth_update")
    return GatewayResult()
# [END plaid_auth]
