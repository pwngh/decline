"""Rebuild PayPal Orders v2 Capture Order error detail codes."""
import argparse
from catalog_format import catalog_collection
import csv
import hashlib
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen
from xml.etree import ElementTree

from build_paypal import BLOB, ROOT, binding, cite, read_source

SCOPE = {"processor": "paypal", "api": "orders-v2-capture"}
FIELD = "details[].issue"
PATTERN = "[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)*"
REFERENCE = "https://developer.paypal.com/api/orders/v2/error-messages"
TABLE_DIGEST = "587f8027dc78fbbe05552306609b2757bdbbb494fa4bbc720180568254c92b0a"
ENDPOINT = "/v2/checkout/orders/{id}/capture"
SAMPLE_LINES = {"PAYER_ACTION_REQUIRED": "L2682-L2691", "ACTION_DOES_NOT_MATCH_INTENT": "L2710-L2718"}


def capture_table(html):
    # The issue column also contains nested lists of field locations.
    # Read only the direct issue items in the Capture order table.
    _, capture = re.split(r"<h2\b[^>]*>Capture order</h2>", html)
    section = re.split(r"<h2\b", capture, maxsplit=1)[0]
    markup, = re.findall(r"<table\b.*?</table>", section, re.S)
    table = ElementTree.fromstring(markup)
    if [th.text for th in table.findall("./thead/tr/th")] != ["Error", "Description", "Issue"]:
        raise ValueError("Capture order table headers changed")
    normalized = " ".join(" ".join(table.itertext()).split())
    if hashlib.sha256(normalized.encode("utf-8")).hexdigest() != TABLE_DIGEST:
        raise ValueError("Review the changed Capture order table before rebuilding")

    codes = {}
    for row in table.findall("./tbody/tr"):
        name, _, issues = row.findall("td")
        for item in issues.findall("./ul/li"):
            code = item.findtext("code", default="")
            if not re.fullmatch(PATTERN, code) or code in codes:
                raise ValueError(f"Invalid or repeated Capture order issue {code!r}")
            codes[code] = name.findtext("code")
    return codes


def capture_examples(spec):
    operation = spec["paths"][ENDPOINT]["post"]
    if operation["operationId"] != "orders.capture":
        raise ValueError("Expected the Capture Order operation")
    components = spec["components"]
    schemas = components["schemas"]
    binding(schemas, "error", "details", "error_details")
    detail = schemas["error_details"]
    if (schemas["error"]["properties"]["details"]["type"] != "array" or "details" in schemas["error"]["required"]
            or "issue" not in detail["required"] or detail["properties"]["issue"]["type"] != "string"):
        raise ValueError("Capture Order error field binding changed")

    examples = {}
    for status, response in operation["responses"].items():
        if not status.startswith(("4", "5")):
            continue
        # Generic response examples can describe other operations.
        inline = "$ref" not in response
        if not inline:
            response = components["responses"][response["$ref"].removeprefix("#/components/responses/")]
        body = response["content"]["application/json"]
        if body["schema"] != {"$ref": "#/components/schemas/error"}:
            raise ValueError(f"Capture Order HTTP {status} error schema changed")
        if not inline:
            continue
        for example in body.get("examples", {}).values():
            value = example["value"]
            for detail in value.get("details", []):
                examples[detail["issue"]] = value["name"]
    if set(examples) != SAMPLE_LINES.keys():
        raise ValueError("Capture Order OpenAPI examples differ from the reviewed citations")
    return examples


def build(directory):
    if directory:
        html = (directory / "orders-errors.html").read_text(encoding="utf-8")
    else:
        # PayPal's site refuses a request that names no client.
        request = Request(REFERENCE, headers={"User-Agent": "decline-catalog (+https://github.com/pwngh/decline)"})
        with urlopen(request, timeout=30) as response:
            html = response.read().decode("utf-8")
    table = capture_table(html)
    spec = json.loads(read_source(directory / "checkout_orders_v2.json" if directory else None))
    examples = capture_examples(spec)
    if any(table[code] != examples[code] for code in table.keys() & examples.keys()):
        raise ValueError("Error names differ between the capture table and operation examples")

    with (ROOT / "scripts/paypal_capture_issues.tsv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    codes = set(table) | set(examples)
    if len(rows) != len(codes) or {row["code"] for row in rows} != codes:
        raise ValueError("Editorial rows differ from the documented Capture Order issues")

    entries = []
    for row in rows:
        code = row["code"]
        sources = [cite(REFERENCE, code)] if code in table else []
        if code in examples:
            sources.append(cite(f"{BLOB}#{SAMPLE_LINES[code]}", code))
        else:
            sources.append(cite(f"{BLOB}#L2682-L2691", '"issue"'))
        if code == "CONSENT_NEEDED":
            sources.append(cite("https://developer.paypal.com/serversdk/php/api-endpoints/orders/errors", "Payee consent needed."))
        if code == "ORDER_ALREADY_CAPTURED":
            sources.append(cite("https://developer.paypal.com/api/orders/v2/definitions/order_status/",
                                "purchase_units[].payments.captures[].status"))
        entries.append({**SCOPE, "field": FIELD, **row, "cardStatus": "unknown", "rules": [], "sources": sources})
    return {"processors": [{**SCOPE, "fields": {FIELD: len(codes)}, "codePatterns": {FIELD: PATTERN}}],
            "entries": entries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Directory containing checkout_orders_v2.json and orders-errors.html")
    parser.add_argument("--check", action="store_true", help="Compare the generated profile with the published catalog")
    args = parser.parse_args()
    try:
        group = build(args.upstream)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
            for key, rows in group.items():
                published = [row for row in catalog_collection(catalog, key) if all(row[k] == v for k, v in SCOPE.items())]
                if rows != published:
                    raise ValueError(f"Published PayPal Capture Order {key} differ from the build")
            print(f"Verified {len(group['entries'])} PayPal Capture Order issues.")
        else:
            print(json.dumps(group, ensure_ascii=False, indent=2))
    except (OSError, KeyError, ValueError, ElementTree.ParseError) as error:
        parser.exit(1, f"Cannot rebuild PayPal Capture Order issues: {error}\n")


if __name__ == "__main__":
    main()
