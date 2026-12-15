"""Build the reviewed Checkout.com POST /payments 201 response fields."""
import argparse
from catalog_format import catalog_collection
from citation_excerpts import with_excerpts
import csv
import hashlib
from html.parser import HTMLParser
import json
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
NS = {"processor": "checkout.com", "api": "payments-201"}
REVIEW = "2026-12-03"
SPEC = "https://api-reference.checkout.com/v1/swagger.json"
CODES = "https://www.checkout.com/docs/developer-resources/codes/api-response-codes"
TEST_CARDS = "https://www.checkout.com/docs/developer-resources/testing/test-cards"
VISA_STOP_PAYMENT = "https://support.checkout.com/hc/en-us/articles/29172429613970-What-is-the-Visa-Stop-Payment-Service-VSPS"
WEBHOOKS = "https://support.checkout.com/hc/en-us/articles/31031607845778-Recommended-payment-webhooks"
APPROVALS = "10xxx_Approved"
SOFT_DECLINES = "20xxx_Soft_declines"
HARD_DECLINES = "30xxx_Hard_declines"
DECLINE_TYPES = {SOFT_DECLINES: "soft", HARD_DECLINES: "hard"}
RISK_SECTIONS = ("Client-level_response_codes", "Entity-level_response_codes", "Checkout.com-level_response_codes")
RISK_GUIDES = {
    "https://support.checkout.com/hc/en-us/articles/14327088369170-Understand-transaction-response-codes": "response_code",
    "https://support.checkout.com/hc/en-us/articles/28920327464082-Why-was-my-payment-risk-declined": "View full assessment",
    "https://support.checkout.com/hc/en-us/articles/28942221999762-Payment-declined-by-Checkout-com-global-risk-rules": "Payment timeline",
}
HARD_EXCLUSIONS = {"30016", "30017", "30018", "30019", "30020", "30045", "30401", "30402", "30403", "30404", "30405"}
SDK_REV = "39ba4dd960c4014a675f4746c1d3492306680fe1"
SDK_PATH = "test/payments/requestPayment.js"
SDK = f"https://github.com/checkout/checkout-sdk-node/blob/{SDK_REV}/{SDK_PATH}"
ADAPTER_REV = "c5815054e22b7aece06c54795b4956b55eec45eb"
ADAPTER_PATH = "src/providers/decline-codes.ts"
ADAPTER = f"https://github.com/gox-ai/two-minute-billing/blob/{ADAPTER_REV}/{ADAPTER_PATH}"

SOURCES = {
    "swagger.json": (SPEC, None),
    "response-codes.html": (CODES, None),
    "test-cards.html": (TEST_CARDS, None),
    "requestPayment.js": (f"https://raw.githubusercontent.com/checkout/checkout-sdk-node/{SDK_REV}/{SDK_PATH}",
                          "3bce89a348f27ada0a3399f25189666b378685a228b38129db4df8e5b5a5a86a"),
    "decline-codes.ts": (f"https://raw.githubusercontent.com/gox-ai/two-minute-billing/{ADAPTER_REV}/{ADAPTER_PATH}",
                         "e659f06b2c1b53b07ca2fdc08aa6a5a06efbbdb93d46118a00025c35eb213c68"),
}
SCHEMA_DIGEST = "449d4cd6e56c104404eadb748ddfccb7b6268a65e27872e5cad70c4261464984"
CODE_ROWS_DIGEST = "1bfa2bcdd5c1c7e1219e0d229600b84d09864a4a0a392c096eba750505a04c9f"
HARD_ROWS_DIGEST = "48d8fb9561eee51dfe6b1b5913fc1b9ad766951085de397a39b79e0844a028a8"
SOFT_ROWS_DIGEST = "2209647b9ec24200cf69671da0c8058eef4647971fdf7fb0f4a0933f697bf5eb"
RISK_ROWS_DIGEST = "4de63f6650b99538296592eb913b554d16a20565d9b5ff9ee2e07715c9baac90"
SDK_SPANS = {"10000": (9, 25), "20005": (906, 921)}

RESPONSE_CODES = {
    "10000": ("approved", "gateway_state", "unknown", "inspect_response",
              "Checkout.com approved the requested operation. Check the payment’s capture status before fulfillment."),
    "20005": ("do_not_honor", "payment_decline", "unknown", "contact_customer",
              "The payment was declined without a specific reason. The customer can ask their card issuer or choose another payment method."),
    "20051": ("insufficient_funds", "payment_decline", "unknown", "contact_customer",
              "The available funds did not cover the payment. Ask the customer to choose another payment method in checkout."),
    "200N7": ("cvv_mismatch", "payment_decline", "reverify", "reverify_card",
              "The card security code failed verification. Ask the customer to check it in the secure payment form."),
}
STATUSES = {
    "Authorized": ("approved", "gateway_state", "unknown", "inspect_response",
                   "The payment was authorized. Confirm capture before fulfillment."),
    "Pending": ("payment_pending", "gateway_state", "unknown", "check_status_first",
                "The payment outcome is pending. Follow the original payment record or webhook for its final status."),
    "Card Verified": ("processing_complete", "gateway_state", "unknown", "inspect_response",
                      "Card verification succeeded. Confirm a separate completed payment before treating the order as paid."),
    "Declined": ("payment_declined", "gateway_state", "unknown", "inspect_response",
                 "Checkout.com reports a declined payment. Read its response code and payment details for the reason."),
    "Retry Scheduled": ("payment_pending", "gateway_state", "unknown", "check_status_first",
                        "A retry was scheduled. Follow the original payment for its outcome before submitting another payment."),
}


class DocTables(HTMLParser):
    """Read table cells and prose grouped by server-rendered section anchors."""

    def __init__(self):
        super().__init__()
        self.tables = {}
        self.prose = {}
        self.prose_depth = 0
        self.section = None
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "span":
            attributes = dict(attrs)
            if "data-content" in attributes and "id" in attributes:
                self.section = attributes.get("id")
        elif tag == "tr":
            self.row = []
        elif tag == "td" and self.row is not None:
            self.cell = []
        elif tag in {"li", "p"}:
            self.prose_depth += 1

    def handle_data(self, text):
        if self.cell is not None:
            self.cell.append(text)
        if self.prose_depth and self.section:
            self.prose.setdefault(self.section, []).append(text)

    def handle_endtag(self, tag):
        if tag == "td" and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row is not None:
            if self.row and self.section:
                self.tables.setdefault(self.section, []).append(self.row)
            self.row = None
        elif tag in {"li", "p"} and self.prose_depth:
            self.prose_depth -= 1


def response_rows(html):
    parser = DocTables()
    parser.feed(html)
    rows, sections = {}, {}
    for section in (APPROVALS, *DECLINE_TYPES, *RISK_SECTIONS):
        for code, *cells in parser.tables.get(section, []):
            if re.fullmatch(r"[0-9][0-9A-Z]{4}", code):
                if code in rows:
                    raise ValueError(f"Checkout.com documents {code} in more than one response row")
                rows[code] = cells
                sections[code] = section
    return rows, sections


def read_source(name, directory):
    url, checksum = SOURCES[name]
    if directory:
        raw = (directory / name).read_bytes()
    else:
        request = Request(url, headers={"User-Agent": "Mozilla/5.0"})
        with urlopen(request, timeout=20) as response:
            raw = response.read()
    if checksum and hashlib.sha256(raw).hexdigest() != checksum:
        raise ValueError(f"The pinned Checkout.com source {name} has changed")
    return raw.decode("utf-8")


def digest(value):
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return hashlib.sha256(encoded).hexdigest()


def payment_schema(spec):
    responses = spec["paths"]["/payments"]["post"]["responses"]
    model = responses["201"]["content"]["application/json"]["schema"]
    if model != {"$ref": "#/components/schemas/PaymentResponse"}:
        raise ValueError("The POST /payments 201 response no longer uses PaymentResponse")
    fields = spec["components"]["schemas"]["PaymentResponse"]["properties"]
    if fields["response_code"]["type"] != "string" or set(fields["status"]["enum"]) != STATUSES.keys():
        raise ValueError("The PaymentResponse code type or status values have changed")
    return {field: fields[field] for field in ("approved", "status", "response_code", "retry")}


def cite(url, quote):
    return {"url": url, "quote": quote, "checkedAt": REVIEW}


def entry(field, code, row, sources):
    reason, kind, card_status, action, meaning = row
    return {**NS, "field": field, "code": code, "processorText": meaning, "reason": reason,
            "errorKind": kind, "audience": "merchant", "cardStatus": card_status,
            "baseAction": action, "rules": [], "sources": sources}


def reviewed_declines():
    path = ROOT / "scripts/checkout-declines.tsv"
    with path.open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source, delimiter="\t"))
    by_code = {row["code"]: row for row in rows}
    if len(by_code) != len(rows) or by_code.keys() & RESPONSE_CODES.keys():
        raise ValueError("Checkout.com contains duplicate response codes")
    return by_code


def adapter_links(lines):
    start = lines.index("export const CHECKOUTCOM_CODE_TABLE: Record<string, string> = {") + 1
    end = lines.index("};", start)
    links = {}
    for index in range(start, end):
        match = re.match(r'^\s*"([0-9][0-9A-Z]{4})":', lines[index])
        if match:
            code = match[1]
            if code in links:
                raise ValueError(f"Duplicate Checkout.com adapter key {code}")
            links[code] = f"{ADAPTER}#L{index + 1}"
    return links


def check_card_tests(html, declines):
    parser = DocTables()
    parser.feed(html)
    expected = {code: row["evidence_url"].removeprefix(TEST_CARDS + "#") for code, row in declines.items()
                if row["evidence_url"].startswith(TEST_CARDS + "#")}
    outcome_columns = {"Response_code_tests": 0, "Default_cards_and_responses": 2}
    for code, section in expected.items():
        column = outcome_columns.get(section)
        if column is not None:
            matches = any(len(row) > column and row[column] == code for row in parser.tables.get(section, []))
        elif code == "20150" and section == "Non-3D_Secure_enabled_cards":
            prose = " ".join(" ".join(parser.prose.get(section, [])).split())
            matches = re.search(r"\bresponse_code field returns the code 20150\b", prose) is not None
        else:
            matches = False
        if not matches:
            raise ValueError(f"The reviewed Checkout.com card test for {code} has changed")


RECOMMENDATION = "processing.recommendation_code"
MASTERCARD_ADVICE = "processing.partner_merchant_advice_code"
ADVICE_URL = "https://www.checkout.com/docs/developer-resources/codes/recommendation-codes"


def advice_entries():
    # These two tables share a code but have different scopes. Neither identifies a billing agreement.
    rows = [
        (RECOMMENDATION, "03", "Checkout.com recommends stopping this payment. Do not try it again."),
        (MASTERCARD_ADVICE, "03", "Mastercard advises against another attempt. Do not infer a specific cause."),
        (MASTERCARD_ADVICE, "21", "Stop this payment. Confirm the scope of the cancellation before changing future billing."),
    ]
    source = {"url": ADVICE_URL, "quote": "Do not try again", "checkedAt": "2026-12-15"}
    return [entry(field, code, ("payment_stopped", "network_advice", "unknown", "stop", meaning), [source])
            for field, code, meaning in rows]


def generate(directory):
    schema = payment_schema(json.loads(read_source("swagger.json", directory)))
    if digest(schema) != SCHEMA_DIGEST:
        raise ValueError("The reviewed PaymentResponse field definitions have changed")
    rows, sections = response_rows(read_source("response-codes.html", directory))
    expected_sections = {"10000": APPROVALS, "20005": SOFT_DECLINES, "20051": SOFT_DECLINES, "200N7": SOFT_DECLINES}
    if ({code: sections.get(code) for code in expected_sections} != expected_sections
            or digest({code: rows[code] for code in expected_sections}) != CODE_ROWS_DIGEST):
        raise ValueError("The reviewed Checkout.com response table rows have changed")
    declines = reviewed_declines()
    hard_rows = {code: row for code, row in rows.items() if sections[code] == HARD_DECLINES}
    hard_codes = {code for code, row in declines.items() if row["classification"] == "hard"}
    if (hard_codes & HARD_EXCLUSIONS or hard_rows.keys() != hard_codes | HARD_EXCLUSIONS
            or digest(hard_rows) != HARD_ROWS_DIGEST):
        raise ValueError("The reviewed Checkout.com hard decline section has changed")
    soft_rows = {code: rows.get(code) for code, row in declines.items() if row["classification"] == "soft"}
    if digest(soft_rows) != SOFT_ROWS_DIGEST:
        raise ValueError("The reviewed Checkout.com soft decline rows have changed")
    risk_rows = {code: [sections[code], *row] for code, row in rows.items() if sections[code] in RISK_SECTIONS}
    risk_codes = {code for code, row in declines.items() if row["classification"] == "risk"}
    if risk_codes != risk_rows.keys() or digest(risk_rows) != RISK_ROWS_DIGEST:
        raise ValueError("The reviewed Checkout.com risk response tables have changed")
    check_card_tests(read_source("test-cards.html", directory), declines)

    sdk = read_source("requestPayment.js", directory).splitlines()
    adapter = adapter_links(read_source("decline-codes.ts", directory).splitlines())
    entries = []
    for code, row in RESPONSE_CODES.items():
        if code in SDK_SPANS:
            first, last = SDK_SPANS[code]
            fixture = "\n".join(sdk[first - 1:last])
            if (f"response_code: '{code}'" not in fixture or ".post('/payments')" not in fixture
                    or not re.search(r"\.reply\(\s*201,", fixture)):
                raise ValueError(f"The pinned SDK fixture no longer shows {code} in a 201 payment body")
            source = f"{SDK}#L{first}-L{last}"
        else:
            if code not in adapter:
                raise ValueError(f"Expected one reviewed {code} key in the Checkout.com adapter table")
            source = adapter[code]
        sources = [cite(f"{CODES}#{sections[code]}", code), cite(source, code)]
        result = entry("response_code", code, row, sources)
        if sections[code] == SOFT_DECLINES:
            result["processorDeclineType"] = "soft"
        entries.append(result)

    for code in schema["status"]["enum"]:
        sources = [cite(SPEC, code)]
        if code in {"Card Verified", "Retry Scheduled"}:
            sources.append(cite(WEBHOOKS, "Card verified" if code == "Card Verified" else "Payment retry scheduled"))
        entries.append(entry("status", code, STATUSES[code], sources))

    for code, row in declines.items():
        section = sections.get(code)
        classification = "risk" if section in RISK_SECTIONS else DECLINE_TYPES.get(section)
        if classification != row["classification"]:
            raise ValueError(f"Checkout.com decline {code} is outside its reviewed section")
        sources = [cite(f"{CODES}#{section}", code)]
        if code in adapter:
            sources.append(cite(adapter[code], code))
        if row["evidence_url"]:
            quote = RISK_GUIDES.get(row["evidence_url"], code)
            sources.append(cite(row["evidence_url"], quote))
        if code == "20012":
            sources.append(cite(VISA_STOP_PAYMENT, code))
        if len(sources) < 2:
            raise ValueError(f"Checkout.com decline {code} needs payment evidence")
        meaning = tuple(row[key] for key in ("reason", "error_kind", "card_status", "action", "processor_text"))
        result = entry("response_code", code, meaning, sources)
        if section in DECLINE_TYPES:
            result["processorDeclineType"] = DECLINE_TYPES[section]
        entries.append(result)

    scope = {**NS, "fields": {"response_code": len(RESPONSE_CODES) + len(declines), "status": len(STATUSES)},
             "codePatterns": {"response_code": "[0-9][0-9A-Z]{4}", "status": "[A-Z][a-z]+(?: [A-Z][a-z]+)*"}}
    advice = advice_entries()
    for field in (RECOMMENDATION, MASTERCARD_ADVICE):
        scope["fields"][field] = sum(row["field"] == field for row in advice)
        scope["codePatterns"][field] = "[0-9]{2}"
    entries.extend(advice)
    return {"processors": [scope], "entries": with_excerpts(entries)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Directory with the reviewed files named in SOURCES")
    parser.add_argument("--check", action="store_true", help="Check the Checkout.com profile in data/catalog.json")
    args = parser.parse_args()
    generated = generate(args.upstream)
    if not args.check:
        print(json.dumps(generated, indent=2, ensure_ascii=False))
        return
    catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
    actual = {key: [row for row in catalog_collection(catalog, key) if all(row.get(k) == v for k, v in NS.items())]
              for key in ("processors", "entries")}
    # The indexed catalog groups entries by field. Compare the rows without their order.
    canonical = lambda rows: sorted(json.dumps(row, ensure_ascii=False, sort_keys=True) for row in rows)
    if any(canonical(actual[key]) != canonical(generated[key]) for key in generated):
        sys.exit("The Checkout.com catalog differs from the reviewed build")
    print(f"Verified {len(generated['entries'])} Checkout.com assignments.")


if __name__ == "__main__":
    main()
