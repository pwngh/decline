"""Compare the static transaction status and gateway rejection reason lists in Braintree's Node SDK."""

from build_braintree import NS, REPO, REV, SDK_PATH, check_digest, sdk_enums
from upstream_audit import audit_profile, fetch_spec, publisher_revision, report_cli


def sdk_fields(data):
    enums = sdk_enums(data.decode("utf-8").splitlines())
    return {field: {code: {} for code in values} for field, values in enums.items()}


def load_fields(head):
    source = fetch_spec(REPO, REV, SDK_PATH)
    check_digest(source, "transaction.js")
    reviewed = sdk_fields(source)
    upstream = reviewed if head == REV else sdk_fields(fetch_spec(REPO, head, SDK_PATH))
    return reviewed, upstream


def audit(revision=None):
    report = audit_profile(NS, REPO, REV, revision, lambda: publisher_revision(REPO), load_fields)
    report["sourceScope"] = "Static Transaction.Status and Transaction.GatewayRejectionReason constants in the Node SDK"
    return report


if __name__ == "__main__":
    raise SystemExit(report_cli(audit, "Braintree Node SDK transaction constants", __doc__))
