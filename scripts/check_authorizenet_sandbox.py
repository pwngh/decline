"""Reproduce the credential-free request-validation case in Authorize.net's sandbox."""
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


if __name__ == "__main__":
    check()
