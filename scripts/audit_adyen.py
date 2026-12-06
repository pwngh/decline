"""Compare resultCode on Adyen Checkout v72 payment and payment-details responses."""
import json
import re

from build_adyen import NS, REPO, RESPONSES, REV, payment_response, read_spec
from upstream_audit import audit_profile, publisher_revision, report_cli


def published_values(codes, description):
    if (not isinstance(codes, list) or not codes or not all(isinstance(code, str) and code for code in codes)
            or len(set(codes)) != len(codes)):
        raise ValueError("Expected distinct nonempty resultCode strings")
    values = {code: {"description": None} for code in codes}
    if description is None:
        return values
    lines = description.splitlines()
    if lines.count("Possible values:") != 1:
        raise ValueError("Unrecognized resultCode description list")
    current = None
    paragraph_break = False
    ended = False
    for raw in lines[lines.index("Possible values:") + 1:]:
        line = raw.strip()
        if not line:
            paragraph_break = True
            continue
        bullet = re.fullmatch(r"\* \*\*(.+?)\*\*\s+[–-]\s+(.+)", line)
        if bullet:
            code, text = bullet.groups()
            if ended or code not in values or values[code]["description"] is not None:
                raise ValueError(f"Unknown or duplicate resultCode description: {code}")
            current = code
            values[code]["description"] = text
        elif current is not None and not re.match(r"[*#+>|-]|[0-9]+[.)]\s", line):
            if paragraph_break and not raw.startswith(("  ", "\t")):
                ended = True
            if not ended:
                values[current]["description"] += " " + line
        else:
            raise ValueError("Unrecognized resultCode description bullet")
        paragraph_break = False
    if current is None:
        raise ValueError("Empty resultCode description list")
    return values


def field_values(field, schemas):
    """Follow a local alias or single allOf. Reject intersecting or conditional constraints."""
    seen = set()
    description = None
    string_type = False
    while isinstance(field, dict):
        allowed = {"type", "description", "title", "nullable", "readOnly", "writeOnly", "enum", "$ref", "allOf"}
        if (field.keys() - allowed or ("type" in field and field["type"] != "string")
                or field.get("nullable", False) is not False or field.get("writeOnly", False) is not False):
            break
        string_type |= field.get("type") == "string"
        if "description" in field:
            if not isinstance(field["description"], str):
                raise ValueError("Expected a string resultCode description")
            if description is not None and field["description"] != description:
                raise ValueError("Conflicting resultCode descriptions in a referenced schema")
            description = field["description"]
        keys = field.keys() & {"enum", "$ref", "allOf"}
        if keys == {"enum"} and string_type:
            return published_values(field["enum"], description)
        if keys == {"allOf"} and isinstance(field["allOf"], list) and len(field["allOf"]) == 1:
            field = field["allOf"][0]
        elif keys == {"$ref"} and isinstance(field["$ref"], str):
            ref = field["$ref"]
            if not re.fullmatch(r"#/components/schemas/[A-Za-z0-9_.-]+", ref) or ref in seen:
                break
            seen.add(ref)
            field = schemas[ref.rsplit("/", 1)[1]]
        else:
            break
    raise ValueError("Unsupported resultCode schema, reference or string constraint")


def result_codes(raw):
    spec = json.loads(raw)
    if (not re.fullmatch(r"3\.1\.[0-9]+", spec["openapi"]) or spec["info"]["version"] != "72"
            or spec.get("jsonSchemaDialect", "https://spec.openapis.org/oas/3.1/dialect/base")
            != "https://spec.openapis.org/oas/3.1/dialect/base"):
        raise ValueError("Expected the Adyen Checkout v72 OpenAPI 3.1 specification")
    results = []
    for path, name in RESPONSES.items():
        schema = payment_response(spec, path, name)
        if not isinstance(schema, dict):
            raise ValueError(f"Expected an object schema for POST {path}")
        required = schema.get("required", [])
        if (schema.keys() - {"type", "properties", "additionalProperties", "required", "title", "description"}
                or schema.get("type") != "object" or not isinstance(required, list)
                or not all(isinstance(key, str) for key in required) or "resultCode" in required):
            raise ValueError(f"Expected an optional resultCode on the POST {path} response")
        try:
            results.append(field_values(schema["properties"]["resultCode"], spec["components"]["schemas"]))
        except (KeyError, TypeError, ValueError) as error:
            raise ValueError(f"POST {path} resultCode: {error}") from error
    payment, details = results
    if payment != details:
        different = sorted(code for code in payment.keys() | details.keys() if payment.get(code) != details.get(code))
        raise ValueError(f"POST /payments and /payments/details disagree on resultCode: {', '.join(different)}")
    return {"resultCode": payment}


def load_fields(head):
    reviewed = result_codes(read_spec())
    upstream = reviewed if head == REV else result_codes(read_spec(revision=head))
    return reviewed, upstream


def audit(revision=None):
    return audit_profile(NS, REPO, REV, revision, lambda: publisher_revision(REPO), load_fields)


if __name__ == "__main__":
    raise SystemExit(report_cli(audit, "Adyen Checkout v72 resultCode", __doc__))
