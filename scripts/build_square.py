"""Reproduce Square v2 errors[].code and errors[].category from its pinned OpenAPI specification."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
REPO = "square/connect-api-specification"
REV = "674f83e43690f385ef89896309fa9f5d612f312a"
SHA256 = "76e7cc8ba3fd94c162a3339531aafe798d5556ac34ae03e8253df815b49305f1"
BLOB = f"https://github.com/{REPO}/blob/{REV}/api.json"
REVIEWED = "2026-12-03"
NS = {"processor": "square", "api": "v2"}
SCHEMAS = {"errors[].code": "ErrorCode", "errors[].category": "ErrorCategory"}
TOKEN = "[A-Z]+(?:_[A-Z]+)*"
CODE_PATTERN = TOKEN + "|V1_ACCESS_TOKEN|V1_APPLICATION|EXPECTED_BASE64_ENCODED_BYTE_ARRAY"
PUBLISHED_GROUPS = {"API_ERROR", "AUTHENTICATION_ERROR", "MERCHANT_SUBSCRIPTION_ERROR", "RATE_LIMIT_ERROR", "EXTERNAL_VENDOR_ERROR",
                    "PAYMENT_METHOD_ERROR", "REFUND_ERROR"}


def read_source(path):
    if path:
        data = path.read_bytes()
    else:
        with urlopen(f"https://raw.githubusercontent.com/{REPO}/{REV}/api.json", timeout=30) as source:
            data = source.read()
    if hashlib.sha256(data).hexdigest() != SHA256:
        raise ValueError("Square OpenAPI specification digest differs from the reviewed release")
    return data.decode("utf-8")


def source_ranges(lines, name):
    start = lines.index(f'      "{name}": {{') + 1
    found = {}
    for index in range(start, len(lines)):
        line = lines[index]
        if line.startswith("      }"):
            break
        match = re.fullmatch(r'            "name": "([A-Z_0-9]+)",', line)
        if match:
            code = match[1]
            if code in found or not lines[index + 1].startswith('            "description": '):
                raise ValueError(f"Invalid Square {name} assignment {code}")
            last = index + (3 if name == "ErrorCode" else 2)
            found[code] = f"{BLOB}#L{index + 1}-L{last}"
    return found


def generate(upstream):
    source = read_source(upstream)
    spec = json.loads(source)
    schemas = spec["components"]["schemas"]
    error = schemas["Error"]
    envelope = schemas["CreatePaymentResponse"]["properties"]["errors"]
    if (envelope["type"] != "array" or envelope["items"]["$ref"] != "#/components/schemas/Error"
            or set(error["required"]) != {"code", "category"} or spec["info"]["version"] != "2.0"):
        raise ValueError("Square v2 error envelope changed")
    with (ROOT / "scripts/square_errors.tsv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    copy = {(row["group"], row["code"]): row for row in rows}
    if len(copy) != len(rows):
        raise ValueError("Duplicate Square editorial row")
    patterns = {"errors[].code": CODE_PATTERN, "errors[].category": TOKEN}
    counts = {}
    entries = []
    lines = source.splitlines()
    for field, name in SCHEMAS.items():
        prop = field.split(".")[-1]
        definition = schemas[name]
        elements = definition["x-enum-elements"]
        codes = [e["name"] for e in elements]
        locations = source_ranges(lines, name)
        if (error["properties"][prop]["$ref"] != f"#/components/schemas/{name}"
                or definition["enum"] != codes or set(codes) != locations.keys()
                or len(codes) != (164 if name == "ErrorCode" else 8)):
            raise ValueError(f"Square {name} inventory changed")
        count = 0
        for elem in sorted(elements, key=lambda item: item["name"]):
            code = elem["name"]
            if not re.fullmatch(patterns[field], code):
                raise ValueError(f"Unsupported {field} identifier {code}")
            group = elem["error-category"] if name == "ErrorCode" else name
            if name == "ErrorCode" and group not in PUBLISHED_GROUPS:
                continue
            row = copy.pop((group, code))
            entries.append({**NS, "field": field, "code": code, "processorText": row["processorText"],
                            "reason": row["reason"], "errorKind": row["errorKind"], "audience": row["audience"],
                            "cardStatus": row["cardStatus"], "baseAction": row["baseAction"], "rules": [],
                            "sources": [{"url": locations[code], "quote": code, "checkedAt": REVIEWED}]})
            count += 1
        counts[field] = count
    if copy:
        raise ValueError(f"Square editorial rows outside the reviewed inventory: {list(copy)}")
    return {"processors": [{**NS, "fields": counts, "codePatterns": patterns}], "entries": entries}


def belongs(row):
    return all(row.get(k) == v for k, v in NS.items())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Use a local copy of the pinned api.json")
    parser.add_argument("--check", action="store_true", help="Compare the Square profile with the combined catalog")
    args = parser.parse_args()
    generated = generate(args.upstream)
    if not args.check:
        sys.stdout.write(json.dumps(generated, indent=2, ensure_ascii=False) + "\n")
        return
    catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
    for key in ("entries", "processors"):
        actual = [row for row in catalog[key] if belongs(row)]
        # Other Square fields can be added only with an explicit change to this profile.
        if actual != generated[key]:
            sys.exit(f"Square {key} differ from the pinned build")
    print(f"Verified {len(generated['entries'])} Square v2 error assignments.")


if __name__ == "__main__":
    main()
