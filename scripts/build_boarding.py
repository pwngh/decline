"""Verify the Authorize.net Merchant Boarding XML response envelope from public sources."""
import argparse
from catalog_format import catalog_collection
import csv
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
from xml.etree import ElementTree

from pypdf import PdfReader

from build_authorizenet import REFERENCE, ROOT, cite, read_input, read_source, ref, wire_index

GUIDE = "https://www.authorize.net/content/dam/documents/en/mb-guide.pdf"
DIGEST = "c5717de9dea3157767833e0b2e8463e35216c77d8451388ae46ecff020f6b769"
SCOPE = {"processor": "authorize.net", "api": "merchant-boarding-xml"}
RESULT = "messages/resultCode"
MESSAGE = "messages/message/code"


def assignments(directory):
    raw = read_input("mb-guide.pdf", GUIDE, directory)
    if hashlib.sha256(raw).hexdigest() != DIGEST:
        raise ValueError("The Merchant Boarding guide has changed")
    pages = PdfReader(BytesIO(raw)).pages
    evidence = {}
    for number, root, status, code in [(48, "resellerCreateMerchantResponse", "Ok", "I00001"),
                                       (50, "ErrorResponse", "Error", "E00003")]:
        text = pages[number - 1].extract_text()
        match = re.search(rf"<{root}\b.*?</{root}>", text, re.DOTALL)
        if not match:
            raise ValueError(f"Missing boarding XML example on PDF page {number}")
        sample = ElementTree.fromstring(match[0])
        namespace = {"": sample.tag.split("}")[0].lstrip("{")}
        if sample.findtext(RESULT, namespaces=namespace) != status or sample.findtext(MESSAGE, namespaces=namespace) != code:
            raise ValueError(f"Unexpected boarding XML fields on PDF page {number}")
        evidence[RESULT, status] = number
        if status == "Ok":
            evidence[MESSAGE, code] = number
    for number in (50, 51):
        text = pages[number - 1].extract_text()
        if "Table 14 Error Codes" not in text:
            raise ValueError(f"Missing boarding error table on PDF page {number}")
        for code in re.findall(r"^(E[0-9]{5}) ", text, re.MULTILINE):
            if (MESSAGE, code) in evidence:
                raise ValueError(f"Duplicate boarding error {code}")
            evidence[MESSAGE, code] = number
    return evidence


def generate(directory):
    evidence = assignments(directory)
    feed = json.loads(read_input("responseCodes.json", REFERENCE + "dist/json/responseCodes.json", directory))
    codes = {value for field, value in evidence if field == MESSAGE}
    facts = sorted((r["code"], r["text"], r["description"]) for r in feed if r["code"] in codes)
    digest = hashlib.sha256(json.dumps(facts, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    if len(facts) != len(codes) or digest != "b9671d6aebd873c8d97e77442b9639ab6d64ef2123dc0dbae0cfda75f352263c":
        raise ValueError("The published boarding message identifiers or descriptions changed")
    wire = wire_index(read_source("badu-errors.go", directory))
    entries = []
    with (ROOT / "scripts/boarding_messages.tsv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            field, code = row["field"], row["code"]
            page = evidence.pop((field, code))
            sources = [cite(f"{GUIDE}#page={page}", code)]
            if field == MESSAGE:
                sources.append(cite(REFERENCE + "responseCodes.html?code=" + code, code))
                sources.append(cite(ref("badu-errors.go", wire[code]), f'"{code}"'))
            meaning = row.pop("meaning")
            entries.append({**SCOPE, **row, "processorText": meaning, "cardStatus": "unknown", "rules": [], "sources": sources})
    if evidence:
        raise ValueError("Missing editorial rows for boarding response codes")
    counts = {name: sum(row["field"] == name for row in entries) for name in (RESULT, MESSAGE)}
    profile = {**SCOPE, "fields": counts, "codePatterns": {RESULT: "Ok|Error", MESSAGE: "[EI][0-9]{5}"}}
    return {"processors": [profile], "entries": entries}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream-dir", type=Path, help="Local directory containing mb-guide.pdf, badu-errors.go and responseCodes.json")
    parser.add_argument("--check", action="store_true", help="Compare the generated profile with the bundled catalog")
    args = parser.parse_args()
    generated = generate(args.upstream_dir)
    if args.check:
        catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
        for key, expected in generated.items():
            actual = [row for row in catalog_collection(catalog, key) if all(row[k] == v for k, v in SCOPE.items())]
            if actual != expected:
                raise SystemExit(f"Merchant Boarding {key} differ from the verified sources")
        print(f"Verified {len(generated['entries'])} Merchant Boarding XML assignments.")
    else:
        print(json.dumps(generated, ensure_ascii=False, indent=2))
