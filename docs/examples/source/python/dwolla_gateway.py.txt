"""Dwolla sandbox ACH transfers, failure resources and events.

Interprets transfer responses, separate ACH failure resources and
parsed events with the local Decline catalog. Requires Python 3.11+.
"""

# Dwolla Sandbox API
#
# Transfers   https://api-sandbox.dwolla.com/transfers
# Reference   https://www.dwolla.com/features/sandbox

# ACH failure example
#
# Failure resource    GET /transfers/{id}/failure can return code "R01".
# Transfer status     Read the transfer resource for status and the failure resource for the reason.
# Failure reference   https://developers.dwolla.com/docs/transfer-failures

from __future__ import annotations

import json
import ssl
from collections.abc import Callable
from dataclasses import dataclass
from typing import TypedDict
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
    api_error_codes: tuple[str, ...] = ()


def normalized(body, operation, status=200):
    """Interpret a decoded response.

    Args:
        body: Parsed provider response.
        operation: Decline operation for this response.
        status: HTTP status from the same exchange.
    Returns:
        The matched fields and canonical decision, including unresolved signals.
    """
    report = inspect(
        {
            "processor": PROCESSOR,
            "operation": operation,
            "response": body,
        }
    )
    signals = tuple(report.get("signals", ()))
    row = report.get("primary") or {}
    action = row.get("baseAction")
    version = next(
        (
            signal["result"]["dataVersion"]
            for signal in signals
            if "dataVersion" in signal["result"]
        ),
        None,
    )

    matched = "baseAction" in row
    success = 200 <= status < 300
    if matched:
        outcome = "matched"
    elif success:
        outcome = "unresolved"
    else:
        outcome = "http_error"

    processed = (
        success
        and matched
        and operation == "transfer"
        and row.get("code") == "processed"
    )
    return GatewayResult(
        ok=processed,
        reason=row.get("reason"),
        next_step=action,
        base_action=action,
        reconnect_required=action == "reconnect_bank",
        audience=row.get("audience"),
        card_status=row.get("cardStatus"),
        sources=tuple(row.get("sources", ())),
        catalog_version=version,
        signals=signals,
        outcome=outcome,
    )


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
        opener = build_opener(_NoRedirect(), HTTPSHandler(context=context))
        reply = opener.open(request, timeout=15)
    except HTTPError as error:
        reply = error
    with reply:
        return reply.status, reply.read(1_048_577)


def exchange(url, method, headers, payload, handler, transport: Callable):
    try:
        request = Request(
            url,
            method=method,
            headers=headers,
            data=json.dumps(payload).encode() if payload is not None else None,
        )
        status, raw = transport(request)
        if len(raw) > 1_048_576:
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

# [START dwolla_transfers]
PROCESSOR = "dwolla"


def transfer(
    token, *, payload=None, transfer_id=None, failure=False, transport=urllib_transport
):
    """Create or read a sandbox transfer, or read its separate failure resource.

    Args:
        token: Bearer token for the sandbox.
        payload: Dwolla transfer body for a creation request.
        transfer_id: UUID for retrieval, including retrieval of the failure resource.
        failure: Select the linked failure resource for a failed transfer.
        transport: Injectable request function.
    Returns:
        A transfer-state decision or the independent ACH return signal.
    """
    from uuid import UUID

    if (payload is None) == (transfer_id is None) or (failure and transfer_id is None):
        return GatewayResult(outcome="invalid_input")
    url = "https://api-sandbox.dwolla.com/transfers"
    if transfer_id is not None:
        try:
            url += "/" + str(UUID(str(transfer_id)))
        except ValueError:
            return GatewayResult(outcome="invalid_input")
    if failure:
        url += "/failure"

    def handle(body, status):
        if payload is not None and status == 201:
            return GatewayResult(ok=True, outcome="created")
        if not 200 <= status < 300 and isinstance(body.get("code"), str):
            # A HAL API error belongs to the request, including on GET /failure.
            embedded = body.get("_embedded")
            errors = embedded.get("errors") if isinstance(embedded, dict) else None
            codes = [body["code"]]
            if isinstance(errors, list):
                codes.extend(
                    error["code"]
                    for error in errors
                    if isinstance(error, dict) and isinstance(error.get("code"), str)
                )
            return GatewayResult(outcome="http_error", api_error_codes=tuple(codes))
        if payload is not None:
            return GatewayResult(
                outcome="http_error" if not 200 <= status < 300 else "unresolved"
            )
        return normalized(body, "failure" if failure else "transfer", status)

    media = "application/vnd.dwolla.v1.hal+json"
    return exchange(
        url,
        "GET" if transfer_id else "POST",
        {
            "Authorization": "Bearer " + token,
            "Content-Type": media,
            "Accept": media,
        },
        payload,
        handle,
        transport,
    )


def webhook(body):
    """Normalize a host-verified event independently of transfer status and return code."""
    return normalized(body, "event")


# [END dwolla_transfers]
