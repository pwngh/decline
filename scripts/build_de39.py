"""Regenerate the two-character iso8583tool spec87ascii field 39 reference."""
import argparse
from catalog_format import catalog_entries
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
REVIEW = "2026-12-03"
REV = "093da443bd6e058c4f78f833931f3c143af5d26e"
SOURCE = "internal/annotate/annotate.go"
BLOB = f"https://github.com/nao1215/iso8583tool/blob/{REV}/{SOURCE}"
RAW = f"https://raw.githubusercontent.com/nao1215/iso8583tool/{REV}/{SOURCE}"
DIGEST = "2c2616460b7277c3180e4364f32d4b4cbb46faddc69b8250a07aa0ee2ef9e2a1"
NAMESPACE = {"processor": "iso8583", "api": "iso8583tool-spec87ascii"}
FIELD = "39"
FORMAT = "[0-9A-Z]{2}"


def indexed_labels(upstream):
    if hashlib.sha256(upstream).hexdigest() != DIGEST:
        raise ValueError("The source differs from the reviewed revision.")
    lines = upstream.decode("utf-8").splitlines()
    opening = lines.index("var responseCodes = map[string]string{")
    close = lines.index("}", opening + 1)
    labels = {}
    for offset in range(opening + 1, close):
        match = re.fullmatch(r'\s*"([0-9A-Z]{2})": "([^"]+)",', lines[offset])
        if not match or match[1] in labels:
            raise ValueError(f"Unrecognized or duplicate response assignment at line {offset + 1}")
        labels[match[1]] = (offset + 1, match[2])
    return labels


def generate(upstream):
    labels = indexed_labels(upstream)
    with (ROOT / "scripts/de39_copy.tsv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    if sorted(row["code"] for row in rows) != sorted(labels):
        raise ValueError("The reviewed merchant explanations and source assignments differ.")
    entries = []
    for row in sorted(rows, key=lambda item: item["code"]):
        code = row["code"]
        line, _ = labels[code]
        entries.append({
            **NAMESPACE, "field": FIELD, "code": code, "processorText": row["meaning"],
            "reason": row["reason"], "errorKind": "network_response", "audience": row["audience"],
            "cardStatus": row["card_status"], "baseAction": row["action"], "rules": [],
            "sources": [{"url": f"{BLOB}#L{line}", "checkedAt": REVIEW, "quote": code}],
        })
    return {"processors": [{**NAMESPACE, "fields": {FIELD: len(entries)},
                            "codePatterns": {FIELD: FORMAT}}], "entries": entries}


def profile_from(catalog):
    def in_namespace(row):
        return all(row.get(key) == value for key, value in NAMESPACE.items())

    indices = [row for row in catalog["processors"] if in_namespace(row) and FIELD in row["fields"]]
    return {
        "processors": [{**NAMESPACE, "fields": {FIELD: row["fields"][FIELD]},
                        "codePatterns": {FIELD: row.get("codePatterns", {}).get(FIELD)}} for row in indices],
        "entries": [row for row in catalog_entries(catalog) if in_namespace(row) and row["field"] == FIELD],
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Use a cached copy of the pinned annotate.go")
    parser.add_argument("--check", action="store_true", help="Compare with this profile in data/catalog.json")
    args = parser.parse_args()
    if args.upstream:
        upstream = args.upstream.read_bytes()
    else:
        with urlopen(RAW, timeout=20) as source:
            upstream = source.read()
    generated = generate(upstream)
    if args.check:
        catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
        if profile_from(catalog) != generated:
            sys.exit("The bundled field 39 catalog differs from the reviewed build.")
        print("Verified field 39 assignments.")
    else:
        json.dump(generated, sys.stdout, indent=2, ensure_ascii=False)
        print()


if __name__ == "__main__":
    main()
