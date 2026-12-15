"""Generate the US ACH return-code inventory as reviewed on 2026-12-03."""
import argparse
from catalog_format import build_catalog, catalog_entries
from citation_excerpts import with_excerpts
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
from tempfile import NamedTemporaryFile
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
REVIEW = "2026-12-03"
REV = "b35eac073a8e16283bb4448372108d895215b8be"
DIGEST = "56f610dc03cb429b48265424ebfc8008b4b48e839b24c32a9cddec362ff01b56"
RAW = f"https://raw.githubusercontent.com/moov-io/ach/{REV}/addenda99.go"
BLOB = f"https://github.com/moov-io/ach/blob/{REV}/addenda99.go"
BULLETIN = ("https://www.nacha.org/system/files/2023-03/"
            "ACH-Operations-Bulletin-%231-2014%20Questionable%20ACH%20Debit%20Origination_0.pdf")
ISO_CROSSWALK = ("https://www.nacha.org/system/files/2023-08/"
                 "NACHA_ISO20022_Guide_pain.002_reject%2008-09-23.pdf")
UNAUTHORIZED = "https://www.nacha.org/rules/differentiating-unauthorized-return-reasons"
RISK = "https://www.nacha.org/rules/risk-management-topics-october-1-2024"
IRS = "https://www.irs.gov/irm/part3/irm_03-017-277"
DWOLLA = "https://www.dwolla.com/resources/ach-return-codes"
SANCTIONS = "https://www.nacha.org/rules/new-return-reason-code-sanctions-compliance-obligations"
# R90 was added to the library before the network's 2028-03-17 effective date.
FUTURE = {"R90": "2028-03-17"}
# The current meaning is verified in the named source where it supersedes the code library.
EVIDENCE = {
    "R01": [BULLETIN + "#page=6"],
    "R06": [RISK],
    "R08": [BULLETIN + "#page=7", BULLETIN + "#page=6"],
    "R09": [ISO_CROSSWALK + "#page=84", BULLETIN + "#page=6"],
    "R10": [UNAUTHORIZED],
    "R11": [UNAUTHORIZED],
    "R12": [IRS, DWOLLA],
    "R13": [IRS],
    "R15": [IRS],
    "R16": [SANCTIONS],
    "R17": [RISK, "https://www.nacha.org/rules/minor-topics-rule-changes"],
    "R35": [DWOLLA],
    "R39": [ISO_CROSSWALK + "#page=88", UNAUTHORIZED],
}
# Include an effective date only for a specific publicly dated change to the interpretation shown.
EFFECTIVE = {"R06": "2024-10-01", "R10": "2020-04-01", "R11": "2020-04-01", "R17": "2026-01-01"}


def generate(upstream):
    if hashlib.sha256(upstream).hexdigest() != DIGEST:
        raise ValueError("The source differs from the reviewed Moov revision.")
    lines = upstream.decode("utf-8").splitlines()
    numbered = {}
    for number, line in enumerate(lines, 1):
        match = re.match(r'\s*\{"(R[0-9]{2})", "', line)
        if match:
            code = match[1]
            if code in numbered:
                raise ValueError(f"Duplicate upstream row: {code}")
            numbered[code] = number
    if not set(FUTURE) <= numbered.keys():
        raise ValueError("The source and reviewed exclusions differ.")
    current = numbered.keys() - FUTURE.keys()
    with (ROOT / "scripts/nacha_copy.tsv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    codes = [row["code"] for row in rows]
    if len(codes) != len(set(codes)) or set(codes) != current:
        raise ValueError("The authored rows and the reviewed in-force inventory differ.")
    entries = []
    for row in sorted(rows, key=lambda r: r["code"]):
        code = row["code"]
        # Use a line link for the code assignment. Current official evidence takes priority
        # for historical labels in the implementation (e.g. R13 and R16).
        citations = [*EVIDENCE.get(code, []), f"{BLOB}#L{numbered[code]}"]
        entry = {
            "processor": "nacha", "api": "ach", "field": "returnCode", "code": code,
            "processorText": row["meaning"], "reason": row["reason"], "errorKind": "ach_return",
            "audience": "merchant", "cardStatus": "unknown", "baseAction": row["action"],
            "rules": [], "sources": [
                {"url": url, "checkedAt": REVIEW, "quote": code} for url in citations
            ],
        }
        if code in EFFECTIVE:
            entry["effectiveFrom"] = EFFECTIVE[code]
        entries.append(entry)
    return with_excerpts(entries)


def is_ach(row):
    return row["processor"] == "nacha" and row["api"] == "ach"


def is_return(row):
    return is_ach(row) and row["field"] == "returnCode"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Use a cached copy of the pinned addenda99.go")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true", help="Verify the Nacha group in the combined catalog (default)")
    mode.add_argument("--write", action="store_true", help="Replace the Nacha group in the combined catalog")
    args = parser.parse_args()
    if args.upstream:
        upstream = args.upstream.read_bytes()
    else:
        with urlopen(RAW, timeout=20) as source:
            upstream = source.read()
    entries = generate(upstream)
    path = ROOT / "data/catalog.json"
    catalog = json.loads(path.read_text(encoding="utf-8"))
    declared = [row for row in catalog["processors"] if is_ach(row)]
    if len(declared) > 1:
        sys.exit("The ACH processor is declared more than once.")
    index = declared[0] if declared else None
    published = [row for row in catalog_entries(catalog) if is_return(row)]
    if not args.write:
        if (index is None or index["fields"].get("returnCode") != len(entries)
                or index.get("codePatterns", {}).get("returnCode") != "R[0-9]{2}"
                or published != entries):
            sys.exit("Published ACH entries or index differ from the reviewed build.")
        print(f"Verified {len(entries)} ACH returns against the pinned source.")
        return
    if index is None:
        index = {"processor": "nacha", "api": "ach", "fields": {}, "codePatterns": {}}
        catalog["processors"].append(index)
    index["fields"]["returnCode"] = len(entries)
    index.setdefault("codePatterns", {})["returnCode"] = "R[0-9]{2}"
    prior = list(catalog_entries(catalog))
    start = next((i for i, row in enumerate(prior) if is_return(row)), len(prior))
    rows = prior[:start] + entries + [row for row in prior[start:] if not is_return(row)]
    catalog = build_catalog(catalog["dataVersion"], catalog["processors"], rows)
    with NamedTemporaryFile("w", encoding="utf-8", dir=path.parent, delete=False) as temp:
        json.dump(catalog, temp, ensure_ascii=False, indent=2)
        temp.write("\n")
    generated = Path(temp.name)
    generated.chmod(path.stat().st_mode & 0o777)
    generated.replace(path)


if __name__ == "__main__":
    main()
