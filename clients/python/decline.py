"""Look up processor codes in the bundled Decline catalog."""

import json
import re
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

_HERE = Path(__file__).resolve().parent
if __name__ == __package__:  # Installed as decline/__init__.py.
    _CATALOG = _HERE / "catalog.json"
    _OPERATIONS = _HERE / "operations.json"
else:  # A checkout shares these resources with the other clients.
    _CATALOG = _HERE.parents[1] / "data" / "catalog.json"
    _OPERATIONS = _HERE.parent / "operations.json"
_REQUIRED_FIELDS = frozenset({"processor", "field", "code"})
_ALLOWED_FIELDS = _REQUIRED_FIELDS | {"api"}


@lru_cache(maxsize=1)
def _decode_catalog(source: bytes) -> dict:
    return json.loads(source.decode("utf-8"))


def _catalog() -> dict:
    return _decode_catalog(_CATALOG.read_bytes())


def processors() -> list:
    """Return the available processors and their fields."""
    return deepcopy(_catalog()["processors"])


def _valid_lookup_input(data):
    if not isinstance(data, dict):
        return False

    missing = _REQUIRED_FIELDS - data.keys()
    unexpected = data.keys() - _ALLOWED_FIELDS
    if missing or unexpected:
        return False

    return all(
        isinstance(value, str) and 1 <= len(value) <= 128
        for value in data.values()
    )


def _find_entry(entries, scope, code):
    """Prefer an exact code to a matching fixed-width range."""
    range_match = None
    for row in entries:
        if (row["processor"], row["api"], row["field"]) != scope:
            continue
        if "codeRange" not in row:
            if row["code"] == code:
                return row
            continue

        bounds = row["codeRange"]
        if (
            code.isascii()
            and code.isdigit()
            and len(code) == len(bounds["first"])
            and bounds["first"] <= code <= bounds["last"]
        ):
            range_match = row
    return range_match


def lookup(input=None) -> dict:
    """Resolve an exact processor field and code against the local catalog."""
    if not _valid_lookup_input(input):
        return {"error": "invalid_input"}

    processor = input["processor"]
    field = input["field"]
    code = input["code"]
    if not re.fullmatch(r"[\x20-\x7E]+", code):
        return {"error": "invalid_input"}

    catalog = _catalog()
    candidates = [
        row
        for row in catalog["processors"]
        if row["processor"] == processor
        and field in row["fields"]
        and ("api" not in input or row["api"] == input["api"])
    ]
    if len(candidates) != 1:
        return {"error": "invalid_input"}

    source = candidates[0]
    pattern = source.get("codePatterns", {}).get(field, "[0-9]{1,2}")
    if not re.fullmatch(pattern, code, re.ASCII):
        return {"error": "invalid_input"}

    scope = (processor, source["api"], field)
    entry = _find_entry(catalog["entries"], scope, code)
    result = {"reason": "unknown"} if entry is None else deepcopy(entry)
    result["code"] = code
    result["dataVersion"] = catalog["dataVersion"]
    return result


def __getattr__(name):
    if name != "decline":
        raise AttributeError(name)

    if __package__:
        from ._decline_responses import response_helpers
    else:
        from _decline_responses import response_helpers

    helpers = response_helpers(lookup, _OPERATIONS)
    globals()["decline"] = helpers
    return helpers
