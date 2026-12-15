"""Rebuild the Adyen Checkout v72 payments profile from the provider's reviewed sources."""
import argparse
from catalog_format import catalog_collection
from citation_excerpts import with_excerpts
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen

from upstream_audit import fetch_spec

ROOT = Path(__file__).resolve().parents[1]
NS = {"processor": "adyen", "api": "checkout-v72-payments"}
REPO = "Adyen/adyen-openapi"
REV = "7280e1fdc07c5a2464fe0b268f893df8afaa410c"
SPEC = "CheckoutService-v72.json"
SPEC_PATH = f"json/{SPEC}"
BLOB = f"https://github.com/{REPO}/blob/{REV}/{SPEC_PATH}"
SPEC_SHA = "0f08c64bf3f30e47bc017d21a944ec478efc4f4c8641bc8be3f70faf631310d6"
RESPONSES = {"/payments": "PaymentResponse", "/payments/details": "PaymentDetailsResponse"}
REFUSALS = "https://docs.adyen.com/development-resources/refusal-reasons"
REFUSALS_SHA = "b8e2a2b63325d5cc1ed3ea931e59f6185abe308777b17c6b697be3eb8ebd0bc0"
PATTERNS = {"resultCode": "[A-Za-z]+", "refusalReasonCode": "[0-9]{1,2}"}


def read_source(directory, name, url):
    if directory:
        return (directory / name).read_bytes()
    request = Request(url, headers={"User-Agent": "Decline catalog source verifier (+https://github.com/pwngh/decline)"})
    with urlopen(request, timeout=25) as source:
        return source.read()


def cite(url, quote):
    return {"url": url, "quote": quote, "checkedAt": "2026-12-03"}


def refusal_codes(directory):
    markdown = read_source(directory, "refusals.md", REFUSALS + ".md").decode()
    section = markdown.split("## Refusal responses", 1)[1].split("\n## ", 1)[0]
    rows = [line.strip() for line in section.splitlines() if re.match(r"^\|\s*\d+\s*\|", line)]
    reviewed = " ".join(section.split())
    if hashlib.sha256(reviewed.encode()).hexdigest() != REFUSALS_SHA:
        raise ValueError("Adyen's refusal table changed. Review the assignments and explanations.")
    return [row.split("|")[1].strip() for row in rows]


def read_spec(directory=None, revision=REV):
    raw = (directory / SPEC).read_bytes() if directory else fetch_spec(REPO, revision, SPEC_PATH)
    if revision == REV and hashlib.sha256(raw).hexdigest() != SPEC_SHA:
        raise ValueError("Adyen v72 specification digest changed")
    return raw


def payment_response(spec, path, name):
    route = spec["paths"][path]
    post = route["post"]
    responses = post["responses"]
    response = responses["200"]
    schema = response["content"]["application/json"]["schema"]
    if ("$ref" in route or "$ref" in post or "$ref" in response
            or any(key.startswith("2") and key != "200" for key in responses)
            or schema != {"$ref": f"#/components/schemas/{name}"}):
        raise ValueError(f"Unexpected successful response binding for POST {path}")
    return spec["components"]["schemas"][name]


def assignments(directory):
    raw = read_spec(directory)
    spec = json.loads(raw)
    schemas = spec["components"]["schemas"]
    primary = schemas["PaymentResponse"]["properties"]
    if spec["info"]["version"] != "72":
        raise ValueError("Unexpected Checkout API version")
    for path, name in RESPONSES.items():
        props = payment_response(spec, path, name)["properties"]
        if (props["resultCode"]["enum"] != primary["resultCode"]["enum"]
                or props["refusalReasonCode"]["type"] != "string"):
            raise ValueError(f"Unexpected successful response fields for {path}")
    lines = raw.decode().splitlines()
    start = lines.index('      "PaymentResponse" : {')
    status = lines.index('          "resultCode" : {', start)
    enum_line = next(i for i in range(status + 1, len(lines)) if '"enum" :' in lines[i])
    codes = primary["resultCode"]["enum"]
    if len(codes) != 14 or any(json.dumps(code) not in lines[enum_line] for code in codes):
        raise ValueError("Unexpected resultCode declaration")
    evidence = {("resultCode", code): [cite(f"{BLOB}#L{enum_line + 1}", code)] for code in codes}
    field_line = lines.index('          "refusalReasonCode" : {', start) + 1
    field = cite(f"{BLOB}#L{field_line}", "refusalReasonCode")
    for code in refusal_codes(directory):
        evidence["refusalReasonCode", code] = [cite(REFUSALS + "/#refusal-responses", code), field]
    return evidence


def build(directory):
    evidence = assignments(directory)
    entries = []
    with (ROOT / "scripts/adyen.tsv").open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source, delimiter="\t"):
            key = row["field"], row["code"]
            if key not in evidence:
                raise ValueError(f"Duplicate or unsupported Adyen assignment {key}")
            entries.append({**NS, **row, "rules": [], "sources": evidence.pop(key)})
    if evidence:
        raise ValueError(f"Missing Adyen explanations for {list(evidence)}")
    counts = {field: sum(row["field"] == field for row in entries) for field in PATTERNS}
    return {"processors": [{**NS, "fields": counts, "codePatterns": PATTERNS}], "entries": with_excerpts(entries)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Read the reviewed source files from this directory")
    parser.add_argument("--check", action="store_true", help="Compare the generated profile with the catalog")
    args = parser.parse_args()
    group = build(args.upstream)
    if not args.check:
        print(json.dumps(group, indent=2, ensure_ascii=False))
        return
    catalog = json.loads((ROOT / "data/catalog.json").read_text())
    for section in group:
        actual = [row for row in catalog_collection(catalog, section) if all(row[k] == v for k, v in NS.items())]
        if actual != group[section]:
            sys.exit(f"Adyen {section} differ from the reviewed source inventory")
    print(f"Verified {len(group['entries'])} Adyen Checkout v72 assignments.")


if __name__ == "__main__":
    main()
