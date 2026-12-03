"""Reproduce the credential-free request-validation case in Authorize.net's sandbox."""
import argparse
import json
from urllib.request import Request, urlopen

ENDPOINT = "https://apitest.authorize.net/xml/v1/request.api"


def check():
    request = Request(ENDPOINT, data=b'{"authenticateTestRequest":{}}',
                      headers={"Content-Type": "application/json", "Accept": "application/json"})
    with urlopen(request, timeout=15) as response:
        messages = json.loads(response.read().decode("utf-8-sig")).get("messages", {})
    observed = (messages.get("resultCode"), [row.get("code") for row in messages.get("message", [])])
    if observed != ("Error", ["E00003"]):
        raise SystemExit("Sandbox validation changed. Review the response privately.")
    print("Verified messages.resultCode=Error and messages.message[].code=E00003")


def check_account_updater():
    # A fictional merchant makes this read-only request fail authentication.
    body = {"getAUJobDetailsRequest": {"merchantAuthentication": {
        "name": "catalogResearchFixture", "transactionKey": "0000000000000000"}, "month": "2026-01"}}
    request = Request(ENDPOINT, data=json.dumps(body).encode(),
                      headers={"Content-Type": "application/json", "Accept": "application/json"})
    with urlopen(request, timeout=15) as response:
        result = json.loads(response.read().decode("utf-8-sig"))
    messages = result["messages"]["message"]
    if "totalNumInResultSet" not in result or not isinstance(messages, list) or [row["code"] for row in messages] != ["E00007"]:
        raise SystemExit("Account Updater error shape changed. Review the response privately.")
    print("Verified the Account Updater error array with E00007.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--account-updater", action="store_true", help="Check the JSON error shape of the read-only report")
    if parser.parse_args().account_updater:
        check_account_updater()
    else:
        check()
