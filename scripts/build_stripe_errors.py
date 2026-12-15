"""Generate Stripe v1 API error fields from the pinned contract and public reference."""
import argparse
from catalog_format import catalog_entries
from citation_excerpts import with_excerpts
import csv
import hashlib
import json
from pathlib import Path
import re
from urllib.request import urlopen

from build_stripe import GO, NS, ROOT, citation, source_lines, source_url, typed_constants

SPEC = ("stripe/openapi", "19469236f0bc32ec1db6eb28f95728211ede00f4", "openapi/spec3.json",
        "7cff4cc46d0654101a36a3302f7544640f5f73e4f3cad6f264f0e23c19fa1776")
TYPE = "error.type"
CODE = "error.code"
PATTERN = "[a-z]+(?:_[a-z]+)*"
DIRECTORY = "https://docs.stripe.com/error-codes"
# Reviewed again on 2026-12-14. Stripe reworded action_blocked to send the reader to an account administrator.
DIRECTORY_DIGEST = "30a5d92c9da0da5350d8d4d4aea565d6dfdf45cb62f1135208ef524b97d47639"
TERMINAL = "https://docs.stripe.com/terminal/payments/collect-card-payment?terminal-sdk-platform=server-driven"
EXAMPLES = {"intent_invalid_state": "avoiding-double-charges", "terminal_reader_busy": "reader-busy",
            "terminal_reader_timeout": "reader-timeout", "terminal_reader_offline": "reader-offline"}
TYPES = {
    "api_error": ("processing_error", "processor_error", "merchant", "check_status_first",
                  "Stripe encountered a service error. Check the original request and the affected object before repeating an operation that can move money."),
    "card_error": ("request_error", "gateway_state", "merchant", "inspect_response",
                   "Stripe reported a card problem. Read the specific error code and any decline code to determine what happened."),
    "idempotency_error": ("invalid_request", "gateway_error", "developer", "check_status_first",
                          "This key was reused for a different endpoint or parameters. Confirm the original operation neither succeeded nor remains in progress before sending a corrected request with a new key."),
    "invalid_request_error": ("invalid_request", "gateway_error", "developer", "inspect_response",
                              "Stripe rejected the request as submitted. Use the specific error code and any named parameter to locate the problem."),
}


def direct_schema(schema, kind, keys):
    annotations = {"title", "description", "default", "example", "deprecated", "externalDocs", "readOnly"}
    supported = annotations | {"type", "nullable", "writeOnly"} | keys
    return (isinstance(schema, dict) and schema.get("type") == kind
            and schema.get("nullable", False) is False and schema.get("writeOnly", False) is False
            and all(key in supported or key.startswith("x-") for key in schema))


def error_properties(spec):
    if not re.fullmatch(r"3\.0\.[0-9]+", spec["openapi"]):
        raise ValueError("Expected a Stripe OpenAPI 3.0.x specification")
    schemas = spec["components"]["schemas"]
    path = spec["paths"]["/v1/payment_intents"]
    response = path["post"]["responses"]["default"]
    envelope = schemas["error"]
    fields = schemas["api_errors"]
    object_keys = {"properties", "required", "additionalProperties"}
    if ("$ref" in path or "$ref" in response
            or response["content"]["application/json"]["schema"] != {"$ref": "#/components/schemas/error"}
            or not direct_schema(envelope, "object", object_keys) or not direct_schema(fields, "object", object_keys)
            or envelope["required"] != ["error"]
            or envelope["properties"]["error"] != {"$ref": "#/components/schemas/api_errors"}
            or fields["required"] != ["type"]):
        raise ValueError("Stripe v1 error response binding changed")
    return fields["properties"]


def directory_codes(cache):
    if cache:
        text = (cache / "codes.md").read_text(encoding="utf-8")
    else:
        with urlopen(DIRECTORY + ".md", timeout=30) as response:
            text = response.read().decode("utf-8")
    facts = sorted(re.findall(r"^\| `([a-z0-9_]+)`[ \t]*\|[ \t]*(.*?)[ \t]*\|[ \t]*$", text, re.MULTILINE))
    digest = hashlib.sha256(json.dumps(facts, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    if digest != DIRECTORY_DIGEST:
        raise ValueError("The published Stripe code identifiers or descriptions changed")
    return {code for code, _ in facts}


def general_codes(cache, fields, go):
    if fields["code"]["type"] != "string" or DIRECTORY not in fields["code"]["description"]:
        raise ValueError("Stripe error.code no longer points to the reviewed directory")
    published = directory_codes(cache)
    typed = typed_constants(go, r'ErrorCode\w+\s+ErrorCode\s*=\s*"([a-z0-9_]+)"')
    with (ROOT / "scripts/stripe_errors.tsv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    codes = [row["code"] for row in rows]
    if len(codes) != len(set(codes)) or set(codes) != published:
        raise ValueError("Editorial rows differ from the published Stripe error directory")
    entries = []
    for row in rows:
        code = row["code"]
        sources = [citation(DIRECTORY + "#" + code.replace("_", "-"), code)]
        if code in typed:
            sources.append(citation(f"{source_url(GO)}#L{typed[code]}", code))
        else:
            sources.append(citation(f"{source_url(SPEC)}#L2319-L2323", DIRECTORY))
        if code in EXAMPLES:
            sources.append(citation(f"{TERMINAL}#{EXAMPLES[code]}", code))
        if code in {"incorrect_cvc", "incorrect_number"}:
            sources.append(citation("https://docs.stripe.com/testing#declined-payments", code))
        if code == "lock_timeout":
            sources.append(citation("https://docs.stripe.com/rate-limits#object-lock-timeouts", code))
        entries.append({**NS, "field": CODE, **row, "rules": [], "sources": sources})
    return with_excerpts(entries)


ADVICE_FIELD = "error.advice_code"
ADVICE_URL = "https://docs.stripe.com/declines/card"


def advice_entries():
    # Stripe's advice_code is separate from network_advice_code and the deprecated decline codes.
    rows = [
        ("do_not_try_again", "card_declined", "stop", "unknown",
         "Stop this transaction. Do not use the same card again for it.",
         "you shouldn’t use it again for the same transaction."),
        ("confirm_card_data", "invalid_card", "reverify_card", "reverify",
         "Ask the customer to verify their card information. Check the decline code for the affected detail.",
         "some of the provided information is incorrect."),
        ("try_again_later", "card_declined", "check_status_first", "unknown",
         "Check the payment status and any stop instructions before asking the customer to try again.",
         "Ask the customer to attempt the payment again."),
    ]
    return [{**NS, "field": ADVICE_FIELD, "code": code, "reason": reason, "errorKind": "issuer_decline",
             "audience": "merchant", "cardStatus": card, "baseAction": action, "rules": [],
             "processorText": meaning, "sources": [{"url": ADVICE_URL, "quote": quote, "checkedAt": "2026-12-15"}]}
            for code, reason, action, card, meaning, quote in rows]


def generate(cache):
    fields = error_properties(json.loads("\n".join(source_lines(SPEC, cache))))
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
        if code == "idempotency_error":
            entries[-1]["sources"].append(citation("https://docs.stripe.com/error-low-level#content-errors", "idempotency key"))
    codes = general_codes(cache, fields, go)
    profile = {**NS, "fields": {TYPE: len(types), CODE: len(codes)},
               "codePatterns": {TYPE: PATTERN, CODE: "[a-z][a-z0-9]*(?:_[a-z0-9]+)*"}}
    advice = advice_entries()
    profile["fields"][ADVICE_FIELD] = len(advice)
    profile["codePatterns"][ADVICE_FIELD] = PATTERN
    return {"entries": entries + codes + advice, "processors": [profile]}


def check(catalog, generated):
    expected = generated["processors"][0]
    profiles = [row for row in catalog["processors"] if all(row.get(k) == v for k, v in NS.items())]
    if len(profiles) != 1 or any(profiles[0][key].get(field) != value for key in ("fields", "codePatterns")
                                 for field, value in expected[key].items()):
        raise ValueError("Stripe error field counts or formats differ from the verified build")
    actual = [r for r in catalog_entries(catalog) if r["field"] in expected["fields"] and all(r.get(k) == v for k, v in NS.items())]
    def key(row):
        return row["field"], row["code"]
    if sorted(actual, key=key) != sorted(generated["entries"], key=key):
        raise ValueError("Stripe error entries differ from the verified build")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream-dir", type=Path, help="Directory containing reviewed codes.md, spec3.json and error.go")
    parser.add_argument("--check", action="store_true", help="Compare these fields with the bundled catalog")
    args = parser.parse_args()
    result = generate(args.upstream_dir)
    if args.check:
        check(json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8")), result)
        print(f"Verified {len(result['entries'])} Stripe error assignments.")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
