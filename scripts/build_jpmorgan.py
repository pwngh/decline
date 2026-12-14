"""Reproduce J.P. Morgan Online Payments v2 POST /payments outcomes."""
import argparse
from catalog_format import catalog_collection
import csv
import hashlib
import json
import re
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {"processor": "jpmorgan", "api": "online-payments-v2"}
PORTAL = "https://developer.payments.jpmorgan.com/"
OAS = PORTAL + "api/oas/commerce/online-payments/online-payments/online-payments/v2/openapi.json"
CODES_PATH = "api/commerce/online-payments/online-payments/error-codes"
TEST_PATH = "docs/commerce/online-payments/testing"
GUIDE_DIR = "docs/commerce/online-payments/capabilities/online-payments/how-to/"
PARTIAL = PORTAL + GUIDE_DIR + "auth-and-capture-payment#partial-authorization-support"
TESTING = PORTAL + TEST_PATH + "#payment-response-1"
CODES = PORTAL + CODES_PATH + "#successful-responses-200299"
MARKDOWN = PORTAL + "api/llm-content?path=en%2F"
REV = "3b701e093eadce7241cee438b8a8ec16abe6b285"
TRANSFORMERS = "crates/hyperswitch_connectors/src/connectors/jpmorgan/transformers.rs"
DECODER = f"https://github.com/juspay/hyperswitch/blob/{REV}/{TRANSFORMERS}"
FILES = {
    # The portal serves byte variants of one OpenAPI version, depending on where the request arrives, so the file has
    # no digest. OAS_DIGEST pins the payment operation and the four schemas this profile reads from it.
    "openapi.json": (OAS, None),
    "testing.md": (MARKDOWN + TEST_PATH.replace("/", "%2F") + ".md",
                   "932a45780ccb2364e2839ac54dbb1a0b93b61f347bd00d8ce5657f3fd6f8355a"),
    "authorize-and-capture.md": (MARKDOWN + GUIDE_DIR.replace("/", "%2F") + "authorize-and-capture-a-payment.md",
                                 "ee91a67ef8babaf35eda8e1fedd82c4fe337cda19b3d29485c17b035d737aea3"),
    "error-codes.md": (MARKDOWN + CODES_PATH.replace("/", "%2F") + ".md",
                       "86e9d7ece504ff84d832c00ecd447894da196be35c009f3ec4481a1d4239a640"),
    "transformers.rs": (f"https://raw.githubusercontent.com/juspay/hyperswitch/{REV}/{TRANSFORMERS}",
                        "0dfc121c32bd3dc0cbd95430244e3096b14cf7e3a47908027ef2b676af8f798b"),
}
ADVICE = "paymentMethodType.card.networkResponse.additionalData.merchantAdviceCode"
OAS_DIGEST = "457af85ad2a4ef8d58332fd85453e41feeb4956f3b978d7f747a7aabb97c7450"
PATTERNS = {ADVICE: "[0-9]{2}", "responseStatus": "[A-Z]+", "transactionState": "[A-Z]+", "responseCode": "[A-Za-z_]{2,50}|[0-9]{2}"}


def source_files(directory):
    contents = {}
    for name, (url, digest) in FILES.items():
        if directory is None:
            with urlopen(url, timeout=30) as response:
                data = response.read()
        else:
            data = (directory / name).read_bytes()
        if digest and hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Source digest changed for {name}")
        contents[name] = data.decode()
    return contents


def cite(url, token):
    return {"url": url, "checkedAt": "2026-12-03", "quote": token}


def enum_evidence(files):
    spec = json.loads(files["openapi.json"])
    post = spec["paths"]["/payments"]["post"]
    schemas = spec["components"]["schemas"]
    ok = post["responses"]["200"]["content"]["application/json"]
    if (spec["info"]["version"] != "2.23.0" or post["operationId"] != "V2PaymentPost"
            or ok["schema"]["$ref"] != "#/components/schemas/paymentResponse"):
        raise ValueError("Unexpected payment operation or response schema")
    payment = schemas["paymentResponse"]
    if (payment["properties"]["responseCode"]["$ref"] != "#/components/schemas/responseCode"
            or "responseCode" not in payment["required"]):
        raise ValueError("Missing responseCode on the payment response")
    code_schema = schemas["responseCode"]
    if (code_schema["type"] != "string" or "enum" in code_schema
            or (code_schema["minLength"], code_schema["maxLength"]) != (2, 50)):
        raise ValueError("Unexpected responseCode string constraints")
    read = [spec["info"]["version"], post["operationId"], ok["schema"],
            *(schemas[name] for name in ("paymentResponse", "responseCode", "responseStatus", "transactionState"))]
    if hashlib.sha256(json.dumps(read, sort_keys=True, separators=(",", ":")).encode()).hexdigest() != OAS_DIGEST:
        raise ValueError("The payment operation or a schema it returns changed. Review it before updating OAS_DIGEST.")
    evidence = {}
    for field in ("responseStatus", "transactionState"):
        ref = payment["properties"][field]["$ref"]
        if (field not in payment["required"] or ref != "#/components/schemas/" + field
                or schemas[field]["type"] != "string"):
            raise ValueError(f"Unexpected paymentResponse binding for {field}")
        for code in schemas[field]["enum"]:
            evidence[field, code] = [cite(OAS + ref, code)]

    # The independent payment decoder treats response_status as a string. Its state type is an enum.
    decoder = files["transformers.rs"]
    model = decoder.split("pub struct JpmorganPaymentsResponse {", 1)[1].split("}", 1)[0]
    bindings = ("transaction_state: JpmorganTransactionState,", "response_status: String,", "response_code: String,")
    if not all(binding in model for binding in bindings):
        raise ValueError("Unexpected payment decoder")
    state = decoder.split("pub enum JpmorganTransactionState {", 1)[1].split("}", 1)[0]
    for (field, code), citations in evidence.items():
        if field == "transactionState":
            variant = code.title()
            if variant + "," not in state:
                raise ValueError(f"Missing decoder state {variant}")
            citations.append(cite(DECODER + "#L291-L307", variant))
        else:
            citations.append(cite(DECODER + "#L303-L309", "response_status"))
    # This POST /payments example captured less than the customer requested.
    partial = files["authorize-and-capture.md"].split("## Partial authorization support\n", 1)[1].split("\n## ", 1)[0]
    request, response = (json.loads(block) for block in re.findall(r"```json\n(.*?)\n```", partial, re.S))
    if (response["responseStatus"] != "SUCCESS" or response["transactionState"] != "CLOSED"
            or response["responseCode"] != "PARTIAL_APPROVAL" or response["partialAuthorization"] is not True
            or not 0 < response["amount"] < request["amount"]
            or response["amount"] != response["paymentRequest"]["captures"][0]["amount"]):
        raise ValueError("Unexpected partial authorization example")
    evidence["responseStatus", "SUCCESS"].append(cite(PARTIAL, "PARTIAL_APPROVAL"))
    evidence["transactionState", "CLOSED"].append(cite(PARTIAL, "partialAuthorization"))
    evidence["responseStatus", "SUCCESS"].append(cite(CODES, "CUSTOMER_PENDING"))
    evidence["responseStatus", "DENIED"].append(cite(CODES, "DENIED"))
    schema = payment
    for part in ADVICE.split("."):
        schema = schema["properties"][part]
        if "$ref" in schema:
            schema = schemas[schema["$ref"].split("/")[-1]]
    if schema["type"] != "string":
        raise ValueError("Unexpected merchant advice wire type")
    url = OAS + "#/components/schemas/additionalData/properties/merchantAdviceCode"
    for code, passage in {
        "03": "Do not try again. Obtain another type of payment from the consumer.",
        "21": "Do not try again. Issuer has blocked recurring payment transaction.",
    }.items():
        quote = f"`{code}` | {passage}"
        if quote not in schema["description"]:
            raise ValueError(f"Review merchant advice {code}")
        evidence[ADVICE, code] = [{"url": url, "checkedAt": "2026-12-05", "quote": quote}]
    return evidence


def markdown_table(document, caption):
    _, table = document.split("**" + caption + "**", 1)
    lines = table.strip().split("\n\n", 1)[0].splitlines()
    return [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines]


def decline_evidence(files):
    header, _, *cases = markdown_table(files["testing.md"], "Payments and refunds response codes — Australia")
    if header[:4] != ["Amount", "Resource", "responseStatus", "responseCode"]:
        raise ValueError("Unexpected Australian test matrix")
    header, _, *codes = markdown_table(files["error-codes.md"], "HTTP 200 status codes")
    if header != ["HTTP Status", "responseStatus", "responseCode", "responseMessage"]:
        raise ValueError("Unexpected Online Payments response table")
    denied = {code for http, status, code, _ in codes if (http, status) == ("200", "DENIED")}
    if not any(row[:3] == ["200", "PENDING", "PERFORM_AUTHENTICATION"] for row in codes):
        raise ValueError("Review the documented 3-D Secure responseStatus discrepancy")
    evidence = {}
    for amount, resources, status, code, _, _ in cases:
        if "/payments" in resources.split() and status == "DENIED" and ("responseCode", code) not in evidence:
            citations = [cite(OAS + "#/components/schemas/paymentResponse", "responseCode"),
                         cite(TESTING, code), cite(TESTING, amount)]
            if code in denied:
                citations.append(cite(CODES, code))
            evidence["responseCode", code] = citations
    return evidence


def build(directory=None):
    files = source_files(directory)
    evidence = {**enum_evidence(files), **decline_evidence(files)}
    entries = []
    with (ROOT / "scripts/jpmorgan.tsv").open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source, delimiter="\t"):
            key = (row["field"], row["code"])
            if key not in evidence:
                raise ValueError(f"Unsupported or duplicate assignment {key}")
            entries.append({**SCOPE, **row, "audience": "merchant", "cardStatus": "unknown",
                            "rules": [], "sources": evidence.pop(key)})
    if evidence:
        raise ValueError(f"Missing assignments {sorted(evidence)}")
    fields = {field: sum(row["field"] == field for row in entries) for field in PATTERNS}
    return {"processors": [{**SCOPE, "fields": fields, "codePatterns": PATTERNS}], "entries": entries}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Directory containing the hash-checked source files")
    parser.add_argument("--check", action="store_true", help="Compare against the bundled profile")
    args = parser.parse_args()
    try:
        result = build(args.upstream)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text())
            for key, expected in result.items():
                actual = [row for row in catalog_collection(catalog, key) if all(row[k] == v for k, v in SCOPE.items())]
                if actual != expected:
                    raise ValueError(f"Bundled {key} differ from the reviewed profile")
            print(f"Verified {len(result['entries'])} J.P. Morgan Online Payments v2 assignments.")
        else:
            print(json.dumps(result, indent=2, ensure_ascii=False))
    except (OSError, ValueError, KeyError, IndexError) as error:
        parser.exit(1, f"J.P. Morgan build failed: {error}\n")
