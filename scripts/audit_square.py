"""Report changes to Square v2 error enums since the catalog's reviewed upstream revision."""
import argparse
from datetime import datetime, timezone
from http.client import HTTPException
import json
import re
from urllib.request import Request, urlopen

from build_square import NS, REPO, REV, ROOT, error_enums, fetch_source, read_source


def current_revision():
    url = f"https://api.github.com/repos/{REPO}/commits/HEAD"
    request = Request(url, headers={"Accept": "application/vnd.github.sha", "User-Agent": "decline-audit"})
    with urlopen(request, timeout=20) as response:
        revision = response.read(128).decode("ascii").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("GitHub did not return a full Square commit ID")
    return revision


def compare(reviewed, upstream, catalog):
    fields = {}
    for field, before in reviewed.items():
        after = upstream[field]
        mapped = {row["code"] for row in catalog["entries"]
                  if row["processor"] == NS["processor"] and row["api"] == NS["api"] and row["field"] == field}
        changed = []
        for code in sorted(before.keys() & after.keys()):
            if before[code] != after[code]:
                delta = {key: {"before": value, "after": after[code][key]}
                         for key, value in before[code].items() if value != after[code][key]}
                changed.append({"code": code, "changes": delta})
        fields[field] = {
            "reviewedCount": len(before), "upstreamCount": len(after), "catalogCount": len(mapped),
            "mappedUpstreamCount": len(mapped.intersection(after)),
            "added": [{"code": code, **after[code]} for code in sorted(after.keys() - before.keys())],
            "removed": [{"code": code, **before[code]} for code in sorted(before.keys() - after.keys())],
            "changed": changed,
        }
    return fields


def audit(revision=None):
    report = {**NS, "source": f"https://github.com/{REPO}", "reviewedRevision": REV, "status": "incomplete"}
    try:
        head = revision or current_revision()
        if not re.fullmatch(r"[0-9a-f]{40}", head):
            raise ValueError("Expected a full lowercase 40-character Square commit ID")
        report["upstreamRevision"] = head
        catalog = json.loads((ROOT / "data/catalog.json").read_bytes())
        report["dataVersion"] = catalog["dataVersion"]
        reviewed = error_enums(json.loads(read_source(None)))
        upstream = reviewed if head == REV else error_enums(json.loads(fetch_source(head)))
        fields = compare(reviewed, upstream, catalog)
        report["fields"] = fields
        report["status"] = "changed" if any(f[k] for f in fields.values()
                                            for k in ("added", "removed", "changed")) else "unchanged"
    except (OSError, HTTPException, ValueError, KeyError, TypeError) as error:
        report["error"] = str(error)
    report["observedAt"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="Print the machine-readable report")
    parser.add_argument("--revision", help="Replay an exact Square commit (default: publisher HEAD)")
    args = parser.parse_args()
    report = audit(args.revision)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"Square v2: {report['status']} at {report['observedAt']}")
        print(f"Reviewed {REV}; upstream {report.get('upstreamRevision', 'unavailable')}")
        for field, result in report.get("fields", {}).items():
            print(f"{field}: {result['mappedUpstreamCount']}/{result['upstreamCount']} mapped, "
                  f"{len(result['added'])} added, {len(result['removed'])} removed, {len(result['changed'])} changed")
        if "error" in report:
            print(report["error"])
    return int(report["status"] == "incomplete")


if __name__ == "__main__":
    raise SystemExit(main())
