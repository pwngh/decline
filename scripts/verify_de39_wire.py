"""Round-trip field 39 through the pinned iso8583tool binary, using only synthetic messages."""
import argparse
import json
from pathlib import Path
import subprocess

from build_de39 import FIELD, NAMESPACE, REV, ROOT, indexed_labels


def verify_unknowns(unknown, labels):
    overlap = unknown.intersection(labels)
    if overlap:
        raise ValueError(f"Unknown controls have assigned values: {sorted(overlap)}")


def verify_message(code, parsed, labels):
    if parsed.get("mti") != "0110" or parsed.get("fields") != {FIELD: code}:
        raise ValueError(f"{code}: original message type or field 39 value did not round-trip")
    expected = [{"path": FIELD, "value": code, "meaning": labels[code][1]}] if code in labels else []
    if parsed.get("decoded", []) != expected:
        raise ValueError(f"{code}: decoded assignment differs from pinned source")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cli", type=Path, required=True)
    parser.add_argument("--upstream", type=Path, required=True)
    args = parser.parse_args()
    cli = str(args.cli.resolve())
    build = subprocess.check_output(["go", "version", "-m", cli], text=True).splitlines()
    if not {f"build\tvcs.revision={REV}", "build\tvcs.modified=false"} <= {line.strip() for line in build}:
        parser.error("Build the CLI from a clean checkout of the pinned revision.")

    labels = indexed_labels(args.upstream.read_bytes())
    cases = json.loads((ROOT / "test/lookup.json").read_text(encoding="utf-8"))
    unknown = {c["input"]["code"] for c in cases if c["status"] == 404 and c["input"]["field"] == FIELD
               and all(c["input"].get(k) == v for k, v in NAMESPACE.items())}
    verify_unknowns(unknown, labels)
    for code in sorted(labels.keys() | unknown):
        document = json.dumps({"mti": "0110", "fields": {FIELD: code}})
        wire = subprocess.run([cli, "convert", "-", "--to", "hex", "--spec", "spec87ascii"],
                              input=document, text=True, capture_output=True, check=True).stdout
        output = subprocess.run([cli, "view", "-", "--encoding", "hex", "--spec", "spec87ascii",
                                 "--filter", FIELD, "--format", "json"],
                                input=wire, text=True, capture_output=True, check=True)
        verify_message(code, json.loads(output.stdout), labels)
    print(f"Round-tripped {len(labels)} assigned values and {len(unknown)} unassigned controls.")


if __name__ == "__main__":
    main()
