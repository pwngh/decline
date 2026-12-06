"""Generate consumer declarations from the catalog schema and public operations."""

import argparse
import json
from pathlib import Path

from decision_types import decision_types
from types_javascript import render as javascript
from types_php import render as php
from types_python import render as python

ROOT = Path(__file__).resolve().parents[1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="report stale declarations without writing")
    args = parser.parse_args()
    schema = json.loads((ROOT / "contracts/entry.schema.json").read_bytes())
    decisions = decision_types(json.loads((ROOT / "contracts/decision.schema.json").read_bytes()))
    operations = json.loads((ROOT / "clients/operations.json").read_bytes())
    stale = []
    count = 0
    for render in (javascript, python, php):
        for name, content in render(schema, operations, decisions).items():
            count += 1
            path = ROOT / name
            data = content.encode("utf-8")
            if path.is_file() and path.read_bytes() == data:
                continue
            if args.check:
                stale.append(name)
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)
    if stale:
        parser.exit(1, "Regenerate with npm run types:build:\n" + "\n".join(stale) + "\n")
    print(f"{count} public type files {'verified' if args.check else 'generated'}.")


if __name__ == "__main__":
    main()
