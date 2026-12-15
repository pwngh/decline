"""Rebuild PayPal Orders v2 assignments from the reviewed REST OpenAPI specification."""
import argparse
from catalog_format import catalog_entries
from citation_excerpts import with_excerpts
import csv
import hashlib
import json
from pathlib import Path
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
REPO = "paypal/paypal-rest-api-specifications"
REV = "90e8041ffe02d80c452d2b476bedd59a8d219bdc"
FILE = "openapi/checkout_orders_v2.json"
SHA256 = "14db0b9e0d7440e38595b823724599edc7ab8b7a2b41ac442463e81b7d477fd6"
BLOB = f"https://github.com/{REPO}/blob/{REV}/{FILE}"
PURCHASE_UNIT = "https://developer.paypal.com/api/orders/v2/definitions/purchase_unit"
ORDER = "https://developer.paypal.com/api/orders/v2/definitions/order"
CHECKS = "https://developer.paypal.com/platforms/checkout/advanced/customize/card-decline-errors/"
NS = {"processor": "paypal", "api": "orders-v2"}
PREFIX = "processor_response."
PATTERNS = {
    PREFIX + "response_code": "[A-Z0-9]{4}",
    PREFIX + "avs_code": "[A-Z0-9]|Null",
    PREFIX + "cvv_code": "[A-Z0-9]",
    PREFIX + "payment_advice_code": "[0-9]{2}",
    "status": "[A-Z]+(?:_[A-Z]+)*",
}


def read_source(path):
    if path:
        content = path.read_bytes()
    else:
        with urlopen(f"https://raw.githubusercontent.com/{REPO}/{REV}/{FILE}", timeout=30) as source:
            content = source.read()
    if hashlib.sha256(content).hexdigest() != SHA256:
        raise ValueError("PayPal Orders OpenAPI SHA-256 differs from the reviewed version")
    return content.decode("utf-8")


def field_schema(schemas, field):
    if field == "status":
        return schemas["order_status"]
    return schemas["processor_response"]["properties"][field.removeprefix(PREFIX)]


def binding(schemas, name, field, target):
    schema = schemas[name]
    for part in [schema, *schema.get("allOf", [])]:
        prop = part.get("properties", {}).get(field, {})
        item = prop.get("items", prop)
        if any(piece.get("$ref") == f"#/components/schemas/{target}" for piece in item.get("allOf", [item])):
            return
    raise ValueError(f"Orders {name}.{field} no longer refers to {target}")


def assignments(lines, schemas, field):
    name = "order_status" if field == "status" else "processor_response"
    start = lines.index(f'            "{name}": {{')
    if field != "status":
        prop = field.removeprefix(PREFIX)
        start = lines.index(f'                    "{prop}": {{', start)
    enum_line = next(i for i in range(start + 1, len(lines)) if lines[i].strip() == '"enum": [')
    schema = field_schema(schemas, field)
    if schema["type"] != "string" or (field != "status" and not schema.get("readOnly")):
        raise ValueError(f"Unexpected schema for {field}")
    found = {}
    for i, code in enumerate(schema["enum"], start=enum_line + 1):
        if json.loads(lines[i].strip().rstrip(",")) != code or code in found:
            raise ValueError(f"Unexpected source assignment for {field}")
        # The card decline guide uses this as the heading for unlisted values.
        if field == PREFIX + "cvv_code" and code == "All others":
            continue
        found[code] = i + 1
    return found


def cite(url, quote):
    return {"url": url, "quote": quote, "checkedAt": "2026-12-03"}


def build(path):
    raw = read_source(path)
    spec = json.loads(raw)
    if "/v2/checkout/orders/{id}" not in spec["paths"]:
        raise ValueError("Expected the Orders v2 REST profile")
    schemas = spec["components"]["schemas"]
    for name, field, target in [
        ("order", "status", "order_status"), ("order", "purchase_units", "purchase_unit"),
        ("purchase_unit", "payments", "payment_collection"),
        ("payment_collection", "authorizations", "authorization_with_additional_data"),
        ("payment_collection", "captures", "capture"),
        ("authorization_with_additional_data", "processor_response", "processor_response"),
        ("capture", "processor_response", "processor_response"),
    ]:
        binding(schemas, name, field, target)
    lines = raw.splitlines()
    source_lines = {field: assignments(lines, schemas, field) for field in PATTERNS}
    with (ROOT / "scripts/paypal_orders.tsv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    keys = {(field, code) for field, codes in source_lines.items() for code in codes}
    if len(keys) != len(rows) or keys != {(r["field"], r["code"]) for r in rows}:
        raise ValueError("PayPal editorial rows differ from the reviewed assignments")
    entries = []
    for row in rows:
        field, code = row["field"], row["code"]
        sources = [cite(f"{BLOB}#L{source_lines[field][code]}", code),
                   cite(ORDER if field == "status" else PURCHASE_UNIT, code)]
        if field in (PREFIX + "avs_code", PREFIX + "cvv_code"):
            sources.append(cite(CHECKS, code))
        entries.append({**NS, **row, "rules": [], "sources": sources})
    counts = {field: len(codes) for field, codes in source_lines.items()}
    return {"processors": [{**NS, "fields": counts, "codePatterns": PATTERNS}], "entries": with_excerpts(entries)}


def identity(row):
    return row["field"], row["code"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Use a local copy of the pinned checkout_orders_v2.json")
    parser.add_argument("--check", action="store_true", help="Check the published fields in data/catalog.json")
    args = parser.parse_args()
    generated = build(args.upstream)
    if not args.check:
        print(json.dumps(generated, ensure_ascii=False, indent=2))
        return
    catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
    profile = [p for p in catalog["processors"] if all(p[k] == v for k, v in NS.items())]
    target = generated["processors"][0]
    if len(profile) != 1 or any(profile[0].get(k, {}).get(field) != target[k][field]
                                for k in ("fields", "codePatterns") for field in PATTERNS):
        sys.exit("PayPal Orders v2 coverage differs from the reviewed fields")
    published = [r for r in catalog_entries(catalog) if all(r[k] == v for k, v in NS.items()) and r["field"] in PATTERNS]
    if sorted(published, key=identity) != sorted(generated["entries"], key=identity):
        sys.exit("PayPal Orders v2 entries differ from the reviewed build")
    print(f"Verified {len(published)} PayPal Orders v2 assignments.")


if __name__ == "__main__":
    main()
