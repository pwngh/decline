"""Reproduce credential-free request errors in Authorize.net's sandbox."""
import argparse
import json
from urllib.request import Request, urlopen

ENDPOINT = "https://apitest.authorize.net/xml/v1/request.api"


def check_request(operation, arguments, code, response_field="messages"):
    request = Request(ENDPOINT, data=json.dumps({operation: arguments}).encode(),
                      headers={"Content-Type": "application/json", "Accept": "application/json"})
    with urlopen(request, timeout=15) as response:
        result = json.loads(response.read().decode("utf-8-sig"))
    messages = result.get("messages", {})
    details = messages.get("message")
    if (response_field not in result or messages.get("resultCode") != "Error" or not isinstance(details, list)
            or [message.get("code") for message in details] != [code]):
        raise SystemExit(f"{operation} changed. Review the response privately.")
    print(f"Verified {operation} returned messages.resultCode=Error and messages.message[].code={code}")


def check():
    check_request("authenticateTestRequest", {}, "E00003")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    cases = parser.add_mutually_exclusive_group()
    cases.add_argument("--account-updater", action="store_true", help="Check the error array on a read-only report")
    cases.add_argument("--merchant-auth", action="store_true", help="Check rejected authentication on two read-only calls")
    args = parser.parse_args()
    if args.account_updater:
        check_request("getAUJobDetailsRequest", {"merchantAuthentication": {
            "name": "catalogResearchFixture", "transactionKey": "0000000000000000"}, "month": "2026-01"},
            "E00007", "totalNumInResultSet")
    elif args.merchant_auth:
        check_request("ARBGetSubscriptionStatusRequest", {"merchantAuthentication": {
            "name": "catalogResearchFixture", "password": "fictional-test-value"}, "subscriptionId": "1"},
            "E00059", "note")
        check_request("getMerchantDetailsRequest", {"merchantAuthentication": {"accessToken": "not-an-access-token"}}, "E00124")
    else:
        check()
