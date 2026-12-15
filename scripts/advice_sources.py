"""Read current publisher docs and verify just the reviewed tables and response fields."""
import argparse
from hashlib import sha256
import json
import re
from urllib.request import Request, urlopen


def digest(value):
    return sha256(json.dumps(value, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def verify(label, value, expected):
    if digest(value) != expected:
        raise ValueError(f"The reviewed {label} changed")


def table(text, heading, header, *, width=None):
    """Read exactly one publisher Markdown table under this heading. Retain repeated codes."""
    parts = re.split(rf"^{re.escape(heading)}[ \t]*$", text, flags=re.M)
    if len(parts) != 2:
        raise ValueError(f"Missing or duplicate heading: {heading}")
    section = re.split(r"^#+ ", parts[1], maxsplit=1, flags=re.M)[0]
    body = section.splitlines()
    indices = [i for i, line in enumerate(body) if "|" in line]
    if len(indices) < 3:
        raise ValueError(f"Missing table under {heading}")
    lines = [line.strip() for line in body[indices[0]:indices[-1] + 1]]
    if any(not (line.startswith("|") and line.endswith("|")) for line in lines):
        raise ValueError(f"Expected a table under {heading}")
    columns, separator, *rows = [[cell.strip() for cell in line[1:-1].split("|")] for line in lines]
    if columns != header or separator != ["---"] * len(header):
        raise ValueError(f"Unexpected columns under {heading}")
    if any(len(row) != (width or len(header)) or not all(row) for row in rows):
        raise ValueError(f"Malformed row under {heading}")
    return sorted(rows)


def properties(schema):
    """Reject an indirect or conditional object masquerading as the reviewed inline definition."""
    supported = {"type", "properties", "additionalProperties", "required", "title", "description"}
    if schema.get("type") != "object" or any(k not in supported and not k.startswith("x-") for k in schema):
        raise ValueError("Unexpected object schema on the payment response path")
    return schema["properties"]


def response_schema(spec, path, status, *, method="post"):
    route = spec["paths"][path]
    operation = route[method]
    response = operation["responses"][status]
    media = response["content"]["application/json"]
    if any("$ref" in item for item in (route, operation, response, media)):
        raise ValueError(f"Indirect {method.upper()} {path} {status} response")
    return media["schema"]


def run(checks):
    parser = argparse.ArgumentParser(description="Check one live provider source without writing the catalog.")
    parser.add_argument("source", choices=checks)
    parser.add_argument("--check", action="store_true", required=True)
    args = parser.parse_args()
    url, check = checks[args.source]
    request = Request(url, headers={"User-Agent": "decline source audit (+https://github.com/pwngh/decline)"})
    limit = 16 * 1024 * 1024
    with urlopen(request, timeout=30) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise SystemExit(f"Source exceeds audit size limit: {url}")
    try:
        print(check(data.decode("utf-8")))
    except (ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
        raise SystemExit(f"{url}: {error}") from error
