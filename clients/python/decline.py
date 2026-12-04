import json
import re
from copy import deepcopy
from functools import lru_cache
from pathlib import Path

_CATALOG = Path(__file__).resolve().parents[2] / "data" / "catalog.json"


@lru_cache(maxsize=1)
def _decode_catalog(source: bytes) -> dict:
    return json.loads(source.decode("utf-8"))


def _catalog() -> dict:
    return _decode_catalog(_CATALOG.read_bytes())


def processors() -> list:
    return deepcopy(_catalog()["processors"])


def lookup(input=None) -> dict:
    if (
        not isinstance(input, dict)
        or input.keys() - {"processor", "api", "field", "code"}
        or not {"processor", "field", "code"} <= input.keys()
        or any(
            not isinstance(value, str) or not 1 <= len(value) <= 128
            for value in input.values()
        )
    ):
        return {"error": "invalid_input"}

    processor, field, code = input["processor"], input["field"], input["code"]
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

    entry = None
    scope = (processor, source["api"], field)
    for row in catalog["entries"]:
        if (row["processor"], row["api"], row["field"]) != scope:
            continue
        if "codeRange" in row:
            first, last = row["codeRange"]["first"], row["codeRange"]["last"]
            if (
                code.isascii()
                and code.isdigit()
                and len(code) == len(first)
                and first <= code <= last
            ):
                entry = row
        elif row["code"] == code:
            entry = row
            break
    if entry is not None:
        return {**deepcopy(entry), "code": code, "dataVersion": catalog["dataVersion"]}
    return {"reason": "unknown", "code": code, "dataVersion": catalog["dataVersion"]}


def __getattr__(name):
    if name != "decline":
        raise AttributeError(name)
    if __package__:
        from ._decline_responses import response_helpers
    else:
        from _decline_responses import response_helpers
    helpers = response_helpers(lookup)
    globals()["decline"] = helpers
    return helpers
