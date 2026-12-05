"""Compare the Stripe v1 error.type enum in the reviewed and current OpenAPI specifications."""
import hashlib
import json

from build_stripe_errors import NS, SPEC, TYPE, direct_schema, error_properties
from upstream_audit import audit_profile, fetch_spec, publisher_revision, report_cli

REPO, REV, PATH, SHA256 = SPEC


def error_types(data):
    field = error_properties(json.loads(data))["type"]
    values = field["enum"]
    if (not direct_schema(field, "string", {"enum"}) or not isinstance(values, list) or not values
            or not all(isinstance(code, str) and code for code in values)
            or len(values) != len(set(values))):
        raise ValueError("Expected Stripe error.type to enumerate distinct nonempty strings")
    return {TYPE: {code: {} for code in values}}


def load_fields(head):
    source = fetch_spec(REPO, REV, PATH)
    if hashlib.sha256(source).hexdigest() != SHA256:
        raise ValueError("Stripe OpenAPI specification digest differs from the reviewed release")
    reviewed = error_types(source)
    upstream = reviewed if head == REV else error_types(fetch_spec(REPO, head, PATH))
    return reviewed, upstream


def audit(revision=None):
    return audit_profile(NS, REPO, REV, revision, lambda: publisher_revision(REPO), load_fields)


if __name__ == "__main__":
    raise SystemExit(report_cli(audit, "Stripe v1 error.type", __doc__))
