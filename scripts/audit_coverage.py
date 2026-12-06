"""List catalog coverage and decision differences for a field-by-field review."""
import argparse
from catalog_format import catalog_entries
from collections import defaultdict
import csv
import json
from pathlib import Path
import sys

from catalog_ranges import field_count
from diff_catalog import index_fields


ROOT = Path(__file__).resolve().parents[1]
IDENTITY = ("processor", "api", "field")
DECISION = ("baseAction", "cardStatus", "errorKind", "audience")
CODE_HELPER = "authorizeNet.status"  # Accepts a code argument instead of a gateway response.


def key(row, names):
    return tuple(row[name] for name in names)


def field_rows(catalog, operations):
    entries = defaultdict(list)
    for row in catalog_entries(catalog):
        entries[key(row, IDENTITY)].append(row)

    inspection = defaultdict(set)
    shortcuts = defaultdict(set)
    for name, spec in operations.items():
        bindings = shortcuts if name == CODE_HELPER else inspection
        fields = [*spec["primary"], *spec.get("extra", []), *spec.get("requestEnvelope", {}).get("fields", [])]
        for field in fields:
            bindings[spec["processor"], spec["api"], field].add(name)

    profiles = index_fields(catalog["processors"])
    undeclared = (entries.keys() | inspection.keys() | shortcuts.keys()) - profiles.keys()
    if undeclared:
        raise ValueError(f"Undeclared processor/API/field: {sorted(undeclared)}")
    for scope, profile in sorted(profiles.items()):
        rows = entries[scope]
        reachable = field_count(rows, profile["codePattern"])
        if reachable != profile["count"]:
            raise ValueError(f"{scope} declares {profile['count']} codes, found {reachable}")
        yield (*scope, len(rows), reachable, ", ".join(sorted(inspection[scope])), ", ".join(sorted(shortcuts[scope])))


def decision_rows(catalog):
    groups = defaultdict(list)
    for row in catalog_entries(catalog):
        groups[row["processor"], row["reason"]].append(row)
    for (processor, reason), group in sorted(groups.items()):
        if len({key(row, DECISION) for row in group}) < 2:
            continue
        for row in sorted(group, key=lambda r: (*key(r, ("api", "field", "code")), "codeRange" in r)):
            yield (processor, reason, row["api"], row["field"], row["code"],
                   row.get("codeRange", {}).get("last", ""), *key(row, DECISION))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("view", choices=("fields", "decisions"))
    parser.add_argument("--processor", help="Exact processor identifier from the catalog")
    args = parser.parse_args()
    catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
    if args.processor is not None and args.processor not in {p["processor"] for p in catalog["processors"]}:
        parser.error(f"Unknown processor: {args.processor}")
    if args.view == "fields":
        operations = json.loads((ROOT / "clients/operations.json").read_text(encoding="utf-8"))
        rows = field_rows(catalog, operations)
        header = (*IDENTITY, "storedEntries", "reachableCodes", "inspection", "codeHelpers")
    else:
        rows = decision_rows(catalog)
        header = ("processor", "reason", "api", "field", "code", "rangeLast", *DECISION)
    writer = csv.writer(sys.stdout, delimiter="\t", lineterminator="\n")
    writer.writerow(header)
    writer.writerows(row for row in rows if args.processor is None or row[0] == args.processor)


if __name__ == "__main__":
    main()
