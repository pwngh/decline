"""Check cited GitHub lines and row-level evidence in Stripe and Dwolla documentation tables."""
import argparse
from catalog_format import catalog_entries
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from datetime import datetime, timezone
from http.client import HTTPException, HTTPSConnection
from io import StringIO
import json
from pathlib import Path
import re
from urllib.parse import urlsplit

from build_dwolla import FAIL as DWOLLA_GUIDE, SCOPE as DWOLLA_SCOPE
from build_stripe_errors import DIRECTORY
from citation_tables import DwollaReturns, StripeDirectory

ROOT = Path(__file__).resolve().parents[1]
PINNED = re.compile(
    r"https://github\.com/([\w.-]+/[\w.-]+)/blob/([0-9a-fA-F]{40})/([^?#\s]+)"
    r"#L([0-9]{1,10})(?:-L([0-9]{1,10}))?", re.ASCII)
STRIPE_ANCHOR = re.compile(re.escape(DIRECTORY) + r"#[a-z0-9]+(?:-[a-z0-9]+)*", re.ASCII)
KEY = ("processor", "api", "field", "code")
STATUSES = ("matched", "outside_anchor", "missing_quote", "invalid_anchor", "unavailable", "unsupported")
MAX_BYTES = 16 * 1024 * 1024


def fetch_bytes(host, path, media_type=None):
    """Read a complete response from a known host without following redirects."""
    headers = {"User-Agent": "decline-citation-audit"}
    if media_type:
        headers["Accept"] = media_type
    with closing(HTTPSConnection(host, timeout=15)) as connection:
        connection.request("GET", path, headers=headers)
        with connection.getresponse() as response:
            if response.status != 200:
                raise OSError(f"HTTP {response.status}")
            if media_type and response.headers.get_content_type() != media_type:
                raise ValueError(f"expected {media_type}, received {response.headers.get_content_type()}")
            size = response.length
            if size is not None and size > MAX_BYTES:
                raise OSError("file exceeds 16 MiB limit")
            body = response.read(MAX_BYTES + 1)
            if len(body) > MAX_BYTES:
                raise OSError("file exceeds 16 MiB limit")
            if size is not None and len(body) != size:
                raise OSError("incomplete response")
            return body


def fetch_document(path):
    return fetch_bytes("raw.githubusercontent.com", path)


def fetch_stripe_directory():
    url = urlsplit(DIRECTORY)
    return fetch_bytes(url.hostname, url.path, "text/html")


def fetch_dwolla_guide():
    url = urlsplit(DWOLLA_GUIDE)
    return fetch_bytes(url.hostname, url.path, "text/html")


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
    lines = StringIO(source).readlines()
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
        elif quote in "".join(lines[first - 1:last]):
            status = "matched"
        elif (position := source.find(quote)) != -1:
            status = "outside_anchor"
            detail["firstMatchLine"] = source.count("\n", 0, position) + 1
        else:
            status = "missing_quote"
        results.append((pair, status, detail))
    return results


def check_description(descriptions, locations, anchor, quote, references):
    """A section can list several codes. Require the excerpt in every cited code's own row."""
    excerpt = " ".join(quote.split())
    if not excerpt:
        return "missing_quote", {}
    pattern = re.compile(r"(?<!\w)" + re.escape(excerpt) + r"(?!\w)")
    for code in sorted({key[3] for key in references}):
        if len(locations[code]) > 1:
            return "invalid_anchor", {"detail": "code occurs in multiple rows", "code": code}
        if not locations[code]:
            return "missing_quote", {"detail": "missing identifier row", "code": code}
        if anchor not in locations[code]:
            return "outside_anchor", {"matchingAnchors": locations[code], "code": code}
        body = descriptions.get((anchor, code))
        if body is None:
            return "unsupported", {"detail": "hidden or nested description content", "code": code}
        if not pattern.search(body):
            elsewhere = [{"anchor": section, "code": other} for (section, other), text in descriptions.items()
                         if pattern.search(text)]
            if elsewhere:
                return "outside_anchor", {"matchingRows": elsewhere, "code": code}
            return "missing_quote", {"code": code}
    return "matched", {}


def check_directory(pairs, fetch, parser_type, references):
    try:
        parser = parser_type()
        parser.feed(fetch().decode("utf-8-sig"))
        parser.close()
        cells = parser.identifiers()
    except (OSError, HTTPException) as error:
        return [(pair, "unavailable", {"detail": str(error)}) for pair in pairs]
    except ValueError as error:
        return [(pair, "unsupported", {"detail": str(error)}) for pair in pairs]

    locations = defaultdict(list)
    for anchor, values in cells.items():
        if parser.ids[anchor] == 1:
            for value in values:
                locations[value].append(anchor)
    results = []
    for pair in pairs:
        anchor = pair[0].partition("#")[2]
        quote = pair[1]
        detail = {}
        if not anchor:
            status = "invalid_anchor"
        elif parser.ids[anchor] > 1:
            status = "invalid_anchor"
            detail["detail"] = "duplicate HTML id"
        elif parser_type is DwollaReturns and len(locations[quote]) > 1:
            status = "invalid_anchor"
            detail["detail"] = "return code appears in multiple table rows"
        elif quote in cells.get(anchor, ()):
            status = "matched"
        elif locations.get(quote):
            status = "outside_anchor"
            detail["matchingAnchors"] = locations[quote]
        elif parser_type is DwollaReturns and parser.ids[anchor] and anchor in parser.sections and anchor not in cells:
            status = "unsupported"
            detail["detail"] = "no recognized return-code table under the cited section"
        elif anchor not in cells:
            status = "invalid_anchor"
        elif any(c.isspace() for c in quote):
            status, detail = check_description(parser.descriptions, locations, anchor, quote, references[pair])
        else:
            status = "missing_quote"
        results.append((pair, status, detail))
    return results


def audit_status(summary):
    """Distinguish contradicted evidence from checks that could not be completed."""
    counts = summary["statuses"]
    if counts["missing_quote"] or counts["invalid_anchor"] or counts["outside_anchor"]:
        return "contradicted"
    if counts["unavailable"]:
        return "unavailable"
    if summary["stripeUnsupportedPairs"] or summary["dwollaUnsupportedPairs"]:
        return "unsupported"
    if not (summary["pinnedLinePairs"] and summary["stripeAnchorPairs"] and summary["dwollaAnchorPairs"]):
        return "incomplete"
    return "passed"


def audit(catalog, fetch=fetch_document, stripe_fetch=fetch_stripe_directory, dwolla_fetch=fetch_dwolla_guide):
    references = defaultdict(set)
    occurrences = 0
    for row in catalog_entries(catalog):
        key = tuple(row[name] for name in KEY)
        for source in row["sources"]:
            references[source["url"], source["quote"]].add(key)
            occurrences += 1

    groups = defaultdict(list)
    stripe_pairs = []
    dwolla_pairs = []
    counts = Counter(dict.fromkeys(STATUSES, 0))
    for pair in sorted(references):
        match = PINNED.fullmatch(pair[0])
        if match is None:
            if STRIPE_ANCHOR.fullmatch(pair[0]):
                stripe_pairs.append(pair)
            elif pair[0].partition("#")[0] == DWOLLA_GUIDE and any(
                    key[:3] == (DWOLLA_SCOPE["processor"], DWOLLA_SCOPE["api"], "code") for key in references[pair]):
                dwolla_pairs.append(pair)
            else:
                counts["unsupported"] += 1
            continue
        repo, commit, path, first, last = match.groups()
        groups[f"/{repo.lower()}/{commit.lower()}/{path}"].append((pair, int(first), int(last or first)))

    findings = []
    with ThreadPoolExecutor(max_workers=4) as pool:
        futures = [pool.submit(check_document, path, citations, fetch) for path, citations in groups.items()]
        if stripe_pairs:
            futures.append(pool.submit(check_directory, stripe_pairs, stripe_fetch, StripeDirectory, references))
        if dwolla_pairs:
            futures.append(pool.submit(check_directory, dwolla_pairs, dwolla_fetch, DwollaReturns, references))
        for future in futures:
            for pair, status, detail in future.result():
                counts[status] += 1
                if status != "matched":
                    findings.append({"url": pair[0], "quote": pair[1], "status": status, **detail,
                                     "entries": [dict(zip(KEY, key)) for key in sorted(references[pair])]})
    pinned_pairs = sum(map(len, groups.values()))
    unsupported = {(item["url"], item["quote"]) for item in findings if item["status"] == "unsupported"}
    summary = {
        "occurrences": occurrences, "pairs": len(references), "pinnedDocuments": len(groups),
        "pinnedLinePairs": pinned_pairs, "stripeAnchorPairs": len(stripe_pairs),
        "stripeUnsupportedPairs": len(unsupported.intersection(stripe_pairs)),
        "dwollaAnchorPairs": len(dwolla_pairs), "dwollaUnsupportedPairs": len(unsupported.intersection(dwolla_pairs)),
        "inScopePairs": pinned_pairs + len(stripe_pairs) + len(dwolla_pairs), "statuses": dict(counts),
    }
    return {
        "dataVersion": catalog["dataVersion"],
        "observedAt": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "status": audit_status(summary),
        "summary": summary,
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
        print(f"Catalog {report['dataVersion']} at {report['observedAt']} · {report['status']}")
        print(f"{summary['inScopePairs']}/{summary['pairs']} citation pairs in scope, {summary['occurrences']} total citations.")
        print(f"{summary['pinnedLinePairs']} GitHub line pairs in {summary['pinnedDocuments']} pinned files, "
              f"{summary['stripeAnchorPairs']} Stripe error-code and {summary['dwollaAnchorPairs']} Dwolla return-code pairs.")
        for name, total in summary["statuses"].items():
            print(f"{name}\t{total}")
