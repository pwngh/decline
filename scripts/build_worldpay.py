"""Reproduce the Worldpay Access Card Payments v7 authorization profile."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
NS = {"processor": "worldpay", "api": "access-card-payments-v7"}
DOCS = "https://docs.worldpay.com/access/"
SPEC_URL = DOCS + "_bundle/products/card-payments/@v7/openapi.json?download="
SPEC_SHA = "7b7d5fb4060f4b33e349f4a761cc701d0e07c3f804521f9a5cfdc6ae3295d563"
MEDIA = "application/vnd.worldpay.payments-v7+json"
REF = "#/components/schemas/"
PATTERNS = {"outcome": "[A-Za-z]+(?: [A-Za-z]+)*"}
OPERATIONS = (
    ("customerInitiatedTransactions", "authorize", "", "authorize-a-payment"),
    ("merchantInitiatedTransactions", "recurring", "_mit", "repeat-payments"),
)
OUTCOMES = {
    "authorized": "payments_authorize_201_response",
    "Sent for Settlement": "payments_sentForSettlement_201_response",
    "refused": "payments_authorize_201_refusal",
}


def read_source(cache, filename, url):
    if cache:
        return (cache / filename).read_bytes()
    with urlopen(url, timeout=25) as response:
        return response.read()


def cite(url, quote):
    return {"url": url, "quote": quote, "checkedAt": "2026-12-03"}


def authorization_responses(cache):
    raw = read_source(cache, "card-payments-v7.json", SPEC_URL)
    if hashlib.sha256(raw).hexdigest() != SPEC_SHA:
        raise ValueError("The reviewed Worldpay v7 OpenAPI description changed")
    spec = json.loads(raw)
    if (spec["openapi"], spec["info"]["title"], spec["info"]["version"]) != ("3.0.1", "Card Payments", "7"):
        raise ValueError("Unexpected Worldpay API version")
    schemas = spec["components"]["schemas"]
    responses = {}
    for endpoint, operation_id, suffix, guide in OPERATIONS:
        operation = spec["paths"]["/cardPayments/" + endpoint]["post"]
        media = operation["responses"]["201"]["content"][MEDIA]
        result = media["schema"]
        mapping = {code: REF + name + suffix for code, name in OUTCOMES.items()}
        if (operation["operationId"] != operation_id
                or result["discriminator"] != {"propertyName": "outcome", "mapping": mapping}
                or {item["$ref"] for item in result["oneOf"]} != set(mapping.values())):
            raise ValueError(f"Unexpected Worldpay authorization outcomes for {endpoint}")
        for name in OUTCOMES.values():
            branch = schemas[name + suffix]
            if "outcome" not in branch["required"] or branch["properties"]["outcome"]["type"] != "string":
                raise ValueError(f"Unexpected outcome field for {name + suffix}")
        examples = media["examples"]
        for label, expected in (("Successful payment authorization", "authorized"),
                                ("Refused payment authorization", "refused")):
            if examples[label]["value"]["outcome"] != expected:
                raise ValueError(f"Unexpected Worldpay response example for {endpoint}: {label}")
        responses[guide] = examples
    cit = responses["authorize-a-payment"]
    auto = cit["Successful payment authorization (requestAutoSettlement enabled)"]["value"]
    partial = cit["Successful payment authorization for a partial amount"]["value"]
    if (auto["outcome"] != "Sent for Settlement" or partial["outcome"] != "authorized"
            or partial["amounts"]["partialAuthorization"] is not True
            or partial["amounts"]["totalAuthorized"] >= partial["amounts"]["requested"]):
        raise ValueError("Unexpected Worldpay auto-settlement or partial authorization example")
    return schemas, responses


def source_rows(cache):
    _, responses = authorization_responses(cache)
    return {
        ("outcome", code): [cite(f"{DOCS}products/card-payments/{guide}#response", code) for guide in responses]
        for code in OUTCOMES
    }


def build(cache):
    evidence = source_rows(cache)
    counts = dict.fromkeys(PATTERNS, 0)
    entries = []
    with (ROOT / "scripts/worldpay.tsv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            field, code = row["field"], row["code"]
            if (field, code) not in evidence:
                raise ValueError(f"Duplicate or unsupported Worldpay assignment: {field} {code}")
            entries.append({**NS, **row, "rules": [], "sources": evidence.pop((field, code))})
            counts[field] += 1
    if evidence:
        raise ValueError(f"Missing Worldpay explanations for {list(evidence)}")
    return {"processors": [{**NS, "fields": counts, "codePatterns": PATTERNS}], "entries": entries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Read the reviewed card-payments-v7.json from this directory")
    parser.add_argument("--check", action="store_true", help="Compare the generated profile with the catalog")
    args = parser.parse_args()
    expected = build(args.upstream)
    if not args.check:
        print(json.dumps(expected, ensure_ascii=False, indent=2))
        return
    catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
    for key, rows in expected.items():
        actual = [row for row in catalog[key] if all(row[field] == value for field, value in NS.items())]
        if actual != rows:
            sys.exit(f"Worldpay {key} differ from the reviewed build")
    print(f"Verified {len(expected['entries'])} Worldpay v7 assignments.")


if __name__ == "__main__":
    main()
