"""Verify the documented Authorize.net transaction webhook response codes by event."""
import argparse
from catalog_format import catalog_collection
from html import unescape
import json
from pathlib import Path
import re

from build_authorizenet import ROOT, cite, read_input

DATE = "2026-12-04"
GUIDE = "https://developer.authorize.net/api/reference/features/webhooks.html"
CARD = "https://developer.authorize.net/api/reference/features/credit-card-tutorial.html"
FIELD = "payload.responseCode"
HISTORY = "Retrieve_a_Specific_Notification's_History"
REPORTING = "Webhooks_and_Reporting_Considerations"
# Keep the event, numeric payload code, and sample together. The delivery log has its own status.
SAMPLES = (
    ("authcapture.created", 0, HISTORY, "code-js-failed", "outcome_unconfirmed",
     "This authorization-and-capture notification carries a zero response code. Retrieve the transaction by its payload ID to determine the payment outcome."),
    ("authcapture.created", 1, "Payment_Events", "code-js-payment_payload", "approved",
     "The authorization-and-capture notification reports approval at the time of the event. Retrieve the transaction by its payload ID for its current status and settlement details."),
    ("fraud.held", 4, "Fraud_Events", "code-js-AFDS_held_payload", "held_for_review",
     "The fraud filter held the transaction for review. Check its current status before taking a further payment action."),
    ("fraud.approved", 1, "Fraud_Events", "code-js-AFDS_approved_payload", "fraud_review_approved",
     "A previously held transaction passed fraud review. Retrieve the transaction by its payload ID to check its payment and settlement status."),
)


def section(html, anchor):
    match = re.search(r'<h[2-4]\b[^>]*\bid="' + re.escape(anchor) + r'"[^>]*>(.*?)(?=<h[2-4]\b|\Z)', html, re.S)
    if not match:
        raise ValueError(f"Missing source section {anchor}")
    return match[1]


def text(markup):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def generate(directory):
    guide = read_input("webhooks.html", GUIDE, directory).decode()
    card = read_input("credit-card-tutorial.html", CARD, directory).decode()
    if "1 - Approved" not in text(section(card, "Response_Code")):
        raise ValueError("Review the standard card approval code")

    semantics = {
        "Payment_Events": ["net.authorize.payment.authcapture.created Notifies you that an authorization and capture transaction was created."],
        "Fraud_Events": ["net.authorize.payment.fraud.held Notifies you that a transaction was held as suspicious.",
                         "net.authorize.payment.fraud.approved Notifies you that a previously held transaction was approved."],
        "Unique_API_Fields_in_the_Payload": [
            "use standard Authorize.net API fields",
            "entityName - one of several payload types: transaction",
            "id - one of the four primary IDs returned by the API request that created the resource: transId",
            "The type of ID shown in the id attribute corresponds to the type shown in the entityName field.",
        ],
        REPORTING: ["current status of the transaction, call the getTransactionDetails API method"],
    }
    for anchor, phrases in semantics.items():
        passage = text(section(guide, anchor))
        if any(phrase not in passage for phrase in phrases):
            raise ValueError(f"Review the documented meaning under {anchor}")

    profiles = {}
    entries = []
    for suffix, code, anchor, sample_id, reason, description in SAMPLES:
        event = "net.authorize.payment." + suffix
        block = section(guide, anchor)
        match = re.search(r'<textarea\b[^>]*\bid="' + sample_id + r'"[^>]*>(.*?)</textarea>', block, re.S)
        if not match:
            raise ValueError(f"Missing webhook example {sample_id}")
        notification = json.loads(unescape(match[1]))
        payload = notification["payload"]
        value = payload["responseCode"]
        transaction_id = payload.get("id")
        if not isinstance(transaction_id, str) or not transaction_id.strip():
            raise ValueError(f"Missing transaction ID in {sample_id}")
        if (notification["eventType"] != event or payload["entityName"] != "transaction"
                or type(value) is not int or value != code):
            raise ValueError(f"Review the event and numeric payload code for {sample_id}")
        if anchor == HISTORY and notification.get("deliveryStatus") != "Failed":
            raise ValueError("Review the delivery history example")

        api = "webhook-" + suffix.replace(".", "-")
        scope = {"processor": "authorize.net", "api": api}
        profile = profiles.setdefault(api, {**scope, "fields": {FIELD: 0},
                                           "codePatterns": {FIELD: "0|[1-9][0-9]*"}})
        profile["fields"][FIELD] += 1
        sources = [cite(GUIDE + "#" + anchor, f'"responseCode": {code}', DATE),
                   cite(GUIDE + "#" + REPORTING, "getTransactionDetails", DATE)]
        if reason == "approved":
            sources.append(cite(CARD + "#Response_Code", "1 - Approved", DATE))
        entries.append({**scope, "field": FIELD, "code": str(code), "processorText": description,
                        "reason": reason, "errorKind": "gateway_state", "audience": "merchant",
                        "cardStatus": "unknown", "baseAction": "check_status_first", "rules": [], "sources": sources})
    return {"processors": list(profiles.values()), "entries": entries}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream-dir", type=Path, help="Read webhooks.html and credit-card-tutorial.html locally")
    parser.add_argument("--check", action="store_true", help="Compare with the bundled webhook profiles")
    args = parser.parse_args()
    result = generate(args.upstream_dir)
    if args.check:
        catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
        apis = {row["api"] for row in result["processors"]}
        for key, expected in result.items():
            rows = [row for row in catalog_collection(catalog, key) if row["processor"] == "authorize.net" and row["api"] in apis]
            if rows != expected:
                raise SystemExit(f"Webhook {key} differ from the verified examples")
        print(f"Verified {len(result['entries'])} webhook assignments across {len(apis)} events.")
    else:
        print(json.dumps(result, indent=2, ensure_ascii=False))
