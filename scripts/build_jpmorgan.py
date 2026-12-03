"""Reproduce J.P. Morgan Online Payments v2 POST /payments outcomes."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {"processor": "jpmorgan", "api": "online-payments-v2"}
PORTAL = "https://developer.payments.jpmorgan.com/"
OAS = PORTAL + "api/oas/commerce/online-payments/online-payments/online-payments/v2/openapi.json"
REV = "3b701e093eadce7241cee438b8a8ec16abe6b285"
TRANSFORMERS = "crates/hyperswitch_connectors/src/connectors/jpmorgan/transformers.rs"
DECODER = f"https://github.com/juspay/hyperswitch/blob/{REV}/{TRANSFORMERS}"
FILES = {
    "openapi.json": (OAS, "12efa2e84f55a856cb927e4f2de3e153c223d4504d78a387a3bcf39387395b8b"),
    "transformers.rs": (f"https://raw.githubusercontent.com/juspay/hyperswitch/{REV}/{TRANSFORMERS}",
                        "0dfc121c32bd3dc0cbd95430244e3096b14cf7e3a47908027ef2b676af8f798b"),
}
PATTERNS = {"responseStatus": "[A-Z]+", "transactionState": "[A-Z]+"}


def source_files(directory):
    contents = {}
    for name, (url, digest) in FILES.items():
        if directory is None:
            with urlopen(url, timeout=30) as response:
                data = response.read()
        else:
            data = (directory / name).read_bytes()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Source digest changed for {name}")
        contents[name] = data.decode()
    return contents


def cite(url, token):
    return {"url": url, "checkedAt": "2026-12-03", "quote": token}


def enum_evidence(files):
    spec = json.loads(files["openapi.json"])
    post = spec["paths"]["/payments"]["post"]
    schemas = spec["components"]["schemas"]
    ok = post["responses"]["200"]["content"]["application/json"]
    if (spec["info"]["version"] != "2.23.0" or post["operationId"] != "V2PaymentPost"
            or ok["schema"]["$ref"] != "#/components/schemas/paymentResponse"):
        raise ValueError("Unexpected payment operation or response schema")
    payment = schemas["paymentResponse"]
    evidence = {}
    for field in ("responseStatus", "transactionState"):
        ref = payment["properties"][field]["$ref"]
        if field not in payment["required"] or ref != "#/components/schemas/" + field or schemas[field]["type"] != "string":
            raise ValueError(f"Unexpected paymentResponse binding for {field}")
        for code in schemas[field]["enum"]:
            evidence[field, code] = [cite(OAS + ref, code)]

    # The independent payment decoder treats response_status as a string. Its state type is an enum.
    decoder = files["transformers.rs"]
    model = decoder.split("pub struct JpmorganPaymentsResponse {", 1)[1].split("}", 1)[0]
    if "transaction_state: JpmorganTransactionState," not in model or "response_status: String," not in model:
        raise ValueError("Unexpected payment decoder")
    state = decoder.split("pub enum JpmorganTransactionState {", 1)[1].split("}", 1)[0]
    for (field, code), citations in evidence.items():
        if field == "transactionState":
            variant = code.title()
            if variant + "," not in state:
                raise ValueError(f"Missing decoder state {variant}")
            citations.append(cite(DECODER + "#L291-L307", variant))
        else:
            citations.append(cite(DECODER + "#L303-L309", "response_status"))
    return evidence


def build(directory=None):
    files = source_files(directory)
    evidence = enum_evidence(files)
    entries = []
    with (ROOT / "scripts/jpmorgan.tsv").open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source, delimiter="\t"):
            key = (row["field"], row["code"])
            if key not in evidence:
                raise ValueError(f"Unsupported or duplicate assignment {key}")
            entries.append({**SCOPE, **row, "audience": "merchant", "cardStatus": "unknown",
                            "rules": [], "sources": evidence.pop(key)})
    if evidence:
        raise ValueError(f"Missing assignments {sorted(evidence)}")
    fields = {field: sum(row["field"] == field for row in entries) for field in PATTERNS}
    return {"processors": [{**SCOPE, "fields": fields, "codePatterns": PATTERNS}], "entries": entries}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Directory containing the hash-checked source files")
    parser.add_argument("--check", action="store_true", help="Compare against the bundled profile")
    args = parser.parse_args()
    try:
        result = build(args.upstream)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text())
            for key, expected in result.items():
                actual = [row for row in catalog[key] if all(row[k] == v for k, v in SCOPE.items())]
                if actual != expected:
                    raise ValueError(f"Bundled {key} differ from the reviewed profile")
            print(f"Verified {len(result['entries'])} J.P. Morgan Online Payments v2 assignments.")
        else:
            print(json.dumps(result, indent=2, ensure_ascii=False))
    except (OSError, ValueError, KeyError, IndexError) as error:
        parser.exit(1, f"J.P. Morgan build failed: {error}\n")
