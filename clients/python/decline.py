"""Look up processor codes in the bundled Decline catalog."""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
from copy import deepcopy
from functools import lru_cache, partial
from pathlib import Path
from threading import Lock
from typing import Optional

_HERE = Path(__file__).resolve().parent
if __name__ == __package__:  # Installed as decline/__init__.py.
    _CATALOG = _HERE / "catalog.json"
    _OPERATIONS = _HERE / "operations.json"
else:  # A checkout shares these resources with the other clients.
    _CATALOG = _HERE.parents[1] / "data" / "catalog.json"
    _OPERATIONS = _HERE.parent / "operations.json"
_REQUIRED_FIELDS = frozenset({"processor", "field", "code"})
_ALLOWED_FIELDS = _REQUIRED_FIELDS | {"api"}
_catalog_lock = Lock()
_cached_catalog = None
_verified_snapshot = None
_NO_PIN = object()


def _reset_catalog_lock():
    # A worker can fork while a thread in its parent is reading the catalog.
    global _catalog_lock
    _catalog_lock = Lock()


if hasattr(os, "register_at_fork"):
    os.register_at_fork(after_in_child=_reset_catalog_lock)


def _file_version(stat):
    return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns, stat.st_ctime_ns


def _catalog() -> dict:
    global _cached_catalog
    path = _CATALOG
    with _catalog_lock:
        if _cached_catalog is not None:
            cached_path, version, catalog = _cached_catalog
            if path == cached_path and _file_version(path.stat()) == version:
                return catalog

        with path.open(encoding="utf-8") as source:
            # A concurrent replacement can change which file the path names.
            version = _file_version(os.fstat(source.fileno()))
            catalog = json.load(source)
        _cached_catalog = path, version, catalog
        return catalog


def _verified_catalog(data, pins):
    # A same-size overwrite can preserve timestamps. Only identical bytes permit
    # reuse, and each request must still satisfy every configured pin.
    global _verified_snapshot
    with _catalog_lock:
        if _verified_snapshot is not None and _verified_snapshot[0] == data:
            _, digests, catalog = _verified_snapshot
        else:
            digests, catalog = {}, None

        for value, name, _ in pins:
            if name not in digests:
                digests[name] = hashlib.new(name, data).hexdigest()
            if not hmac.compare_digest(digests[name], value.lower()):
                return None
        if catalog is None:
            catalog = json.loads(data)
            if not isinstance(catalog, dict) or not catalog:
                return None
            _verified_snapshot = data, digests, catalog
        return catalog


def _with_catalog(expected, operation):
    pins = [(os.getenv("DECLINE_CATALOG_SHA256"), "sha256", 64),
            (os.getenv("DECLINE_CATALOG_SHA384"), "sha384", 96)]
    pins = [(value, name, size) for value, name, size in pins if value is not None]
    if expected is not _NO_PIN:
        pins.append((expected, "sha256", 64))
    if not pins:
        return operation(None)

    failure = {"error": "catalog_integrity_failed"}
    if any(type(value) is not str or len(value) != size or
           re.fullmatch(r"[0-9a-fA-F]+", value) is None for value, _, size in pins):
        return failure
    try:
        catalog = _verified_catalog(_CATALOG.read_bytes(), pins)
    except (OSError, ValueError):
        return failure
    return failure if catalog is None else operation(catalog)


def processors(*, expected_catalog_sha256=_NO_PIN) -> list | dict:
    """Return the available processors and their fields."""
    return _with_catalog(expected_catalog_sha256, lambda catalog: deepcopy((catalog or _catalog())["processors"]))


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


def _find_entry(scope, code):
    if scope is None:
        return None
    if code in scope["exact"]:
        return scope["exact"][code]
    if code.isascii() and code.isdigit():
        for row in scope["ranges"]:
            bounds = row["codeRange"]
            if len(code) == len(bounds["first"]) and bounds["first"] <= code <= bounds["last"]:
                return row
    return None


def lookup(input=None, *, expected_catalog_sha256=_NO_PIN) -> dict:
    """Resolve an exact processor field and code against the local catalog."""
    return _with_catalog(expected_catalog_sha256, partial(_lookup_in, input))


def _lookup_in(input, catalog=None):
    if not _valid_lookup_input(input):
        return {"error": "invalid_input"}

    processor = input["processor"]
    field = input["field"]
    code = input["code"]
    if not re.fullmatch(r"[\x20-\x7E]+", code):
        return {"error": "invalid_input"}

    if catalog is None:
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

    scope = "|".join((processor, source["api"], field))
    entry = _find_entry(catalog["entriesByScope"].get(scope), code)
    result = {"reason": "unknown"}
    if entry is not None:
        result = {key: value for key, value in entry.items() if key != "sourceIds"}
        result["sources"] = [catalog["sources"][index] for index in entry["sourceIds"]]
        result = deepcopy(result)
    result["code"] = code
    result["dataVersion"] = catalog["dataVersion"]
    return result


def _inspection_lookup():
    """Use the same catalog snapshot for every signal in a single response."""
    return partial(_lookup_in, catalog=_catalog())


@lru_cache(maxsize=2)
def _metadata(path):
    return json.loads(path.read_text(encoding="utf-8"))


def _decision_policy():
    return _metadata(_OPERATIONS.with_name("decision-context.json"))["avs"]


def decide(input=None, *, expected_catalog_sha256=_NO_PIN) -> dict:
    """Decide an exact field or inspect a response and decide its primary field."""
    if __package__:
        from ._decline_responses.decision import field_decision, response_decision
    else:
        from _decline_responses.decision import field_decision, response_decision

    def resolve(catalog):
        if issubclass(type(input), dict) and dict.__contains__(input, "response"):
            report = _response_helpers()._inspect(input, catalog)
            return response_decision(report, _decision_policy)
        return field_decision(input, _catalog if catalog is None else lambda: catalog, _lookup_in, _decision_policy)

    return _with_catalog(expected_catalog_sha256, resolve)


@lru_cache(maxsize=1)
def _response_helpers():
    if __package__:
        from ._decline_responses import response_helpers
    else:
        from _decline_responses import response_helpers

    helpers = response_helpers(lookup, _metadata(_OPERATIONS), _OPERATIONS, _inspection_lookup, _lookup_in)
    helpers.decide = decide
    helpers.inspect = lambda request=None, *, expected_catalog_sha256=_NO_PIN: inspect(
        request, expected_catalog_sha256=expected_catalog_sha256)
    helpers.inspect_many = inspect_many
    helpers.detect_and_inspect = detect_and_inspect
    helpers.customer_text = partial(helpers.customer_text, inspect=inspect)
    return helpers


def inspect(input=None, *, expected_catalog_sha256=_NO_PIN) -> dict:
    """Inspect all supported fields in a single provider operation response."""
    return _with_catalog(expected_catalog_sha256, partial(_response_helpers()._inspect, input))


def inspect_many(items, *, expected_catalog_sha256=_NO_PIN) -> list | dict:
    """Inspect a list of requests using one catalog snapshot."""
    return _with_catalog(expected_catalog_sha256, partial(_response_helpers()._inspect_many, items))


def detect_and_inspect(input, *, expected_catalog_sha256=_NO_PIN) -> dict:
    """Inspect a parsed response with exactly one structural operation match."""
    return _with_catalog(expected_catalog_sha256, partial(_response_helpers()._detect_and_inspect, input))


def customer_text(input=None) -> Optional[str]:
    """Return reviewed checkout text for a supported response, or None."""
    return _response_helpers().customer_text(input)


def __getattr__(name):
    if name == "decline":
        return _response_helpers()
    raise AttributeError(name)
