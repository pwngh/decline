"""Rebuild Authorize.net PayPal Express Checkout AIM field 3 from the September 2017 guide."""
import argparse
from catalog_format import catalog_collection
import csv
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import sys

from pypdf import PdfReader

from build_authorizenet import ROOT, cite, read_input, read_source, ref, wire_index

GUIDE = "https://www.authorize.net/content/dam/anet-redesign/documents/PayPal_NVP_guide.pdf"
GUIDE_SHA256 = "4c7bba90174f280e214f219989df0be5d8228b0539aa049f07fc919382ae8808"
SCOPE = {"processor": "authorize.net", "api": "aim-paypal-express"}
FIELD = "responseReasonCode"


def guide_codes(directory):
    pdf = read_input("PayPal_NVP_guide.pdf", GUIDE, directory)
    if hashlib.sha256(pdf).hexdigest() != GUIDE_SHA256:
        raise ValueError("The published AIM PayPal guide differs from the reviewed edition.")
    pages = PdfReader(BytesIO(pdf)).pages
    if "3 Response Reason Code" not in pages[35].extract_text() or "5,1,2000," not in pages[36].extract_text():
        raise ValueError("The field order differs from the documented delimited response.")
    codes = {}
    for number in (40, 41):
        page = pages[number - 1].extract_text()
        if "Table 18 Response Reason Codes" not in page:
            raise ValueError(f"Missing reason-code table on page {number}")
        for code in re.findall(r"^[1-5] +([0-9]+) ", page, re.MULTILINE):
            if code in codes:
                raise ValueError(f"Duplicate reason in the guide: {code}")
            codes[code] = number
    return codes


def generate(directory):
    pages = guide_codes(directory)
    decoder = wire_index(read_source("badu-errors.go", directory))
    with (ROOT / "scripts/aim_paypal.tsv").open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source, delimiter="\t"))
    if sorted(r["code"] for r in rows) != sorted(pages) or not pages.keys() <= decoder.keys():
        raise ValueError("The editorial rows, AIM guide and independent decoder disagree.")
    entries = []
    for row in rows:
        code = row["code"]
        entries.append({
            **SCOPE, "field": FIELD, **row, "cardStatus": "unknown", "rules": [],
            "sources": [cite(f"{GUIDE}#page={pages[code]}", code), cite(f"{GUIDE}#page=36", "Response Reason Code"),
                        cite(ref("badu-errors.go", decoder[code]), f'"{code}"')],
        })
    profile = {**SCOPE, "fields": {FIELD: len(entries)}, "codePatterns": {FIELD: "[0-9]{1,4}"}}
    return {"processors": [profile], "entries": entries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream-dir", type=Path, help="Directory containing PayPal_NVP_guide.pdf and badu-errors.go")
    parser.add_argument("--check", action="store_true", help="Compare with the bundled historical profile")
    args = parser.parse_args()
    try:
        generated = generate(args.upstream_dir)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
            published = {key: [row for row in catalog_collection(catalog, key) if all(row[k] == v for k, v in SCOPE.items())]
                         for key in ("processors", "entries")}
            if published != generated:
                raise ValueError("The bundled AIM PayPal profile differs from the reviewed sources.")
            print(f"Verified {len(published['entries'])} AIM PayPal reasons in field 3.")
        else:
            json.dump(generated, sys.stdout, ensure_ascii=False, indent=2)
            print()
    except (OSError, ValueError) as error:
        parser.exit(1, f"Cannot generate the AIM PayPal profile: {error}\n")


if __name__ == "__main__":
    main()
