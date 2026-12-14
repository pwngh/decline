"""Request every official link on the documentation site and report the ones that no longer resolve."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import sys
from urllib.error import HTTPError
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
AGENT = "decline-docs-link-check (+https://github.com/pwngh/decline)"
# These sites refuse automated requests, which says nothing about the page.
REFUSED = {401, 403, 429}
GONE = {404, 410}


def site_links():
    """List each link with the page that shows it."""
    groups = json.loads((ROOT / "scripts/site_links.json").read_bytes())
    return [{"page": f"{group}/{page}", "label": label, "url": url}
            for group, pages in groups.items() for page, links in pages.items() for label, url in links]


def request(url):
    """Return the final HTTP status, or the reason no response arrived."""
    try:
        with urlopen(Request(url, headers={"User-Agent": AGENT}), timeout=30) as response:
            return response.status
    except HTTPError as error:
        return error.code
    except (OSError, ValueError) as error:
        return str(error)


def classify(outcome):
    """Only a page the publisher reports as missing is a broken link."""
    if isinstance(outcome, int):
        if 200 <= outcome < 300:
            return "ok"
        if outcome in GONE:
            return "broken"
        if outcome in REFUSED:
            return "refused"
    return "unavailable"


def check(link):
    outcome = request(link["url"])
    if classify(outcome) == "unavailable":
        outcome = request(link["url"])
    return {**link, "status": classify(outcome), "detail": str(outcome)[:200]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print the full report as JSON")
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=4) as pool:
        checks = list(pool.map(check, site_links()))
    summary = {status: sum(row["status"] == status for row in checks) for status in ("ok", "refused", "unavailable", "broken")}
    if args.json:
        print(json.dumps({"summary": summary, "checks": checks}, indent=2))
    else:
        for row in checks:
            if row["status"] != "ok":
                print(f"{row['status']}: {row['page']} · {row['label']} · {row['url']} ({row['detail']})")
        print(", ".join(f"{count} {status}" for status, count in summary.items()))
    sys.exit(1 if summary["broken"] else 0)


if __name__ == "__main__":
    main()
