"""Build the documented Stax Pay transaction fields, or check them against the catalog."""
import argparse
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
SOURCES = {
    "payment-status.md": (STATUS + ".md", "60f0e37b62ab2c652d3d7ead5c4b4e1c7bcad871a2f57297d8b5b6a980c66643"),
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
    scope = {**NS, "fields": {"status": len(codes)}, "codePatterns": {"status": "[A-Z]+"}}
    return {"processors": [scope], "entries": rows}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Directory containing the source files named in SOURCES")
    parser.add_argument("--check", action="store_true", help="Check the Stax Pay profile in data/catalog.json")
    args = parser.parse_args()
    generated = generate(args.upstream)
    if args.check:
        catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
        actual = {key: [row for row in catalog[key] if all(row.get(k) == v for k, v in NS.items())]
                  for key in ("processors", "entries")}
        if actual != generated:
            sys.exit("The Stax Pay catalog differs from the reviewed build.")
        print(f"Verified {len(generated['entries'])} Stax Pay assignments.")
    else:
        print(json.dumps(generated, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
