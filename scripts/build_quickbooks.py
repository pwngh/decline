"""Reproduce the reviewed QuickBooks Payments v4 general error-object codes."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.parse import quote
from urllib.request import Request, urlopen
from xml.etree import ElementTree as XML

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {"processor": "quickbooks", "api": "payments-v4"}
FIELD = "errors[].code"
PATTERN = "PMT-[0-9]{4,5}"
DOCS = "https://static.developer.intuit.com/output_html/qbpayments/docs/"
ERRORS = DOCS + "develop/troubleshooting/error-codes.html"
REV = "a0214be588f12b03ca2cf5b6cf989730f5baa227"
PATH = "lib/active_merchant/billing/gateways/quickbooks.rb"
ADAPTER = f"https://github.com/activemerchant/active_merchant/blob/{REV}/{PATH}"
SOURCES = {
    "errors.html": (ERRORS, "79c3fbba1d9a435411992edcd16b8277dcf5863f6348db112838380bb3cd9567"),
    "quickbooks.rb": (f"https://raw.githubusercontent.com/activemerchant/active_merchant/{REV}/{PATH}",
                      "815451b27336bedb7e75d1c2f3cc4e31bcbcd3af476b1b8898e33707c3025cab"),
}


def read_source(name, directory):
    url, digest = SOURCES[name]
    if directory:
        raw = (directory / name).read_bytes()
    else:
        with urlopen(Request(url, headers={"User-Agent": "Decline catalog source verification"}), timeout=30) as response:
            raw = response.read()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"The reviewed source changed: {name}")
    return raw.decode("utf-8")


def cite(url, token):
    return {"url": url, "checkedAt": "2026-12-03", "quote": token}


def evidence(directory):
    doc = XML.fromstring("<root>" + read_source("errors.html", directory) + "</root>")
    tables = {tuple(h.text for h in t.findall("./thead/tr/th")): t for t in doc.iter("table")}
    types = {r[0].text for r in tables["Error type", "Range", "Description"].findall("./tbody/tr")}
    records = {}
    for row in tables["Error code", "Description"].findall("./tbody/tr"):
        label = row[0].text
        match = re.fullmatch(r"(PMT-[0-9]{4,5}) \(([a-z_]+)\)", label)
        if not match or match[1] in records or match[2] not in types or not "".join(row[1].itertext()).strip():
            raise ValueError(f"Unexpected Intuit code row: {label}")
        code, kind = match.groups()
        records[code] = (kind, [cite(ERRORS + "#error-codes:~:text=" + quote(label, safe=""), code),
                                cite(ERRORS + "#error-types:~:text=" + kind, kind)])
    sample = json.loads("".join(doc.find(".//td[@class='code']//pre").itertext()))["errors"][0]
    if sample["code"] in records or sample["type"] != "SERVER" or sample["code"] != "PMT-10305":
        raise ValueError("The documented errors[].code example changed")
    records[sample["code"]] = (sample["type"], [cite(ERRORS + "#fault-and-error-elements", sample["code"])])

    adapter = read_source("quickbooks.rb", directory).splitlines()
    if ("version 'v4'" not in adapter[3] or '"/quickbooks/#{fetch_version}/payments"' not in adapter[14]
            or "STANDARD_ERROR_CODE_MAPPING[response['errors'].first['code']]" not in adapter[346]):
        raise ValueError("Unexpected Active Merchant v4 field binding")
    mapped = {}
    for line, text in enumerate(adapter, 1):
        match = re.match(r"\s*'(PMT-[0-9]+)' => STANDARD_ERROR_CODE\[", text)
        if match:
            mapped[match[1]] = line
    if len(mapped) != 15 or not mapped.keys() <= records.keys():
        raise ValueError("Intuit and the pinned adapter disagree on a mapped error code")
    for code, line in mapped.items():
        records[code][1].append(cite(f"{ADAPTER}#L{line}", code))
    return {code: record for code, record in records.items() if record[0] in {"fraud_warning", "fraud_error"}}


def generate(directory):
    records = evidence(directory)
    with (ROOT / "scripts/quickbooks.tsv").open(encoding="utf-8", newline="") as source:
        reviews = list(csv.DictReader(source, delimiter="\t"))
    if sorted(row["code"] for row in reviews) != sorted(records):
        raise ValueError("The editorial rows differ from Intuit's enumerated codes")
    entries = []
    for row in reviews:
        kind, refs = records[row["code"]]
        if kind != row.pop("type"):
            raise ValueError(f"Unexpected error type for {row['code']}")
        meaning = row.pop("meaning")
        if kind == "fraud_warning":
            meaning = ("QuickBooks processed the charge. " + meaning + " The automatic refund failed. Check the charge "
                       "and refund records. If the captured charge still needs a refund, issue it manually. "
                       "An authorization-only charge cannot be refunded.")
        elif kind == "fraud_error":
            meaning = ("QuickBooks canceled the transaction under the merchant’s fraud settings. " + meaning +
                       " Review the detail field for the failed check.")
        entries.append({**SCOPE, "field": FIELD, **row, "processorText": meaning, "cardStatus": "unknown",
                        "rules": [], "sources": refs})
    profile = {**SCOPE, "fields": {FIELD: len(entries)}, "codePatterns": {FIELD: PATTERN}}
    return {"processors": [profile], "entries": entries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream-dir", type=Path, help="Directory containing errors.html and quickbooks.rb")
    parser.add_argument("--check", action="store_true", help="Compare with the bundled profile")
    args = parser.parse_args()
    try:
        result = generate(args.upstream_dir)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
            actual = {key: [row for row in catalog[key] if all(row[k] == v for k, v in SCOPE.items())] for key in result}
            if actual != result:
                raise ValueError("The published QuickBooks profile differs from the reviewed build")
            print(f"Verified {len(result['entries'])} QuickBooks Payments v4 error codes.")
        else:
            json.dump(result, sys.stdout, indent=2, ensure_ascii=False)
            print()
    except (KeyError, OSError, ValueError, XML.ParseError) as error:
        parser.exit(1, f"Cannot rebuild QuickBooks Payments v4: {error}\n")


if __name__ == "__main__":
    main()
