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
    if not isinstance(input, dict) or input.keys() - {"processor", "api", "field", "code"}:
        return {"error": "invalid_input"}

    processor, api = input.get("processor"), input.get("api", "json")
    field, code = input.get("field"), input.get("code")
    if not isinstance(field, str) or not isinstance(code, str) or not re.fullmatch(r"[0-9]{1,2}", code):
        return {"error": "invalid_input"}

    catalog = _catalog()
    if not any(row["processor"] == processor and row["api"] == api and field in row["fields"]
               for row in catalog["processors"]):
        return {"error": "invalid_input"}

    for row in catalog["entries"]:
        if (row["processor"], row["api"], row["field"], row["code"]) == (processor, api, field, code):
            return {**row, "dataVersion": catalog["dataVersion"]}
    return {"reason": "unknown", "code": code, "dataVersion": catalog["dataVersion"]}
