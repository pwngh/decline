"""Compare two local Decline catalog snapshots and print their differences as JSON."""
import argparse
import hashlib
import json
from pathlib import Path

from catalog_format import catalog_entries


FIELD_KEY = ("processor", "api", "field")
ENTRY_KEY = (*FIELD_KEY, "code")
EVIDENCE_FIELDS = {"sources", "tested"}
DEFAULT_PATTERN = "[0-9]{1,2}"  # Historical field profiles use the lookup client's default.


def identity(row, names):
    key = tuple(row[name] for name in names)
    if not all(isinstance(value, str) and value for value in key):
        raise ValueError(f"Expected nonempty strings for {', '.join(names)}")
    return key


def index_entries(entries):
    index = {}
    for row in entries:
        kind = "range" if "codeRange" in row else "exact"
        key = (*identity(row, ENTRY_KEY), kind)
        if key in index:
            raise ValueError(f"Duplicate catalog identity: {key}")
        if kind == "range":
            first, last = row["codeRange"]["first"], row["codeRange"]["last"]
            if (first != row["code"] or not isinstance(last, str) or len(first) != len(last)
                    or not all(bound.isascii() and bound.isdigit() for bound in (first, last))
                    or len(first) > 128 or first > last):
                raise ValueError(f"Invalid decimal range for {key}")
        index[key] = row
    return index


def index_fields(profiles):
    index = {}
    seen_profiles = set()
    for profile in profiles:
        prefix = identity(profile, ("processor", "api"))
        if prefix in seen_profiles:
            raise ValueError(f"Duplicate processor/API profile: {prefix}")
        seen_profiles.add(prefix)
        patterns = profile.get("codePatterns", {})
        for field, count in profile["fields"].items():
            key = (*prefix, field)
            pattern = patterns.get(field, DEFAULT_PATTERN)
            if type(count) is not int or count < 0 or not isinstance(pattern, str):
                raise ValueError(f"Invalid field count or pattern for {key}")
            index[key] = {**dict(zip(FIELD_KEY, key)), "count": count, "codePattern": pattern}
    return index


def parse_snapshot(raw, source):
    try:
        catalog = json.loads(raw)
        version = catalog["dataVersion"]
        if not isinstance(version, str) or not version:
            raise ValueError("Expected a dataVersion string")
        if not isinstance(catalog["processors"], list) or not isinstance(catalog["sources"], list):
            raise ValueError("Expected sources and processors arrays")
        metadata = {"dataVersion": version, "sha256": hashlib.sha256(raw).hexdigest()}
        return metadata, index_entries(catalog_entries(catalog)), index_fields(catalog["processors"])
    except (AttributeError, KeyError, TypeError, ValueError) as error:
        raise ValueError(f"{source}: {error}") from error


def changed_values(before, after):
    changes = {}
    for name in sorted(before.keys() | after.keys()):
        if name in before and name in after and before[name] == after[name]:
            continue
        changes[name] = {}
        if name in before:
            changes[name]["before"] = before[name]
        if name in after:
            changes[name]["after"] = after[name]
    return changes


def classification(changes):
    if changes.keys() <= EVIDENCE_FIELDS:
        return "evidence"
    if changes.keys() <= EVIDENCE_FIELDS | {"processorText"}:
        return "description"
    return "behavior"


def compare(before, after, key_names):
    changed = []
    for key in sorted(before.keys() & after.keys()):
        changes = changed_values(before[key], after[key])
        if changes:
            row = dict(zip(key_names, key))
            if "kind" in row:
                row["classification"] = classification(changes)
            changed.append({**row, "changes": changes})
    return {
        "added": [after[key] for key in sorted(after.keys() - before.keys())],
        "removed": [before[key] for key in sorted(before.keys() - after.keys())],
        "changed": changed,
    }


def render_diff(before_snapshot, after_snapshot):
    before, old_entries, old_fields = before_snapshot
    after, new_entries, new_fields = after_snapshot
    report = {
        "before": before,
        "after": after,
        "entries": compare(old_entries, new_entries, (*ENTRY_KEY, "kind")),
        "fields": compare(old_fields, new_fields, FIELD_KEY),
    }
    return json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("before", type=Path, help="Earlier catalog.json")
    parser.add_argument("after", type=Path, help="Later catalog.json")
    args = parser.parse_args()
    try:
        before = parse_snapshot(args.before.read_bytes(), args.before)
        after = parse_snapshot(args.after.read_bytes(), args.after)
    except (OSError, ValueError) as error:
        parser.exit(2, f"{parser.prog}: {error}\n")
    print(render_diff(before, after), end="")


if __name__ == "__main__":
    main()
