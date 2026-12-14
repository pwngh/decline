"""Build Visa's decline response codes from its published rules, or check them against the catalog."""
import argparse
from catalog_format import catalog_collection
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen

from pypdf import PdfReader

ROOT = Path(__file__).resolve().parents[1]
EDITION = "2026-10-24"
NS = {"processor": "visa", "api": f"core-rules-{EDITION}"}
FIELD = "responseCode"
REVIEW = "2026-12-14"
RULES = "https://usa.visa.com/dam/VCOM/download/about-visa/visa-rules-public.pdf"
# Visa replaces this file with each edition. A new digest means a new edition to review, under a new profile name.
DIGEST = "84d9e2418470c99d09b1ef3a7ebf2255ccc64c43acd4a45ae79928a4064a28f7"
TABLE_PAGES = (547, 548, 549)
STOP_PAYMENT_PAGE = 258
NEVER = ("After receiving a Category 1 Decline Response code, a Merchant must never resubmit an Authorization Request "
         "or Account Verification for the same Payment Credential")
LIMIT = "Reattempt permitted (up to 20 attempts in 30 days)"
CATEGORIES = {
    1: ("Issuer will never approve",
        "Visa category 1: never resubmit an authorization or account verification with the same payment credential."),
    2: ("Issuer cannot approve at this time", "Visa category 2: reattempts are limited to 20 in 30 days."),
    3: ("Data quality – Revalidate payment information",
        "Visa category 3: revalidate the payment information. Reattempts are limited to 20 in 30 days."),
}
# code: (category, reason, action, card status, meaning)
ROWS = {
    "04": (1, "card_retention_requested", "stop", "retire",
           "The issuer asks for the card to be picked up and indicates no fraud."),
    "07": (1, "card_retention_requested", "stop", "retire",
           "The issuer asks for the card to be picked up and marks the account as fraudulent."),
    "12": (1, "invalid_request", "stop", "unknown",
           "The issuer treats the transaction as invalid."),
    "14": (1, "invalid_card", "ask_new_card", "retire",
           "No account has this number. Ask the customer for the correct card or another payment method."),
    "15": (1, "invalid_card", "ask_new_card", "retire",
           "The first eight digits of the account number match no issuer. Ask the customer for the correct card or another payment method."),
    "41": (1, "lost_or_stolen", "stop", "retire", "The card was reported lost."),
    "43": (1, "lost_or_stolen", "stop", "retire", "The card was reported stolen."),
    "46": (1, "account_closed", "ask_new_card", "retire",
           "The account is closed. Ask the customer for another payment method."),
    "57": (1, "not_permitted", "ask_new_card", "unknown",
           "The cardholder’s account does not permit this transaction. Ask the customer for another payment method."),
    "R0": (1, "payment_stopped", "stop", "unknown",
           "The issuer declined with an instruction to stop this payment."),
    "R1": (1, "payment_stopped", "stop_recurring", "unknown",
           "The issuer holds a stop payment instruction covering all future payments. Stop the recurring payments it covers."),
    "R3": (1, "payment_stopped", "stop_recurring", "unknown",
           "The issuer holds a stop payment instruction covering all merchants. Stop the recurring payments it covers."),
    "03": (2, "merchant_config", "fix_merchant_setup", "unknown",
           "The issuer does not accept the merchant identification. Check the merchant setup with the acquirer."),
    "19": (2, "reentry_requested", "check_status_first", "unknown",
           "The issuer asks for the transaction to be entered again. Check the status of the original first."),
    "39": (2, "no_account", "contact_customer", "unknown",
           "The card has no credit account. The customer can choose another account or payment method."),
    "51": (2, "insufficient_funds", "contact_customer", "unknown",
           "The account lacks the funds for this amount. Contact the customer using a neutral payment message."),
    "52": (2, "no_account", "contact_customer", "unknown",
           "The card has no checking account. The customer can choose another account or payment method."),
    "53": (2, "no_account", "contact_customer", "unknown",
           "The card has no savings account. The customer can choose another account or payment method."),
    "59": (2, "suspected_fraud", "inspect_response", "unknown",
           "The issuer suspects fraud. Review the transaction before any further attempt."),
    "61": (2, "limit_exceeded", "contact_customer", "unknown",
           "The amount exceeds the issuer’s approval limit. The cardholder can check the limit with their issuer."),
    "62": (2, "account_restricted", "call_issuer", "unknown",
           "The card cannot be used in this region or country. The cardholder can ask the issuer about the restriction."),
    "65": (2, "limit_exceeded", "contact_customer", "unknown",
           "The account exceeded its withdrawal frequency limit. The response supplies no reset time."),
    "75": (2, "limit_exceeded", "call_issuer", "unknown",
           "The cardholder used up the permitted PIN attempts. The issuer can advise the cardholder on access."),
    "78": (2, "account_restricted",
           "call_issuer", "unknown",
           "The account is temporarily blocked, as a card can be before its first use. The cardholder can ask the issuer to lift the block."),
    "83": (2, "suspected_fraud", "inspect_response", "unknown",
           "Visa declined the transaction for a fraud or security reason. Review the transaction before any further attempt."),
    "86": (2, "pin_verification_failed", "contact_customer", "unknown",
           "The issuer could not verify the PIN. Any PIN entry belongs on the payment terminal."),
    "91": (2, "timeout_or_unknown", "check_status_first", "unknown",
           "The issuer or a payment switch was unavailable. Reconcile the transaction with the acquirer."),
    "93": (2, "not_permitted", "inspect_response", "unknown",
           "The issuer cannot complete the transaction because it would violate a law. Review the transaction with the acquirer."),
    "96": (2, "processing_error", "check_status_first", "unknown",
           "A processing system malfunctioned. Reconcile the transaction before making another request."),
    "5C": (2, "not_permitted", "contact_customer", "unknown",
           "The issuer blocks this transaction or does not support it. The customer can use another payment method or ask their issuer."),
    "9G": (2, "not_permitted", "contact_customer", "unknown",
           "The cardholder blocked this transaction. Contact the cardholder."),
    "N3": (2, "not_permitted", "contact_customer", "unknown",
           "Cash service is not available for this card or transaction."),
    "N4": (2, "limit_exceeded", "contact_customer", "unknown",
           "The cash amount requested exceeds the issuer’s limit or the approved limit."),
    "54": (3, "expired_card", "reverify_card", "reverify",
           "The card has expired or the request carried no expiration date. Ask the customer to confirm the card details."),
    "55": (3, "pin_verification_failed", "contact_customer", "unknown",
           "The PIN was incorrect or missing. Any PIN entry belongs on the payment terminal."),
    "82": (3, "security_error", "inspect_response", "unknown",
           "A card authentication check failed: the online card authentication method, dCVV, iCVV or CVV result was negative. "
           "Review how the card data was read and sent."),
    "6P": (3, "verification_mismatch",
           "contact_customer", "unknown",
           "The cardholder identification sent with the transaction does not match the issuer’s records. The customer can correct it."),
    "N7": (3, "cvv_mismatch", "reverify_card", "unknown",
           "The issuer declined because the card security code check failed. Ask the customer to verify the code."),
    "70": (3, "authentication_required", "complete_authentication", "unknown",
           "The issuer requires a PIN for this transaction. Visa lists this code for its CEMEA and Europe regions."),
    "1A": (3, "authentication_required", "complete_authentication", "unknown",
           "The issuer requires additional customer authentication. Visa lists this code for its CEMEA and Europe regions."),
}
NETWORK = {"83"}
# Each row of the table as read: code, category, Visa's label, effective date and regional scope.
TABLE_DIGEST = "93d1f86fe339bd9cb02d728ba926b8d58aff4504f627413834d7f6869583ee0b"
STOP_PAYMENT = ("R1", "R3")


def read_rules(directory):
    if directory:
        raw = (directory / "visa-rules-public.pdf").read_bytes()
    else:
        request = Request(RULES, headers={"User-Agent": "decline-catalog (+https://github.com/pwngh/decline)"})
        with urlopen(request, timeout=120) as response:
            raw = response.read()
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("Visa published a different rules file. Review Table 7-2 in the new edition before updating the digest.")
    return PdfReader(BytesIO(raw)).pages


def page_text(pages, number):
    return " ".join(pages[number - 1].extract_text().split())


def table(pages):
    """Read each code in Table 7-2 with its category, wording and page."""
    found, category = {}, None
    item = re.compile(r"Category ([1-4]): | l (?:(Effective [0-9]+ [A-Z][a-z]+ [0-9]{4}) )?"
                      r"(In the CEMEA Region, Europe Region: )?([0-9A-Z]{2}) \(([^)]*)\)")
    for number in TABLE_PAGES:
        text = page_text(pages, number)
        if "Table 7-2: Decline Response Code Use" not in text:
            raise ValueError(f"Table 7-2 is no longer on PDF page {number}")
        for match in item.finditer(text):
            if match[1]:
                category = int(match[1])
                continue
            if category is None or match[4] in found:
                raise ValueError(f"Unexpected Table 7-2 row for {match[4]}")
            found[match[4]] = (category, match[5], number, match[2], bool(match[3]))
    return found


def generate(directory):
    pages = read_rules(directory)
    text = {number: page_text(pages, number) for number in (*TABLE_PAGES, STOP_PAYMENT_PAGE)}
    printed = "".join(text[TABLE_PAGES[0]].split())
    if "24October2026" not in printed or "ID# 0030640 Edition: Oct 2026" not in text[TABLE_PAGES[-1]]:
        raise ValueError("The rules edition or the rule identifier for Table 7-2 changed")
    joined = " ".join(text[number] for number in TABLE_PAGES)
    titles = dict(re.findall(r"Category ([1-4]): (.+?)(?= l | All other)", joined))
    if {int(number): title for number, title in titles.items() if number != "4"} != {n: t for n, (t, _) in CATEGORIES.items()}:
        raise ValueError("The Table 7-2 category titles changed")
    if joined.count(NEVER) != 1 or joined.count(LIMIT) != 3 or "Category 4: Generic response codes All other Decline Response codes" not in joined:
        raise ValueError("The Table 7-2 reattempt limits changed")
    found = table(pages)
    listed = joined[joined.index("Category 1:"):joined.index("Category 4:")]
    if listed.count(" l ") != len(found):
        raise ValueError("Table 7-2 has a row this builder did not read")
    facts = sorted((code, *row[:2], row[3], row[4]) for code, row in found.items())
    digest = hashlib.sha256(json.dumps(facts, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    if digest != TABLE_DIGEST or {code: row[0] for code, row in found.items()} != {code: row[0] for code, row in ROWS.items()}:
        raise ValueError("Table 7-2 differs from the reviewed codes, categories or labels")
    entries = []
    for code, (category, reason, action, card_status, meaning) in ROWS.items():
        sources = [{"url": f"{RULES}#page={found[code][2]}", "quote": code, "checkedAt": REVIEW}]
        if code in STOP_PAYMENT:
            if f" {code} ({found[code][1]})" not in text[STOP_PAYMENT_PAGE]:
                raise ValueError(f"The stop payment rule no longer names {code}")
            sources.append({"url": f"{RULES}#page={STOP_PAYMENT_PAGE}", "quote": code, "checkedAt": REVIEW})
        entries.append({**NS, "field": FIELD, "code": code, "processorText": f"{meaning} {CATEGORIES[category][1]}",
                        "networkDeclineCategory": category,
                        "reason": reason, "errorKind": "network_response" if code in NETWORK else "issuer_decline",
                        "audience": "merchant",
                        "cardStatus": card_status, "baseAction": action, "rules": [], "sources": sources})
    scope = {**NS, "fields": {FIELD: len(entries)}, "codePatterns": {FIELD: "[0-9A-Z]{2}"}}
    return {"processors": [scope], "entries": entries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Directory containing visa-rules-public.pdf")
    parser.add_argument("--check", action="store_true", help="Check the Visa profile in data/catalog.json")
    args = parser.parse_args()
    try:
        generated = generate(args.upstream)
    except (OSError, ValueError) as error:
        sys.exit(f"Visa build failed: {error}")
    if args.check:
        catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
        actual = {key: [row for row in catalog_collection(catalog, key) if all(row.get(k) == v for k, v in NS.items())]
                  for key in ("processors", "entries")}
        if actual != generated:
            sys.exit("The Visa catalog differs from the reviewed build.")
        print(f"Verified {len(generated['entries'])} Visa decline response codes.")
    else:
        print(json.dumps(generated, indent=2, ensure_ascii=False))


if __name__ == "__main__":
    main()
