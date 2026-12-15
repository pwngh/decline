"""Supplement provider field bindings with reviewed, row-specific publisher excerpts."""

from collections import defaultdict
import csv
from pathlib import Path

EXCERPTS = Path(__file__).with_suffix(".tsv")
KEY = ("processor", "api", "field", "code")


def reviewed_excerpts():
    by_entry = defaultdict(list)
    with EXCERPTS.open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source, delimiter="\t"):
            key = tuple(row.pop(name) for name in KEY)
            if row.keys() != {"url", "quote", "checkedAt"} or not all(row.values()):
                raise ValueError(f"Malformed citation excerpt for {key}")
            if row in by_entry[key]:
                raise ValueError(f"Duplicate citation excerpt for {key}")
            by_entry[key].append(row)
    return by_entry


def with_excerpts(entries):
    """Keep pinned assignments and field citations intact. Never read the catalog being rebuilt."""
    excerpts = reviewed_excerpts()
    result = []
    for entry in entries:
        key = tuple(entry[name] for name in KEY)
        if key in excerpts and "codeRange" not in entry:
            entry = {**entry, "sources": [*entry["sources"], *excerpts[key]]}
        result.append(entry)
    return result
