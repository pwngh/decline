"""Compare field-qualified enumerations from reviewed and current publisher specifications."""
import argparse
from catalog_format import catalog_entries
from datetime import datetime, timezone
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
from urllib.error import HTTPError
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

ROOT = Path(__file__).resolve().parents[1]


class GitHubApiRedirects(HTTPRedirectHandler):
    """Follow a renamed repository on the API host. A redirect elsewhere would receive the token."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        target = urlsplit(newurl)
        if (target.scheme, target.netloc) != ("https", "api.github.com"):
            raise HTTPError(newurl, code, "GitHub redirected the revision request to another host", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def publisher_revision(repo):
    """Resolve the publisher's HEAD. Anonymous requests share a per-address limit on hosted runners."""
    url = f"https://api.github.com/repos/{repo}/commits/HEAD"
    headers = {"Accept": "application/vnd.github.sha", "User-Agent": "decline-audit"}
    token = os.environ.get("GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if token:
        headers["Authorization"] = f"Bearer {token}"
    with build_opener(GitHubApiRedirects).open(Request(url, headers=headers), timeout=20) as response:
        revision = response.read(128).decode("ascii").strip()
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError(f"GitHub did not return a full commit ID for {repo}")
    return revision


def fetch_spec(repo, revision, path):
    limit = 16 * 1024 * 1024
    with urlopen(f"https://raw.githubusercontent.com/{repo}/{revision}/{path}", timeout=30) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"{repo}/{path} exceeds the audit size limit")
    return data


def compare_fields(scope, reviewed, upstream, catalog):
    fields = {}
    for field, before in reviewed.items():
        after = upstream[field]
        mapped = {row["code"] for row in catalog_entries(catalog)
                  if row["processor"] == scope["processor"] and row["api"] == scope["api"] and row["field"] == field}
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


def audit_profile(scope, repo, baseline, revision, resolve_head, load_fields):
    report = {**scope, "source": f"https://github.com/{repo}", "reviewedRevision": baseline, "status": "incomplete"}
    try:
        head = resolve_head() if revision is None else revision
        if not re.fullmatch(r"[0-9a-f]{40}", head):
            raise ValueError("Expected a full lowercase 40-character commit ID")
        report["upstreamRevision"] = head
        catalog = json.loads((ROOT / "data/catalog.json").read_bytes())
        report["dataVersion"] = catalog["dataVersion"]
        reviewed, upstream = load_fields(head)
        fields = compare_fields(scope, reviewed, upstream, catalog)
        report["fields"] = fields
        report["status"] = "changed" if any(f[k] for f in fields.values()
                                            for k in ("added", "removed", "changed")) else "unchanged"
    except (OSError, HTTPException, ValueError, KeyError, TypeError, RecursionError) as error:
        report["error"] = str(error)
    report["observedAt"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    return report


def report_cli(audit, label, description):
    parser = argparse.ArgumentParser(description=description)
    parser.add_argument("--json", action="store_true", help="Print the machine-readable report")
    parser.add_argument("--revision", help="Replay an exact source commit (default: publisher HEAD)")
    args = parser.parse_args()
    report = audit(args.revision)
    if args.json:
        print(json.dumps(report, indent=2, ensure_ascii=False))
    else:
        print(f"{label}: {report['status']} at {report['observedAt']}")
        print(f"Reviewed {report['reviewedRevision']}; upstream {report.get('upstreamRevision', 'unavailable')}")
        for field, result in report.get("fields", {}).items():
            print(f"{field}: {result['mappedUpstreamCount']}/{result['upstreamCount']} mapped, "
                  f"{len(result['added'])} added, {len(result['removed'])} removed, {len(result['changed'])} changed")
        if "error" in report:
            print(report["error"])
    return int(report["status"] == "incomplete")
