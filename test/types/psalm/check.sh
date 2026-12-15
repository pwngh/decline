#!/bin/sh
# Run in the installed Composer consumer. The checker is a development tool.
set -eu
fixtures=$(cd "$(dirname "$0")" && pwd)
consumer=$(pwd)
scratch=$(mktemp -d)
trap 'rm -rf "$scratch"' EXIT
cp "$fixtures/consumer.php" "$fixtures/invalid.php" "$scratch/"
ln -s "$consumer/vendor" "$scratch/vendor"
cd "$scratch"
cat > psalm.xml <<'XML'
<psalm errorLevel="1">
  <projectFiles><file name="consumer.php"/><file name="invalid.php"/></projectFiles>
  <stubs><file name="vendor/pwngh/decline/clients/php/psalm/decline.stub"/></stubs>
</psalm>
XML
checker=${PSALM_BIN:-"$consumer/vendor/bin/psalm"}
"$checker" --no-cache --no-progress consumer.php "$@"
if "$checker" --no-cache --no-progress --output-format=json invalid.php > errors.json; then
    echo "Psalm accepted invalid Decline calls." >&2
    exit 1
fi
python3 -I - <<'PY'
import json
from pathlib import Path

errors = {(issue["line_from"], issue["type"]) for issue in json.loads(Path("errors.json").read_text())}
required = {(6, "InvalidArgument"), (7, "UndefinedInterfaceMethod"), (9, "PossiblyUndefinedArrayOffset")}
if not required <= errors:
    raise SystemExit(f"Missing expected consumer diagnostics: {required - errors}")
PY
