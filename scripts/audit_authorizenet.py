"""Compare a local Authorize.net responseCodes.json with published detail identifiers."""
import argparse
from collections import Counter
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
DETAIL_FIELDS = {"messages.message[].code", "transactionResponse.errors[].errorCode",
                 "transactionResponse.messages[].code"}


def audit(feed, catalog):
    if not isinstance(feed, list) or not feed:
        raise ValueError("expected a nonempty JSON array of response codes")
    identifiers = [row.get("code") if isinstance(row, dict) else None for row in feed]
    if any(not isinstance(code, str) or not re.fullmatch(r"(?:[EI][0-9]{5}|[0-9]+)", code)
           for code in identifiers):
        raise ValueError("an upstream row has a missing or unsupported code identifier")
    if len(set(identifiers)) != len(identifiers):
        raise ValueError("upstream contains duplicate code identifiers")
    rows = [row for row in catalog["entries"] if row["processor"] == "authorize.net" and row["api"] == "json"]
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


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("feed", type=Path)
    parser.add_argument("--missing", action="store_true", help="print the remaining identifiers")
    args = parser.parse_args()
    try:
        groups, missing = audit(json.loads(args.feed.read_text(encoding="utf-8-sig")),
                                json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8")))
    except (ValueError, OSError) as error:
        parser.exit(1, f"Cannot audit feed: {error}\n")
    dispositions = ("response_only", "reporting_only", "both", "unmapped", "placeholder")
    print("group", *dispositions, sep="\t")
    for group in ("informational", "api_error", "numeric_detail"):
        print(group, *(groups[group, key] for key in dispositions), sep="\t")
    if args.missing:
        print("\n".join(missing))
