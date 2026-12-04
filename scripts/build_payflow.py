"""Rebuild the Payflow gateway RESULT and TRANSSTATE assignments."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {"processor": "paypal", "api": "payflow-gateway"}
GUIDE = "https://developer.paypal.com/api/nvp-soap/payflow/integration-guide/transaction-responses"
INQUIRIES = "https://developer.paypal.com/api/nvp-soap/payflow/integration-guide/submit-transactions/#submit-inquiry-transactions"
SECTION = "result-values-and-respmsg-text"
HISTORICAL = "https://www.paypalobjects.com/en_US/pdf/WPPPF_Guide.pdf"
HISTORICAL_DIGEST = "131e84f50835de3083f7de528a9e939608041dcae4213eeaf621a5cee4188d99"
STATE_DIGEST = "6d0ddcad97ab3f1f79849b535a2b0d04914090659526a3650dbcc9e3834f62fd"
SDK = "paypal/payflow-gateway"
REV = "7759272f9ee4b1ee53c5a0e691275bfef151b762"
MODEL = "dotNET/PFProSDK/src/PayPal/Payments/DataObjects/TransactionResponse.cs"
MODEL_DIGEST = "cfa2e3b5bf796534f90994b8ba1ef8b895982e55ee46663655d50ba76ddd52b1"
TABLE_DIGEST = "d8c41ec89384ca44be1594ed278bb57f11e6acd2850a340b6b61125dd1e9e5b0"


def read(directory, name, url):
    if directory:
        return (directory / name).read_bytes()
    request = Request(url, headers={"User-Agent": "Decline catalog source verification"})
    with urlopen(request, timeout=25) as response:
        return response.read()


def server_results(markdown):
    start = f"## RESULT values and RESPMSG text [#{SECTION}]"
    end = "### RESULT values for communications errors [#result-values-for-communications-errors]"
    section = markdown.split(start, 1)[1].split(end, 1)[0]
    header, _, *values = [line.strip("|").split("|") for line in section.splitlines() if line.startswith("|")]
    if [cell.strip() for cell in header] != ["RESULT", "RESPMSG and Explanation"]:
        raise ValueError("Review the Payflow gateway RESULT table header")
    codes = {}
    for cell, description in values:
        code = cell.strip().strip("*")
        if not re.fullmatch(r"0|[1-9][0-9]{0,3}", code) or code in codes:
            raise ValueError(f"Review the Payflow gateway RESULT row {cell!r}")
        codes[code] = " ".join(description.split())
    normalized = json.dumps(codes, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    if hashlib.sha256(normalized.encode()).hexdigest() != TABLE_DIGEST:
        raise ValueError("Review changes to PayPal’s gateway RESULT table")
    return codes


def cite(url, quote):
    return {"url": url, "quote": quote, "checkedAt": "2026-12-03"}


def states(guide, directory):
    field, = [line for line in guide.splitlines() if re.match(r"\| `TRANSSTATE`\s*\|", line)]
    if hashlib.sha256(" ".join(field.split()).encode()).hexdigest() != STATE_DIGEST:
        raise ValueError("Review changes to the Payflow TRANSSTATE field")
    codes = set(re.findall(r"- `([0-9]+)` =", field))
    void_example = re.search(r"`TRANSSTATE` will become ([0-9]+)\.", field)
    if not void_example:
        raise ValueError("The Payflow void example has changed")
    codes.add(void_example[1])
    guide_pdf = read(directory, "WPPPF_Guide.pdf", HISTORICAL)
    if hashlib.sha256(guide_pdf).hexdigest() != HISTORICAL_DIGEST:
        raise ValueError("Review the historical Payflow void example in Table A.2")
    codes.add("1006")

    with (ROOT / "scripts/payflow_states.tsv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    if len(rows) != len(codes) or {row["code"] for row in rows} != codes:
        raise ValueError("Payflow editorial rows differ from the reviewed transaction states")
    binding = cite(f"https://github.com/{SDK}/blob/{REV}/{MODEL}#L625-L635", "TRANSSTATE")
    entries = []
    for row in rows:
        code = row["code"]
        if code == "1006":
            sources = [cite(HISTORICAL + "#page=91", code), cite(GUIDE + "/#credit-card-transaction-responses", "over 1000"), binding]
        else:
            sources = [cite(GUIDE + "/#credit-card-transaction-responses", code), binding]
        if code == "1":
            sources.append(cite(INQUIRIES, "ORIGRESULT"))
        entries.append({**SCOPE, "field": "TRANSSTATE", **row, "errorKind": "gateway_state",
                        "audience": "merchant", "cardStatus": "unknown", "rules": [], "sources": sources})
    return entries


def build(directory=None):
    guide = read(directory, "responses.md", GUIDE + ".md").decode()
    codes = server_results(guide)
    message, = [line for line in guide.splitlines() if re.match(r"\| `RESPMSG`\s*\|", line)]
    if any(token not in message for token in ("`RESULT=0`", "`RESPMSG=Verified`", "`RESPMSG=Partial Approval`")):
        raise ValueError("Review the Payflow verification and partial approval field definitions")
    sdk = read(directory, "TransactionResponse.cs", f"https://raw.githubusercontent.com/{SDK}/{REV}/{MODEL}")
    if hashlib.sha256(sdk).hexdigest() != MODEL_DIGEST:
        raise ValueError("The pinned Payflow SDK field definition has changed")
    binding = cite(f"https://github.com/{SDK}/blob/{REV}/{MODEL}#L370-L373", "RESULT")
    with (ROOT / "scripts/payflow_results.tsv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    if len(rows) != len(codes) or {row["code"] for row in rows} != codes.keys():
        raise ValueError("Payflow editorial rows differ from the published gateway result codes")
    entries = []
    for row in rows:
        sources = [cite(f"{GUIDE}/#{SECTION}", row["code"]), binding]
        if row["code"] == "0":
            sources.append(cite(GUIDE + "/#credit-card-transaction-responses", "Partial Approval"))
            sources.append(cite(INQUIRIES, "ORIGRESULT"))
        entries.append({**SCOPE, "field": "RESULT", **row, "audience": "merchant",
                        "cardStatus": "unknown", "rules": [], "sources": sources})
    state_entries = states(guide, directory)
    fields = {"RESULT": len(entries), "TRANSSTATE": len(state_entries)}
    return {"processors": [{**SCOPE, "fields": fields, "codePatterns": dict.fromkeys(fields, "[0-9]{1,4}")}],
            "entries": entries + state_entries}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Read responses.md, TransactionResponse.cs and WPPPF_Guide.pdf from DIRECTORY")
    parser.add_argument("--check", action="store_true", help="Compare generated assignments with the published profile")
    args = parser.parse_args()
    try:
        generated = build(args.upstream)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
            for key, group in generated.items():
                actual = [row for row in catalog[key] if all(row.get(k) == v for k, v in SCOPE.items())]
                if actual != group:
                    raise ValueError(f"The Payflow {key} differ from the reviewed build")
            print(f"Verified {len(generated['entries'])} Payflow gateway assignments.")
        else:
            print(json.dumps(generated, ensure_ascii=False, indent=2))
    except (OSError, ValueError, IndexError) as error:
        parser.exit(1, f"{error}\n")
