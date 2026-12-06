"""Verify Nuvei REST 2.0 non-3DS card-sale response assignments."""
import argparse
from catalog_format import catalog_collection
from decimal import Decimal
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen

from build_braintree import Tables
from build_usaepay_rest import plain, section

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {"processor": "nuvei", "api": "rest-v2-card-sale"}
STATUS, CODE = "result.status", "result.errors.code"
REST = "https://docs.nuvei.com/documentation/additional-links/rest-2-0/"
SPEC = "https://docs.nuvei.com/api/v2/main/downloads/json/Payments-API.json"
SALE = REST + "features/card-flows-operations/non-3d-secure/"
GUIDE = REST + "integration/response-handling/"
CARDS = REST + "integration/testing-cards/"
SALE_REQUEST = "example-post-payments-non-3ds-request"
SALE_RESPONSE = "example-payments-non-3ds-response"
ENDPOINTS = "payment-endpoints-extended-status-values"
DECLINES = "decline-statuses-with-http-status-code-200"
GROUP = "1000-decline-statuses-with-http-status-code-200"
CARD_TABLE = "visa-mastercard-and-amex"
DETAILS = {
    "1000.1162": ("Invalid transaction", "payment_declined", "The issuer declined the sale as an invalid transaction. "
                 "Review the payment details for the reason."),
    "1000.1167": ("Format error", "processing_error", "The issuer reported a format error. Read the payment response "
                 "for more detail before changing the request."),
}


def read(directory, filename, url):
    if directory is not None:
        return (directory / filename).read_text(encoding="utf-8")
    request = Request(url, headers={"User-Agent": "Decline catalog source verification", "Accept": "*/*"})
    with urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8")


def reference(name):
    return {"$ref": "#/components/schemas/" + name}


def check_schema(spec):
    operation = spec["paths"]["/payments"]["post"]
    responses = operation["responses"]
    schema = responses["201"]["content"]["application/json"]["schema"]
    models = spec["components"]["schemas"]
    base = models["BasePaymentsResponse"]
    result = models["ApiResultOutput"]
    errors = models["ResultError"]
    code = errors["properties"]["code"]
    status = result["properties"]["status"]
    if (spec["info"]["version"] != "2.3.56" or operation["operationId"] != "postPayments"
            or set(responses) != {"201", "400", "401", "403", "500"}
            or schema != reference("PaymentsFingerprintResponse")
            or reference("BasePaymentsResponse") not in models["PaymentsFingerprintResponse"]["allOf"]
            or base["properties"]["result"] != reference("ApiResultOutput") or "result" not in base["required"]
            or result["type"] != "object" or result["required"] != ["status"]
            or status["type"] != "string" or not {"approved", "declined"} <= set(status["enum"])
            or result["properties"]["errors"] != reference("ResultError") or errors["type"] != "object"
            or "code" in errors.get("required", []) or code["type"] != "string" or code["maxLength"] != 11):
        raise ValueError("Reviewed POST /payments response contract changed")
    # Only documented status tokens are valid input for this enum-valued field.
    return "|".join(re.escape(value) for value in status["enum"])


def tables(document, anchor):
    parser = Tables()
    parser.feed(section(document, anchor))
    return parser.rows


def cite(url, quote, date="2026-12-03"):
    return {"url": url, "checkedAt": date, "quote": quote}


def sale_example(document, anchor):
    block = re.search(r"<pre\b[^>]*>(.*?)</pre>", section(document, anchor), re.S)
    if not block:
        raise ValueError(f"Missing non-3DS card sale example at {anchor}")
    body = json.loads(plain(block[1]), parse_float=Decimal)
    card = body["paymentOption"].get("card")
    if body["transactionType"] != "Sale" or not isinstance(card, dict) or not card or "threeD" in card:
        raise ValueError(f"Review the non-3DS card sale binding at {anchor}")
    amount, currency = body["amount"], body["currency"]
    if (type(amount) not in (int, Decimal) or amount <= 0 or not isinstance(currency, str)
            or not re.fullmatch("[A-Z]{3}", currency)):
        raise ValueError(f"Review the sale amount and currency at {anchor}")
    return body


def build(directory):
    pattern = check_schema(json.loads(read(directory, "Payments-API.json", SPEC)))
    sale = read(directory, "sale.html", SALE)
    request = sale_example(sale, SALE_REQUEST)
    response = sale_example(sale, SALE_RESPONSE)
    if (response["result"]["status"] != "approved" or response["amount"] != request["amount"]
            or response["currency"] != request["currency"]):
        raise ValueError("Review the approved non-3DS sale example and its amount")

    guide = read(directory, "response-handling.html", GUIDE)
    statuses, = [values.split(", ") for path, values in tables(guide, ENDPOINTS) if path == "POST /payments"]
    if not {"approved", "declined"} <= set(statuses):
        raise ValueError("Reviewed sale statuses missing from the payment endpoint guide")
    scope_text = " ".join(plain(section(guide, DECLINES)).split())
    if "correct and successfully reached the financial institution" not in scope_text:
        raise ValueError("Review the scope of the issuer decline table")
    header, *details = tables(guide, GROUP)
    if header != ["Decline Status Code", "Decline Status Message"]:
        raise ValueError("Unexpected columns in Nuvei's 1000 decline table")
    declined_cards = section(read(directory, "testing-cards.html", CARDS), "cards-that-return-declined")
    card_header, *scenarios = tables(declined_cards, CARD_TABLE)
    if card_header != ["DECLINE REASON", "VISA", "MASTERCARD", "AMEX"]:
        raise ValueError("Unexpected columns in Nuvei's non-3DS test scenarios")

    common = {**SCOPE, "audience": "merchant", "cardStatus": "unknown", "rules": []}
    scope_sources = [cite(SPEC, "postPayments"), cite(SALE + "#" + SALE_REQUEST, '"transactionType": "Sale"')]
    entries = [{**common, "field": STATUS, "code": "declined", "reason": "payment_declined",
                "errorKind": "payment_decline", "baseAction": "inspect_response",
                "processorText": "Nuvei declined the card sale. If result.errors.code is present, "
                                 "look it up for the reason.",
                "sources": [cite(GUIDE + "#" + ENDPOINTS, "declined"), *scope_sources]}]
    entries.append({**common, "field": STATUS, "code": "approved", "reason": "approved",
                    "errorKind": "gateway_state", "baseAction": "inspect_response",
                    "processorText": "Nuvei approved the non-3DS card sale. Check the amount and currency on the sale "
                                     "response. Confirm receipt of funds during settlement reconciliation.",
                    "sources": [cite(SALE + "#" + SALE_RESPONSE, '"status": "approved"', "2026-12-04"),
                                cite(GUIDE + "#" + ENDPOINTS, "approved", "2026-12-04"),
                                cite(SPEC + "#/components/schemas/ApiResultOutput", "approved", "2026-12-04")]})
    for code, (label, reason, text) in DETAILS.items():
        if [message for key, message in details if key == code] != [label]:
            raise ValueError(f"Decline assignment changed for {code}")
        scenario, = [row for row in scenarios if row[0] == label.title()]
        if len(scenario) != len(card_header) or not all(re.search(r"[0-9]{13,19}", cell) for cell in scenario[1:]):
            raise ValueError(f"Named card test scenario missing for {code}")
        entries.append({**common, "field": CODE, "code": code, "reason": reason,
                        "errorKind": "issuer_decline", "baseAction": "inspect_response", "processorText": text,
                        "sources": [cite(GUIDE + "#" + GROUP, code),
                                    cite(GUIDE + "#" + DECLINES, "reached the financial institution"), cite(CARDS + "#" + CARD_TABLE, label.title()),
                                    *scope_sources]})
    return {"processors": [{**SCOPE, "fields": {STATUS: 2, CODE: len(DETAILS)},
                            "codePatterns": {STATUS: pattern, CODE: "[0-9]{4}[.][0-9]{4,6}"}}], "entries": entries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Directory with Payments-API.json, sale.html, "
                        "response-handling.html, and testing-cards.html")
    parser.add_argument("--check", action="store_true", help="Compare the generated profile with the catalog")
    args = parser.parse_args()
    try:
        group = build(args.upstream)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
            for key, rows in group.items():
                actual = [row for row in catalog_collection(catalog, key) if all(row[k] == v for k, v in SCOPE.items())]
                if actual != rows:
                    raise ValueError(f"Published Nuvei {key} differ from the reviewed build")
            print(f"Verified {len(group['entries'])} Nuvei card-sale assignments.")
        else:
            print(json.dumps(group, ensure_ascii=False, indent=2))
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"Cannot rebuild Nuvei card-sale assignments: {error}\n")


if __name__ == "__main__":
    main()
