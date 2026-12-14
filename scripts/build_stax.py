"""Build the documented Stax Pay transaction fields, or check them against the catalog."""
import argparse
from catalog_format import catalog_collection
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
NS = {"processor": "stax", "api": "stax-pay"}
REVIEW = "2026-12-03"
DOCS = "https://docs.staxpayments.com"
STATUS = DOCS + "/docs/payment-status"
QUEUE = DOCS + "/reference/charge-queue"
DIRECT = DOCS + "/reference/charge"
GET = DOCS + "/reference/get-a-transactions-information"
REV = "2f0dd6c59f7744e69bf2005d7b097281a728af0a"
MODEL = "fattmerchant-ios-sdk/Cardpresent/Stax/Networking/Models/StaxTransaction.swift"
SDK = f"https://github.com/staxpayments/stax-ios-sdk/blob/{REV}/{MODEL}"
SOURCES = {
    "StaxTransaction.swift": (f"https://raw.githubusercontent.com/staxpayments/stax-ios-sdk/{REV}/{MODEL}",
                              "72891258457c397302b036857c146cbe37ce6529d22ab60c0b185d6500fb0aa7"),
    # The page changed after the first review. On 2026-12-14 its 200 response still defined the same fields.
    "get.md": (GET + ".md", "283dbf986f0c6e72e9748930bc328c41448d24c1709d5a9702dd00d3843a4ea6"),
    "payment-status.md": (STATUS + ".md", "60f0e37b62ab2c652d3d7ead5c4b4e1c7bcad871a2f57297d8b5b6a980c66643"),
    "direct.md": (DIRECT + ".md", "e9e52b9b46687b330bfb2629842fd926f6e73a78aca970f46d37a37f507fb6a1"),
    "queue.md": (QUEUE + ".md", "2bfdb37c257f7bddf6c14996ffd46733de3ba3324ce89766c94259002b0f0bbb"),
}
STATUS_ROWS = {
    "SUCCESS": ("processing_complete", "inspect_response",
                "Stax reports that the requested transaction succeeded. Check its type and settlement details before fulfillment."),
    "FAILED": ("transaction_unsuccessful", "inspect_response",
               "Stax marked this transaction as failed. Read the transaction details to determine the cause."),
    "PENDING": ("transaction_pending", "check_status_first",
                "The outcome is still open. A terminal may still be handling the payment, or Stax may be waiting for the gateway. Check the original transaction."),
}


def read_source(name, directory):
    url, checksum = SOURCES[name]
    if directory:
        raw = (directory / name).read_bytes()
    else:
        request = Request(url, headers={"User-Agent": "decline-catalog (+https://github.com/pwngh/decline)",
                                        "Accept": "text/markdown, text/plain;q=0.9"})
        with urlopen(request, timeout=20) as response:
            raw = response.read()
    if hashlib.sha256(raw).hexdigest() != checksum:
        raise ValueError(f"{name} changed since review. Check its field definitions before updating the digest.")
    return raw.decode("utf-8")


def cite(url, quote):
    return {"url": url, "quote": quote, "checkedAt": REVIEW}


def entry(field, code, row, sources):
    reason, action, meaning = row
    return {**NS, "field": field, "code": code, "processorText": meaning, "reason": reason,
            "errorKind": "gateway_state", "audience": "merchant", "cardStatus": "unknown",
            "baseAction": action, "rules": [], "sources": sources}


def response_200(markdown, path, method):
    definition = markdown.split("# OpenAPI definition", 1)[1].split("```json\n", 1)[1].split("\n```", 1)[0]
    return json.loads(definition)["paths"][path][method]["responses"]["200"]["content"]["application/json"]


def generate(directory):
    guide = read_source("payment-status.md", directory)
    queue = read_source("queue.md", directory)
    status_list = re.search(r"The status can be:\n\n((?:\* [A-Z]+\n)+)", guide)
    statuses = status_list.group(1).splitlines() if status_list else []
    codes = [line.removeprefix("* ") for line in statuses]
    terminal_codes = re.findall(r"^\s*\* \*\*([A-Z]+)\*\* - ", queue, re.MULTILINE)
    if sorted(codes) != sorted(STATUS_ROWS) or sorted(codes) != sorted(terminal_codes):
        raise ValueError("The two documented transaction status lists differ from the reviewed meanings.")
    rows = [entry("status", code, STATUS_ROWS[code], [cite(STATUS, code), cite(QUEUE, code)]) for code in codes]
    model = read_source("StaxTransaction.swift", directory)
    fields = ('public var success: Bool?', 'public var message: String?', 'case success', 'case message')
    if not all(name in {line.strip() for line in model.splitlines()} for name in fields):
        raise ValueError("Stax SDK transaction field bindings changed.")
    retrieved = response_200(read_source("get.md", directory), "/transaction/{id}", "get")
    queued = response_200(queue, "/terminal/charge/queue", "post")
    direct = response_200(read_source("direct.md", directory), "/terminal/charge", "post")
    for response in (retrieved, direct, queued):
        if response["schema"]["properties"]["success"]["type"] != "boolean":
            raise ValueError("Expected a native JSON boolean in the transaction success field.")
    waiting = "terminalservice.waiting"
    for name, response in (("direct", direct), ("queued", queued)):
        examples = [json.loads(ex["value"]) for ex in response["examples"].values()]
        if not any(ex.get("success") is False and ex.get("message") == waiting for ex in examples):
            raise ValueError(f"Could not corroborate the waiting flag and message for a {name} terminal charge.")
    rows.extend([
        entry("success", "true", ("processing_complete", "inspect_response",
              "Stax marked this transaction successful. Check its type and settlement details before fulfillment."),
              [cite(SDK + "#L53-L54", "success: Bool?"), cite(GET, "true")]),
        entry("success", "false", ("outcome_unconfirmed", "check_status_first",
              "Stax has not marked this transaction successful. Terminal charges can carry this flag before a final result is available. Check the original transaction status."),
              [cite(SDK + "#L53-L54", "success: Bool?"), cite(DIRECT, "false"), cite(QUEUE, "false")]),
        entry("message", waiting, ("transaction_pending", "check_status_first",
              "The terminal charge has no final result yet. It can be queued or waiting for the customer at the terminal. Check the status of the original transaction."),
              [cite(SDK + "#L56-L57", "message: String?"), cite(DIRECT, waiting), cite(QUEUE, waiting)]),
    ])
    scope = {**NS, "fields": {"status": len(codes), "success": 2, "message": 1},
             "codePatterns": {"status": "[A-Z]+", "success": "true|false",
                              "message": r"terminalservice\.[a-z]+(?:_[a-z]+)*"}}
    return {"processors": [scope], "entries": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Directory containing the source files named in SOURCES")
    parser.add_argument("--check", action="store_true", help="Check the Stax Pay profile in data/catalog.json")
    args = parser.parse_args()
    generated = generate(args.upstream)
    if args.check:
        catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
        actual = {key: [row for row in catalog_collection(catalog, key) if all(row.get(k) == v for k, v in NS.items())]
                  for key in ("processors", "entries")}
        if actual != generated:
            sys.exit("The Stax Pay catalog differs from the reviewed build.")
        print(f"Verified {len(generated['entries'])} Stax Pay assignments.")
    else:
        print(json.dumps(generated, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
