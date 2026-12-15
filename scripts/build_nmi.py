"""Generate the field-qualified NMI Direct Post reference from pinned client source."""
import argparse
from catalog_format import catalog_collection
from citation_excerpts import with_excerpts
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
NAMESPACE = {"processor": "nmi", "api": "direct-post"}
CHECKED = "2026-12-03"
REPO = "CarrotCat-Corp/PaymentGatewayDotnet"
REV = "4e290df0694e9f351f12c2ff2f7c8da0be063793"
BASE = f"https://github.com/{REPO}/blob/{REV}/PaymentGatewayDotnet/Shared/"
RAW = f"https://raw.githubusercontent.com/{REPO}/{REV}/PaymentGatewayDotnet/Shared/"
FILES = {
    "ResultCodes.cs": "4b51f857513e0b9c530ca8fe1c83827bf863ba4e8cb98ccc0d2164584bbbc33a",
    "TransactionResponse.cs": "44aa87636334bfb82aeec06e62d0bbb963d2973c8b3dbb263e9a1c1e2bd1388d",
}
FIELDS = {
    "response": ("TransactionResponse.cs", "ParseInt", "[0-9]"),
    "response_code": ("ResultCodes.cs", "GetResponseCodeString", "[0-9]{3}"),
    "avsresponse": ("ResultCodes.cs", "GetAvsResponseString", "[A-Z0-9]"),
    "cvvresponse": ("ResultCodes.cs", "GetCvvResponseString", "[A-Z]"),
}
NMI_CODES = "https://docs.nmi.com/reference/response-codes"
PARTIAL = "https://docs.nmi.com/docs/partial-approvals"


def assignments(cache):
    documents = {}
    for name, digest in FILES.items():
        if cache:
            content = (cache / name).read_bytes()
        else:
            with urlopen(RAW + name, timeout=20) as stream:
                content = stream.read()
        if hashlib.sha256(content).hexdigest() != digest:
            raise ValueError(f"Source digest mismatch for {name}.")
        documents[name] = content.decode("utf-8-sig").splitlines()

    sources = {}
    for field, (name, method, pattern) in FIELDS.items():
        lines = documents[name]
        start = next(i for i, line in enumerate(lines) if f" {method}(" in line)
        end = next(i for i in range(start, len(lines)) if lines[i].strip() == "default:")
        for i in range(start, end):
            match = re.fullmatch(r'\s*case (?:"([a-z0-9]+)"|([0-9]+)):', lines[i])
            if match:
                literal = match[1] or match[2]
                code = literal.upper()  # The gateway publishes uppercase flags; the C# switch lowercases its input.
                key = field, code
                if key in sources or not re.fullmatch(pattern, code):
                    raise ValueError(f"Duplicate or malformed assignment: {key}")
                sources[key] = [(BASE + name + f"#L{i + 1}", literal), (NMI_CODES, code)]
    sources["response", "1"].append((PARTIAL, "response=1"))
    sources["response_code", "100"].append((PARTIAL, "response_code=100"))
    sources["response_code", "301"][-1] = ("https://docs.nmi.com/reference/rate-limiting", "301")
    sources["response_code", "440"].append(("https://support.nmi.com/hc/en-gb/articles/360033371552-Processor-Errors", "440"))
    return sources


def generate(cache):
    sources = assignments(cache)
    with (ROOT / "scripts/nmi_copy.tsv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    if sorted((row["field"], row["code"]) for row in rows) != sorted(sources):
        raise ValueError("The reviewed explanations and upstream case labels differ.")
    entries = []
    for row in rows:
        field, code = row["field"], row["code"]
        entries.append({**NAMESPACE, "field": field, "code": code,
                        "processorText": row["meaning"], "reason": row["reason"], "errorKind": row["kind"],
                        "audience": "merchant", "cardStatus": row["cardStatus"],
                        "baseAction": row["action"], "rules": [],
                        "sources": [{"url": url, "checkedAt": CHECKED, "quote": quote}
                                    for url, quote in sources[field, code]]})
    counts = Counter(row["field"] for row in entries)
    profile = {**NAMESPACE, "fields": {field: counts[field] for field in FIELDS},
               "codePatterns": {field: spec[2] for field, spec in FIELDS.items()}}
    return {"processors": [profile], "entries": with_excerpts(entries)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, help="Use an offline copy of the pinned PaymentGatewayDotnet/Shared directory")
    parser.add_argument("--check", action="store_true", help="Verify this profile in data/catalog.json")
    args = parser.parse_args()
    shard = generate(args.source_dir)
    if args.check:
        catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
        for part, expected in shard.items():
            group = [row for row in catalog_collection(catalog, part) if all(row[key] == val for key, val in NAMESPACE.items())]
            if group != expected:
                sys.exit(f"Published NMI {part} differ from the reviewed build.")
        print(f"Verified {len(shard['entries'])} NMI field-qualified entries.")
    else:
        print(json.dumps(shard, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
