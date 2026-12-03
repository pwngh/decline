"""Generate Stripe v1 API error fields from the pinned contract and public reference."""
import argparse
import json
from pathlib import Path

from build_stripe import GO, NS, ROOT, citation, source_lines, source_url, typed_constants

SPEC = ("stripe/openapi", "19469236f0bc32ec1db6eb28f95728211ede00f4", "openapi/spec3.json",
        "7cff4cc46d0654101a36a3302f7544640f5f73e4f3cad6f264f0e23c19fa1776")
TYPE = "error.type"
CODE = "error.code"
PATTERN = "[a-z]+(?:_[a-z]+)*"
DIRECTORY = "https://docs.stripe.com/error-codes"
TYPES = {
    "api_error": ("processing_error", "processor_error", "merchant", "check_status_first",
                  "Stripe encountered a service error. Check the original request and the affected object before repeating an operation that can move money."),
    "card_error": ("request_error", "gateway_state", "merchant", "inspect_response",
                   "Stripe reported a card problem. Read the specific error code and any decline code to determine what happened."),
    "idempotency_error": ("invalid_request", "gateway_error", "developer", "fix_request",
                          "An existing idempotency key was sent with a different endpoint or different parameters. Compare the two requests and check the original result."),
    "invalid_request_error": ("invalid_request", "gateway_error", "developer", "inspect_response",
                              "Stripe rejected the request as submitted. Use the specific error code and any named parameter to locate the problem."),
}


def verified_contract(cache):
    spec = json.loads("\n".join(source_lines(SPEC, cache)))
    schemas = spec["components"]["schemas"]
    response = spec["paths"]["/v1/payment_intents"]["post"]["responses"]["default"]
    envelope = schemas["error"]
    fields = schemas["api_errors"]
    if (response["content"]["application/json"]["schema"] != {"$ref": "#/components/schemas/error"}
            or envelope["required"] != ["error"]
            or envelope["properties"]["error"] != {"$ref": "#/components/schemas/api_errors"}
            or fields["required"] != ["type"]):
        raise ValueError("Stripe v1 error response binding changed")
    return fields["properties"]


def generate(cache):
    fields = verified_contract(cache)
    go = source_lines(GO, cache)
    types = fields["type"]["enum"]
    typed = typed_constants(go, r'ErrorType\w+\s+ErrorType\s*=\s*"([a-z0-9_]+)"')
    if set(types) != TYPES.keys() or not TYPES.keys() <= typed.keys():
        raise ValueError("Stripe v1 error types changed")
    entries = []
    for code in types:
        reason, kind, audience, action, meaning = TYPES[code]
        entries.append({**NS, "field": TYPE, "code": code, "reason": reason, "errorKind": kind, "audience": audience,
                        "cardStatus": "unknown", "baseAction": action, "processorText": meaning, "rules": [],
                        "sources": [citation(f"{source_url(SPEC)}#L2390-L2395", code),
                                    citation(f"{source_url(GO)}#L{typed[code]}", code),
                                    citation("https://docs.stripe.com/api/errors", code)]})
    return {"entries": entries, "processors": [{**NS, "fields": {TYPE: len(types)}, "codePatterns": {TYPE: PATTERN}}]}


def check(catalog, generated):
    expected = generated["processors"][0]
    profiles = [row for row in catalog["processors"] if all(row.get(k) == v for k, v in NS.items())]
    if len(profiles) != 1 or any(profiles[0][key].get(field) != value for key in ("fields", "codePatterns")
                                 for field, value in expected[key].items()):
        raise ValueError("Stripe error field counts or formats differ from the verified build")
    actual = [r for r in catalog["entries"] if r["field"] in expected["fields"] and all(r.get(k) == v for k, v in NS.items())]
    def key(row):
        return row["field"], row["code"]
    if sorted(actual, key=key) != sorted(generated["entries"], key=key):
        raise ValueError("Stripe error entries differ from the verified build")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream-dir", type=Path, help="Directory containing reviewed spec3.json and error.go")
    parser.add_argument("--check", action="store_true", help="Compare these fields with the bundled catalog")
    args = parser.parse_args()
    result = generate(args.upstream_dir)
    if args.check:
        check(json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8")), result)
        print(f"Verified {len(result['entries'])} Stripe error assignments.")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
