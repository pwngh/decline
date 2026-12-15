"""Rebuild the PayPal Classic NVP GetTransactionDetails inquiry fields."""
import argparse
from catalog_format import catalog_collection
from citation_excerpts import with_excerpts
import csv
import hashlib
from html import unescape
import json
from pathlib import Path
import re
from urllib.parse import parse_qsl
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {"processor": "paypal", "api": "nvp-get-transaction-details"}
DOCS = "https://developer.paypal.com/api/nvp-soap/"
NVP = DOCS + "get-transaction-details-nvp"
SOAP = DOCS + "get-transaction-details-soap"
COMMON = DOCS + "NVPAPIOverview"
GIST = "https://gist.github.com/xcommerce-gists/3814391/082cafdc66c257671c9af3e194709d10f0e282e7#file-gettransactiondetails"
SO_ANSWER = "https://stackoverflow.com/a/27436975"
SO_QUESTION = "https://stackoverflow.com/q/49298062"
STACK_API = "https://api.stackexchange.com/2.3/"
INPUTS = {
    "get-transaction-details-nvp.md": NVP + ".md",
    "get-transaction-details-soap.md": SOAP + ".md",
    "NVPAPIOverview.md": COMMON + ".md",
    "GetTransactionDetails.txt": "https://gist.githubusercontent.com/xcommerce-gists/3814391/raw/19886533126d423152774d4ae2a7396bbc2b58fb/GetTransactionDetails",
    "27436975.json": STACK_API + "answers/27436975?site=stackoverflow&filter=withbody",
    "49298062.json": STACK_API + "questions/49298062?site=stackoverflow&filter=withbody",
}
PATTERNS = {
    "ACK": "[A-Za-z]+",
    "PAYMENTSTATUS": "[A-Za-z]+(?:-[A-Za-z]+)*",
    "PENDINGREASON": "[A-Za-z]+(?:-[A-Za-z]+)*",
    "REASONCODE": "[A-Za-z]+(?:_[A-Za-z]+)*",
}
# SHA-256 of each reviewed field definition (Markdown table cell, trimmed).
TABLES = {
    "PAYMENTSTATUS": ("PaymentStatus", "0a8e4ed2ba55c3dbd5d3f389d0916bda56aecb5031025f527f13a1ee390c6102",
                      "41cad50864be6677886ca682332b58c79db491c8fbf7695b81c0a83fb86dece9"),
    "PENDINGREASON": ("PendingReason", "d7e26545a21a415a3e1c6a8e1f39734b837bd2acb19fb445b45ad8f7497b4017",
                      "fd185d7688e3d0a8fce32b4e3a93558a55b1fccf37f9ab6404879194247c0ae2"),
    "REASONCODE": ("ReasonCode", "48ffabcb0fee463af9087a114290662bc6d6132f5b87b6f08a4925287337f5b0",
                   "2fbc23671c2305f82054381aa50599dbfd8355e8f2cdbe22402413500bff9141"),
}


def read_source(directory, filename):
    if directory is not None:
        return (directory / filename).read_text(encoding="utf-8")
    request = Request(INPUTS[filename], headers={"User-Agent": "Decline catalog source verification"})
    with urlopen(request, timeout=30) as response:
        return response.read().decode("utf-8")


def cite(url, quote):
    return {"url": url, "checkedAt": "2026-12-03", "quote": quote}


def table_values(section, field, digest):
    cells = [line.split("|")[2].strip() for line in section.splitlines()
             if line.startswith(f"| `{field}`")]
    if field in {"PENDINGREASON", "PendingReason"}:
        # PayPal serves both spellings in the intl reason. Keep the reviewed digest for the dotted form.
        cells = [cell.replace("hold a non-US account", "hold a non-U.S. account", 1) for cell in cells]
    if len(cells) != 1 or hashlib.sha256(cells[0].encode()).hexdigest() != digest:
        raise ValueError(f"The reviewed definition of {field} has changed")
    codes = re.findall(r"`([A-Za-z_-]+)`\s+[—-]", cells[0])
    if not codes or len(set(codes)) != len(codes):
        raise ValueError(f"Invalid value list for {field}")
    return codes


def documented_evidence(directory):
    docs = read_source(directory, "get-transaction-details-nvp.md")
    if not re.search(r"\| `METHOD`\s*\| Must be `GetTransactionDetails`", docs):
        raise ValueError("Expected the GetTransactionDetails NVP operation")
    nvp_fields = docs.split("### Payment information fields [#payment-information-fields]\n")[1].split("\n### ")[0]
    soap = read_source(directory, "get-transaction-details-soap.md")
    soap_fields = soap.split("### PaymentInfoType fields [#paymentinfotype-fields]\n")[1].split("\n### ")[0]
    common = read_source(directory, "NVPAPIOverview.md")
    ack_section = common.split("### Common response fields [#common-response-fields]\n")[1].split("\n### ")[0]
    ack_values = table_values(ack_section, "ACK", "53a1817185e45861a3091c00697113d7e89a66e3070518ef7b95e06d8c306520")
    evidence = {("ACK", code): [cite(COMMON + "#common-response-fields", code),
                                cite(NVP + "/#gettransactiondetails-request-fields", "GetTransactionDetails")]
                for code in ack_values}
    for field, (soap_field, nvp_digest, soap_digest) in TABLES.items():
        codes = table_values(nvp_fields, field, nvp_digest)
        if codes != table_values(soap_fields, soap_field, soap_digest):
            raise ValueError(f"The NVP and SOAP operation tables differ for {field}")
        for code in codes:
            evidence[field, code] = [cite(NVP + "/#payment-information-fields", code),
                                     cite(SOAP + "/#paymentinfotype-fields", code)]
    return evidence


def contribution(directory, filename, key, value):
    item, = json.loads(read_source(directory, filename))["items"]
    if item[key] != value:
        raise ValueError(f"Unexpected Stack Overflow contribution in {filename}")
    return unescape(item["body"])


def wire_evidence(directory):
    example = read_source(directory, "GetTransactionDetails.txt")
    request, response = example.split("\nResponse")
    if "&METHOD=GetTransactionDetails" not in request or "&VERSION=94" not in request:
        raise ValueError("Expected the version 94 sandbox inquiry")
    encoded = response.split("--------", 1)[1].strip().replace("\n", "")
    completed = dict(parse_qsl(encoded))
    log = contribution(directory, "27436975.json", "answer_id", 27436975)
    request, response = log.split("[response] => Array")
    if "[METHOD] => GetTransactionDetails" not in request or "[VERSION] => 72.0" not in request:
        raise ValueError("Expected the version 72.0 sandbox inquiry")
    pending = dict(re.findall(r"\[(\w+)\] => ([^\s<]+)", response))
    log = contribution(directory, "49298062.json", "question_id", 49298062)
    request, response = log.split("#Parsed response:")
    if "METHOD: 'GetTransactionDetails'" not in request or "VERSION: 204" not in request:
        raise ValueError("Expected the version 204 sandbox inquiry")
    failure = dict(re.findall(r'"(\w+)"=>"([^"]*)"', response))
    fixtures = [(GIST, completed, ["Success", "Completed", "None", "None"]),
                (SO_ANSWER, pending, ["Success", "Pending", "multicurrency", "None"]),
                (SO_QUESTION, failure, ["Failure", None, "None", "None"])]
    evidence = {}
    for url, actual, expected in fixtures:
        if [actual.get(field) for field in PATTERNS] != expected:
            raise ValueError(f"Reviewed GetTransactionDetails values changed at {url}")
        for field, value in zip(PATTERNS, expected):
            if value is not None:
                evidence.setdefault((field, value), []).append(cite(url, value))
    return evidence


def build(directory):
    evidence = documented_evidence(directory)
    for key, citations in wire_evidence(directory).items():
        evidence.setdefault(key, []).extend(citations)
    # These additional wire spellings have the same meanings as the documented forms.
    for wire, documented in (("None", "none"), ("multicurrency", "multi-currency")):
        evidence["PENDINGREASON", wire].append(cite(NVP + "/#payment-information-fields", documented))
    entries = []
    counts = dict.fromkeys(PATTERNS, 0)
    with (ROOT / "scripts/paypal_nvp.tsv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            key = row["field"], row["code"]
            if key not in evidence:
                raise ValueError(f"Unsupported or duplicate PayPal assignment {key}")
            entries.append({**SCOPE, **row, "audience": "merchant", "cardStatus": "unknown",
                            "rules": [], "sources": evidence.pop(key)})
            counts[row["field"]] += 1
    if evidence:
        raise ValueError(f"Missing PayPal assignments {list(evidence)}")
    return {"processors": [{**SCOPE, "fields": counts, "codePatterns": PATTERNS}], "entries": with_excerpts(entries)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Read the six source files listed in INPUTS from this directory")
    parser.add_argument("--check", action="store_true", help="Verify the published profile")
    args = parser.parse_args()
    try:
        generated = build(args.upstream)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
            for group, rows in generated.items():
                actual = [row for row in catalog_collection(catalog, group) if all(row[k] == v for k, v in SCOPE.items())]
                if actual != rows:
                    raise ValueError(f"Published {group} differ from the reviewed PayPal inquiry")
            print(f"Verified {len(generated['entries'])} GetTransactionDetails NVP assignments.")
        else:
            print(json.dumps(generated, indent=2, ensure_ascii=False))
    except (IndexError, KeyError, OSError, ValueError) as error:
        parser.exit(1, f"Cannot verify the PayPal inquiry: {error}\n")


if __name__ == "__main__":
    main()
