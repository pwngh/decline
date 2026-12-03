import json
import re
from pathlib import Path

_CATALOG = Path(__file__).resolve().parents[2] / "data" / "catalog.json"


def _catalog() -> dict:
    with _CATALOG.open(encoding="utf-8") as source:
        return json.load(source)


def processors() -> list:
    return _catalog()["processors"]


def lookup(input=None) -> dict:
    if (not isinstance(input, dict) or input.keys() - {"processor", "api", "field", "code"}
            or not {"processor", "field", "code"} <= input.keys()
            or any(not isinstance(v, str) or not 1 <= len(v) <= 128 for v in input.values())):
        return {"error": "invalid_input"}

    processor, field, code = input["processor"], input["field"], input["code"]
    if not re.fullmatch(r"[\x20-\x7E]+", code):
        return {"error": "invalid_input"}

    catalog = _catalog()
    candidates = [row for row in catalog["processors"] if row["processor"] == processor
                  and ("api" not in input or row["api"] == input["api"])]
    source = next((row for row in candidates if field in row["fields"]), None)
    if source is None or any(row["api"] != source["api"] for row in candidates):
        return {"error": "invalid_input"}
    pattern = source.get("codePatterns", {}).get(field, "[0-9]{1,2}")
    if not re.fullmatch(pattern, code, re.ASCII):
        return {"error": "invalid_input"}

    for row in catalog["entries"]:
        if (row["processor"], row["api"], row["field"], row["code"]) == (processor, source["api"], field, code):
            return {**row, "dataVersion": catalog["dataVersion"]}
    return {"reason": "unknown", "code": code, "dataVersion": catalog["dataVersion"]}
