"""Report changes to Square v2 error enums since the catalog's reviewed upstream revision."""
import json

from build_square import NS, REPO, REV, error_enums, fetch_source, read_source
from upstream_audit import audit_profile, compare_fields, publisher_revision, report_cli


def current_revision():
    return publisher_revision(REPO)


def compare(reviewed, upstream, catalog):
    return compare_fields(NS, reviewed, upstream, catalog)


def load_fields(head):
    reviewed = error_enums(json.loads(read_source(None)))
    upstream = reviewed if head == REV else error_enums(json.loads(fetch_source(head)))
    return reviewed, upstream


def audit(revision=None):
    return audit_profile(NS, REPO, REV, revision, current_revision, load_fields)


def main():
    return report_cli(audit, "Square v2", __doc__)


if __name__ == "__main__":
    raise SystemExit(main())
