"""Replay Authorize.net sandbox fixtures: four that need no account and two payments that need one."""
import argparse
from catalog_format import catalog_entries
import json
from dataclasses import dataclass
from datetime import datetime, timezone
from http.client import HTTPException
import os
from pathlib import Path
from urllib.request import Request, urlopen

CATALOG = Path(__file__).resolve().parents[1] / "data" / "catalog.json"
ENDPOINT = "https://apitest.authorize.net/xml/v1/request.api"
SANDBOX = "Authorize.net sandbox"
FIELD = "messages.message[].code"
PAYMENT_FIELD = "transactionResponse.responseCode"
# A sandbox merchant’s API login ID and transaction key. They are sent to the sandbox and never printed.
CREDENTIALS = ("AUTHORIZENET_API_LOGIN_ID", "AUTHORIZENET_TRANSACTION_KEY")


@dataclass(frozen=True)
class Case:
    operation: str
    arguments: dict
    code: str
    response_field: str = "messages"
    field: str = FIELD


AUTHENTICATE = Case("authenticateTestRequest", {}, "E00003")
ACCOUNT_UPDATER = Case("getAUJobDetailsRequest", {
    "merchantAuthentication": {"name": "catalogResearchFixture", "transactionKey": "0000000000000000"},
    "month": "2026-01",
}, "E00007", "totalNumInResultSet")
MERCHANT_AUTH = (
    Case("ARBGetSubscriptionStatusRequest", {
        "merchantAuthentication": {"name": "catalogResearchFixture", "password": "fictional-test-value"},
        "subscriptionId": "1",
    }, "E00059", "note"),
    Case("getMerchantDetailsRequest", {
        "merchantAuthentication": {"accessToken": "not-an-access-token"},
    }, "E00124"),
)
ALL_CASES = (AUTHENTICATE, ACCOUNT_UPDATER, *MERCHANT_AUTH)


def payment(code, **bill_to):
    """Authorize a published test card. The API reads these members in this order."""
    request = {"transactionType": "authOnlyTransaction", "amount": "1.00",
               "payment": {"creditCard": {"cardNumber": "4111111111111111", "expirationDate": "2099-12"}}}
    if bill_to:
        request["billTo"] = bill_to
    return Case("createTransactionRequest", {"transactionRequest": request}, code, "transactionResponse", PAYMENT_FIELD)


# The testing guide declines any sandbox payment billed to ZIP code 46282.
PAYMENTS = (payment("1"), payment("2", zip="46282"))


def evidence(case, entries):
    lookup = ("authorize.net", "json", case.field, case.code)
    matches = [
        row for row in entries
        if (row["processor"], row["api"], row["field"], row["code"]) == lookup
    ]
    if len(matches) != 1:
        raise ValueError(f"Expected exactly one Authorize.net JSON catalog entry for {case.field}={case.code}")
    tested = matches[0].get("tested")
    if tested and (tested["endpoint"] != ENDPOINT or tested["sandbox"] != SANDBOX):
        raise ValueError(f"Sandbox metadata changed for {case.field}={case.code}")
    return {
        "sandbox": SANDBOX,
        "endpoint": ENDPOINT,
        "operation": case.operation,
        "requestFixture": {case.operation: case.arguments},
        "expected": expected(case),
        "historicalObservedOn": tested["date"] if tested else None,
    }


def expected(case):
    if case.field == PAYMENT_FIELD:
        return {"field": case.field, "code": case.code}
    return {"field": FIELD, "code": case.code, "resultCode": "Error", "responseField": case.response_field}


def matches_response(case, result):
    if not isinstance(result, dict) or case.response_field not in result:
        return False
    if case.field == PAYMENT_FIELD:
        transaction = result[case.response_field]
        return isinstance(transaction, dict) and transaction.get("responseCode") == case.code
    messages = result.get("messages")
    if not isinstance(messages, dict) or messages.get("resultCode") != "Error":
        return False
    details = messages.get("message")
    return (isinstance(details, list) and len(details) == 1 and isinstance(details[0], dict)
            and details[0].get("code") == case.code)


def replay(case, report, credentials=None):
    body = report["requestFixture"]
    if credentials:
        # The report keeps the fixture as written, without the merchant’s credentials.
        body = {case.operation: {"merchantAuthentication": credentials, **case.arguments}}
    request = Request(ENDPOINT, data=json.dumps(body).encode(),
                      headers={"Content-Type": "application/json", "Accept": "application/json"})
    try:
        with urlopen(request, timeout=15) as response:
            result = json.loads(response.read().decode("utf-8-sig"))
    except (HTTPException, OSError):
        return {**report, "status": "unavailable"}
    except (UnicodeDecodeError, json.JSONDecodeError):
        return {**report, "status": "changed"}

    if not matches_response(case, result):
        return {**report, "status": "changed"}
    return {**report, "status": "verified", "observedAt": datetime.now(timezone.utc).isoformat(timespec="seconds")}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    group = parser.add_mutually_exclusive_group()
    group.add_argument("--account-updater", action="store_true", help="Check the error array on a read-only report")
    group.add_argument("--merchant-auth", action="store_true", help="Check rejected authentication on two read-only calls")
    group.add_argument("--all", action="store_true", help="Run the four fixtures that need no account")
    group.add_argument("--payments", action="store_true",
                       help=f"Authorize an approved and a declined test payment as the merchant in {' and '.join(CREDENTIALS)}")
    parser.add_argument("--json", action="store_true", help="Print scoped replay evidence as JSON")
    args = parser.parse_args(argv)
    credentials = None
    if args.payments:
        name, key = (os.environ.get(variable) for variable in CREDENTIALS)
        if not name or not key:
            parser.exit(2, f"Set {' and '.join(CREDENTIALS)} to a sandbox merchant’s credentials.\n")
        credentials = {"name": name, "transactionKey": key}
        cases = PAYMENTS
    elif args.all:
        cases = ALL_CASES
    elif args.account_updater:
        cases = (ACCOUNT_UPDATER,)
    elif args.merchant_auth:
        cases = MERCHANT_AUTH
    else:
        cases = (AUTHENTICATE,)

    catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
    reports = [evidence(case, catalog_entries(catalog)) for case in cases]
    results = [replay(case, report, credentials) for case, report in zip(cases, reports)]
    if args.json:
        print(json.dumps({"dataVersion": catalog["dataVersion"], "cases": results}, indent=2))
    else:
        for case, result in zip(cases, results):
            if result["status"] == "verified" and case.field == PAYMENT_FIELD:
                print(f"Verified {case.operation} returned {case.field}={case.code}")
            elif result["status"] == "verified":
                print(f"Verified {case.operation} returned messages.resultCode=Error and {FIELD}={case.code}")
            else:
                print(f"{case.operation}: {result['status']}. Review the response privately.")
    return int(any(result["status"] != "verified" for result in results))


if __name__ == "__main__":
    raise SystemExit(main())
