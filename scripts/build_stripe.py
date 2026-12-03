"""Generate Stripe card and local payment decline codes from reviewed sources."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
REVIEW = "2026-12-03"
NS = {"processor": "stripe", "api": "v1"}
FIELD = "error.decline_code"
CARD_DOCS = "https://docs.stripe.com/declines/codes#card-decline-codes"
LOCAL_DOCS = "https://docs.stripe.com/declines/codes#lpm-decline-codes"
SHARED_CODES = {"currency_not_supported", "duplicate_transaction", "expired_card",
                "insufficient_funds", "invalid_amount", "processing_error"}
GO = ("stripe/stripe-go", "72538799401181ad4fee5fc98d2f198faa4acd1e", "error.go",
      "d4eb11a457cfefc69a340cdac433cbcbf83be4f65b73ee77019e9981d5d2d084")
CS = ("soenneker/soenneker.stripe.enums.declinecodes", "ebfa89445fe250104cfb0f0553f1cfd195a9a709",
      "src/Soenneker.Stripe.Enums.DeclineCodes/StripeDeclineCode.cs",
      "55b75f44f12fdaef0af623e1fa95b4a059e47c746ff799a11031a908272e7e48")
FIXTURE = ("https://github.com/productdevbook/kasapay/blob/0f0005a6c615ee4990088807f8629d746c115e19"
           "/crates/kasapay-stripe/tests/saved.rs#L440-L445")
CARD_SUPPLEMENT = {"authentication_not_handled", "incorrect_address", "mobile_device_authentication_required"}


def source_lines(ref, cache):
    repo, rev, path, digest = ref
    if cache:
        content = (cache / Path(path).name).read_bytes()
    else:
        with urlopen(f"https://raw.githubusercontent.com/{repo}/{rev}/{path}", timeout=20) as source:
            content = source.read()
    if hashlib.sha256(content).hexdigest() != digest:
        raise ValueError(f"The reviewed source digest does not match {repo}/{path}")
    return content.decode("utf-8-sig").splitlines()


def typed_constants(lines, pattern):
    result = {}
    for i, line in enumerate(lines, start=1):
        match = re.fullmatch(pattern, line.strip())
        if match:
            if match[1] in result:
                raise ValueError(f"Duplicate decline code on line {i}")
            result[match[1]] = i
    return result


def citation(url, quote):
    return {"url": url, "quote": quote, "checkedAt": REVIEW}


def source_url(ref):
    repo, rev, path, _ = ref
    return f"https://github.com/{repo}/blob/{rev}/{path}"


def generate(cache):
    go = source_lines(GO, cache)
    if 'DeclineCode DeclineCode `json:"decline_code,omitempty"`' not in {line.strip() for line in go}:
        raise ValueError("SDK field binding changed")
    if 'Error *Error `json:"error,omitempty"`' not in {line.strip() for line in go}:
        raise ValueError("SDK error envelope changed")
    primary = typed_constants(go, r'DeclineCode\w+\s+DeclineCode\s*=\s*"([a-z_]+)"')
    additions = typed_constants(source_lines(CS, cache),
        r'public static readonly StripeDeclineCode \w+ = new\("([a-z_]+)"\);')
    card_codes = primary.keys() | CARD_SUPPLEMENT
    if len(primary) != 47 or len(card_codes) != 50 or len(additions) != 63 or not card_codes <= additions.keys():
        raise ValueError("Reviewed typed inventory changed")
    local_codes = (additions.keys() - card_codes) | SHARED_CODES
    with (ROOT / "scripts/stripe_declines.tsv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    if sorted(row["code"] for row in rows) != sorted(card_codes | local_codes):
        raise ValueError("Merchant explanations differ from the reviewed inventory")
    entries = []
    for row in sorted(rows, key=lambda item: item["code"]):
        code = row["code"]
        ref, line = (GO, primary[code]) if code in primary else (CS, additions[code])
        sources = [citation(f"{source_url(ref)}#L{line}", code)]
        if code in card_codes:
            sources.append(citation(CARD_DOCS, code))
        if code == "authentication_not_handled":
            sources.append(citation(FIXTURE, code))
            sources.append(citation("https://docs.stripe.com/payments/without-card-authentication#payment-intents-api-response", code))
        if code in local_codes:
            sources.append(citation(LOCAL_DOCS, code))
        entries.append({**NS, "field": FIELD, "code": code, "processorText": row["processorText"],
                        "reason": row["reason"], "errorKind": row["errorKind"], "audience": row["audience"],
                        "cardStatus": row["cardStatus"], "baseAction": row["baseAction"],
                        "rules": [], "sources": sources})
    return {"processors": [{**NS, "fields": {FIELD: len(entries)},
                            "codePatterns": {FIELD: "[a-z]+(?:_[a-z]+)*"}}], "entries": entries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Directory with pinned error.go and StripeDeclineCode.cs")
    parser.add_argument("--check", action="store_true", help="Compare this field with data/catalog.json")
    args = parser.parse_args()
    generated = generate(args.upstream)
    if not args.check:
        sys.stdout.write(json.dumps(generated, indent=2, ensure_ascii=False) + "\n")
        return
    catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
    namespaces = [scope for scope in catalog["processors"] if all(scope.get(k) == v for k, v in NS.items())]
    target = generated["processors"][0]
    if len(namespaces) != 1 or any(namespaces[0].get(k, {}).get(FIELD) != target[k][FIELD]
                                   for k in ("fields", "codePatterns")):
        sys.exit("Stripe namespace metadata differs from the pinned build.")
    entries = sorted((row for row in catalog["entries"] if row["field"] == FIELD
                      and all(row.get(k) == v for k, v in NS.items())), key=lambda row: row["code"])
    if entries != generated["entries"]:
        sys.exit("Stripe decline codes differ from the pinned build.")
    print(f"Verified {len(entries)} Stripe decline codes.")


if __name__ == "__main__":
    main()
