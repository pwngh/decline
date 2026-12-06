"""Compare a local Authorize.net responseCodes.json with published detail identifiers."""
import argparse
from catalog_format import catalog_entries
from collections import Counter
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DETAIL_FIELDS = {"messages.message[].code", "transactionResponse.errors[].errorCode",
                 "transactionResponse.messages[].code"}
# These are the only non-JSON profile fields counted by the existing coverage audit.
PROFILE_FIELDS = {
    "aim-paypal-express": "responseReasonCode", "merchant-boarding-xml": "messages/message/code",
    "card-present-nvp": "Reason Code", "sim-hosted": "x_response_reason_code",
    "in-person-emv": "Response Reason Code", "adc-relay-v3": "x_response_reason_code",
    "arb-xml-2007-02": "messages/message/code", "accept-js": "messages.message[].code",
}
IDENTIFIER = re.compile(r"(?:[EI][0-9]{5}|[0-9]+)")


def audit(feed, catalog):
    if not isinstance(feed, list) or not feed:
        raise ValueError("expected a nonempty JSON array of response codes")
    identifiers = [row.get("code") if isinstance(row, dict) else None for row in feed]
    if any(not isinstance(code, str) or not IDENTIFIER.fullmatch(code)
           for code in identifiers):
        raise ValueError("an upstream row has a missing or unsupported code identifier")
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("upstream contains duplicate code identifiers")
    rows = [row for row in catalog_entries(catalog) if row["processor"] == "authorize.net" and row["api"] == "json"]
    details = {row["code"] for row in rows if row["field"] in DETAIL_FIELDS}
    reports = {row["code"] for row in rows if row["field"] == "transaction.responseReasonCode"}
    groups = Counter()
    missing = []
    for code in identifiers:
        group = {"I": "informational", "E": "api_error"}.get(code[0], "numeric_detail")
        if code == "I99999":  # The publisher identifies this as a development placeholder.
            disposition = "placeholder"
        elif code in details and code in reports:
            disposition = "both"
        elif code in details:
            disposition = "response_only"
        elif code in reports:
            disposition = "reporting_only"
        else:
            disposition = "unmapped"
            missing.append(code)
        groups[group, disposition] += 1
    return groups, missing


def audit_profiles(feed, catalog, json_gaps):
    production = {row["code"] for row in feed} - {"I99999"}
    matched = {"json": production.difference(json_gaps)}
    for api, field in PROFILE_FIELDS.items():
        matched[api] = {r["code"] for r in catalog_entries(catalog) if r["processor"] == "authorize.net"
                        and r["api"] == api and r["field"] == field and r["code"] in production}
    covered = set().union(*matched.values())
    return matched, covered, [c for c in json_gaps if c not in covered]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("feed", type=Path)
    parser.add_argument("--missing", action="store_true", help="print the remaining identifiers")
    parser.add_argument("--all-profiles", action="store_true", help="Count distinct production identifiers across all verified protocol fields")
    args = parser.parse_args()
    try:
        feed = json.loads(args.feed.read_text(encoding="utf-8-sig"))
        catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
        groups, missing = audit(feed, catalog)
    except (ValueError, OSError) as error:
        parser.exit(1, f"Cannot audit feed: {error}\n")
    dispositions = ("response_only", "reporting_only", "both", "unmapped", "placeholder")
    print("group", *dispositions, sep="\t")
    for group in ("informational", "api_error", "numeric_detail"):
        print(group, *(groups[group, key] for key in dispositions), sep="\t")
    if args.all_profiles:
        matched, covered, missing = audit_profiles(feed, catalog, missing)
        print("api", "production_identifiers", sep="\t")
        for api, codes in matched.items():
            print(api, len(codes), sep="\t")
        print("distinct_covered", len(covered), sep="\t")
        print("distinct_unmapped", len(missing), sep="\t")
    if args.missing:
        print("\n".join(missing))
