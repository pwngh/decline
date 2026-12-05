"""Check verbatim catalog excerpts against line ranges in commit-pinned GitHub files."""
import argparse
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from http.client import HTTPException, HTTPSConnection
import json
from pathlib import Path
import re

ROOT = Path(__file__).resolve().parents[1]
PINNED = re.compile(
    r"https://github\.com/([\w.-]+/[\w.-]+)/blob/([0-9a-fA-F]{40})/([^?#\s]+)"
    r"#L([0-9]{1,10})(?:-L([0-9]{1,10}))?", re.ASCII)
KEY = ("processor", "api", "field", "code")
STATUSES = ("matched", "outside_anchor", "missing_quote", "invalid_anchor", "unavailable", "unsupported")
MAX_BYTES = 16 * 1024 * 1024


def fetch_document(path):
    """Read the complete raw file from the fixed host, without following redirects."""
    with closing(HTTPSConnection("raw.githubusercontent.com", timeout=15)) as connection:
        connection.request("GET", path, headers={"User-Agent": "decline-citation-audit"})
        with connection.getresponse() as response:
            if response.status != 200:
                raise OSError(f"HTTP {response.status}")
            size = response.length
            if size is not None and size > MAX_BYTES:
                raise OSError("file exceeds 16 MiB limit")
            body = response.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise OSError("file exceeds 16 MiB limit")
            if size is not None and len(body) != size:
                raise OSError("incomplete response")
            return body


def check_document(path, citations, fetch):
    try:
        body = fetch(path)
    except (OSError, HTTPException) as error:
        return [(pair, "unavailable", {"detail": str(error)}) for pair, _, _ in citations]

    if b"\x00" in body:
        return [(pair, "unsupported", {"detail": "binary content"}) for pair, _, _ in citations]
    try:
        source = body.decode("utf-8-sig")
        ascii_only = False
    except UnicodeDecodeError:
        # Legacy source can still carry exact ASCII excerpts. Never guess its encoding.
        source = body.decode("ascii", errors="replace")
        ascii_only = True
    source = source.replace("\r\n", "\n")
    lines = source.split("\n")
    if lines[-1] == "":
        lines.pop()  # A trailing newline does not create another source line.
    results = []
    for pair, first, last in citations:
        quote = pair[1].replace("\r\n", "\n")
        detail = {}
        if ascii_only and not quote.isascii():
            status = "unsupported"
            detail["detail"] = "non-ASCII quote in a file with unknown encoding"
        elif not 1 <= first <= last <= len(lines):
            status = "invalid_anchor"
            detail["lineCount"] = len(lines)
        elif quote in "\n".join(lines[first - 1:last]):
            status = "matched"
        elif (position := source.find(quote)) != -1:
            status = "outside_anchor"
            detail["firstMatchLine"] = source.count("\n", 0, position) + 1
        else:
            status = "missing_quote"
        results.append((pair, status, detail))
    return results


def audit(catalog, fetch=fetch_document):
    references = defaultdict(set)
    occurrences = 0
    for row in catalog["entries"]:
        key = tuple(row[name] for name in KEY)
        for source in row["sources"]:
            references[source["url"], source["quote"]].add(key)
            occurrences += 1

    groups = defaultdict(list)
    counts = Counter(dict.fromkeys(STATUSES, 0))
    for pair in sorted(references):
        match = PINNED.fullmatch(pair[0])
        if match is None:
            counts["unsupported"] += 1
            continue
        repo, commit, path, first, last = match.groups()
        groups[f"/{repo}/{commit}/{path}"].append((pair, int(first), int(last or first)))

    findings = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(check_document, path, citations, fetch) for path, citations in groups.items()]
        for future in futures:
            for pair, status, detail in future.result():
                counts[status] += 1
                if status != "matched":
                    findings.append({"url": pair[0], "quote": pair[1], "status": status, **detail,
                                     "entries": [dict(zip(KEY, key)) for key in sorted(references[pair])]})
    return {
        "dataVersion": catalog["dataVersion"],
        "observedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "summary": {"occurrences": occurrences, "pairs": len(references), "pinnedDocuments": len(groups),
                    "pinnedLinePairs": sum(map(len, groups.values())), "statuses": dict(counts)},
        "findings": findings,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print counts and all findings as JSON")
    args = parser.parse_args()
    report = audit(json.loads((ROOT / "data/catalog.json").read_bytes()))
    if args.json:
        print(json.dumps(report, ensure_ascii=False, indent=2))
    else:
        summary = report["summary"]
        print(f"Catalog {report['dataVersion']} at {report['observedAt']}")
        print(f"{summary['pinnedLinePairs']}/{summary['pairs']} citation pairs in scope, "
              f"{summary['pinnedDocuments']} pinned files, {summary['occurrences']} total citations.")
        for name, total in summary["statuses"].items():
            print(f"{name}\t{total}")
