"""Verify the Accept.js tokenization callback message codes against the provider guide."""
import argparse
from catalog_format import catalog_collection
import csv
import hashlib
from html import unescape
import json
from pathlib import Path
import re

from build_authorizenet import ENVELOPE, ROOT, cite, read_input

GUIDE = "https://developer.authorize.net/api/reference/features/acceptjs.html"
SCOPE = {"processor": "authorize.net", "api": "accept-js"}
PATTERN = "[EI]_WC_[0-9]{2}"
RESULT_FIELD = "messages.resultCode"
STATUS_SECTION = "#Examining_the_Response_for_Accept.js_Request_Status"
TABLE_DIGEST = "75d839c25bf79671343dff1428d357fdec7dc44b22344c0b9b81ef42a5121533"
DATE = "2026-12-04"


def example(page, element_id):
    match = re.search(r'<textarea\b[^>]*\bid="' + element_id + r'"[^>]*>(.*?)</textarea>', page, re.S)
    if not match:
        raise ValueError(f"Missing Accept.js example {element_id}")
    return unescape(match[1])


def generate(directory):
    page = read_input("acceptjs.html", GUIDE, directory).decode()
    match = re.search(r'id="Appendix_Error_Codes"[^>]*>.*?<table\b[^>]*>(.*?)</table>', page, re.S)
    if not match:
        raise ValueError("Review the Accept.js appendix table")
    markup = match[1]
    table = " ".join(unescape(re.sub(r"<[^>]*>", " ", markup)).split())
    if hashlib.sha256(table.encode()).hexdigest() != TABLE_DIGEST:
        raise ValueError("Review the Accept.js appendix codes and explanations")
    codes = re.findall(r"<tr\b[^>]*>\s*<td\b[^>]*>\s*<code>([EI]_WC_[0-9]{2})</code>", markup)
    status_section = page.split('id="' + STATUS_SECTION[1:] + '"', 1)[1].split("</p>", 1)[0]
    status_text = " ".join(unescape(re.sub(r"<[^>]*>", " ", status_section)).split())
    if "resultCode element will have a status of either Ok or Error" not in status_text:
        raise ValueError("Review the Accept.js tokenization result statuses")
    handler = example(page, "code-js-responseHandler1")
    success = json.loads(example(page, "code-json-response2"))
    if ('response.messages.resultCode === "Error"' not in handler or "response.messages.message[i].code" not in handler
            or success["messages"]["resultCode"] != "Ok" or success["messages"]["message"][0]["code"] != "I_WC_01"
            or not success["opaqueData"].get("dataValue")):
        raise ValueError("Review the Accept.js callback field and successful tokenization example")
    with (ROOT / "scripts/acceptjs.tsv").open(encoding="utf-8", newline="") as source:
        reviewed = list(csv.DictReader(source, delimiter="\t"))
    if [*codes, "Ok", "Error"] != [row["code"] for row in reviewed] or len(codes) != len(set(codes)):
        raise ValueError("The Accept.js assignments differ from the provider table")
    entries = []
    for row in reviewed:
        code = row["code"]
        if code in ("Ok", "Error"):
            field = RESULT_FIELD
            value_source = (cite(GUIDE + "#NonHosted_Form_Sample_Response_Object", '"Ok"', DATE) if code == "Ok"
                            else cite(GUIDE + STATUS_SECTION, '=== "Error"', DATE))
            sources = [cite(GUIDE + STATUS_SECTION, "resultCode", DATE), value_source]
        else:
            field = ENVELOPE
            field_source = (cite(GUIDE + "#NonHosted_Form_Sample_Response_Object", "I_WC_01", DATE) if code == "I_WC_01"
                            else cite(GUIDE + STATUS_SECTION, "response.messages.message[i].code", DATE))
            sources = [cite(GUIDE + "#Appendix_Error_Codes", code, DATE), field_source]
        entries.append({**SCOPE, "field": field, "code": code, "reason": row["reason"], "errorKind": row["kind"],
                        "audience": row["audience"], "baseAction": row["action"], "processorText": row["meaning"],
                        "cardStatus": "unknown", "rules": [],
                        "sources": sources})
    profile = {**SCOPE, "fields": {ENVELOPE: len(codes), RESULT_FIELD: 2},
               "codePatterns": {ENVELOPE: PATTERN, RESULT_FIELD: "Ok|Error"}}
    return {"processors": [profile], "entries": entries}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream-dir", type=Path, help="Read acceptjs.html from this directory")
    parser.add_argument("--check", action="store_true", help="Compare with the published profile")
    args = parser.parse_args()
    try:
        rows = generate(args.upstream_dir)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
            for key, expected in rows.items():
                actual = [r for r in catalog_collection(catalog, key) if all(r[k] == v for k, v in SCOPE.items())]
                if actual != expected:
                    raise ValueError(f"Published Accept.js {key} differ")
            print(f"Verified {len(rows['entries'])} Accept.js callback assignments.")
        else:
            print(json.dumps(rows, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, IndexError) as error:
        parser.exit(1, f"Unable to verify Accept.js codes: {error}\n")
