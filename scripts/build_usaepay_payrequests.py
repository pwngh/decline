"""Reproduce the USAePay GET paymentengine/payrequests/{key} profile."""
import argparse
from catalog_format import catalog_collection
from citation_excerpts import with_excerpts
import csv
import json
from pathlib import Path
import re

from build_usaepay_rest import REST, ROOT, cite, plain, section, sources, table_rows

SCOPE = {"processor": "usaepay", "api": "payment-engine-payrequests"}
ENGINE = "https://help.usaepay.info/api/paymentengine/"
ENGINE_GET = ENGINE + "#get-payrequests-key"
REST_GET = REST + "#retrieve-specific-request"
EXAMPLES = "https://docs.paymentengine.io/cloud/payments/get-payrequests-key/"
SDK = "Starchup/node-usaepay"
REV = "9bea27acad8a5680275407e6c392c35a810630e7"
SDK_FILE = f"https://github.com/{SDK}/blob/{REV}/usaepay.js"
FILES = {
    "engine.html": (ENGINE, "9be4392e600e004faad0a4f04d0d4bf6edf712519786ee448062dfb6f3bee330"),
    "rest.html": (REST, "6ecf5365e55e67c62070a33870167c86aef70c948e282ae99327c6e2332e4b88"),
    "examples.html": (EXAMPLES, "6672489fd11cc668b36797de5d81cf7496cbaba3a87f80ccc95f3cc0ba48c269"),
    "usaepay.js": (f"https://raw.githubusercontent.com/{SDK}/{REV}/usaepay.js",
                   "f132969edb07ebe25ff21034dca96f5f2335e3399f6d298f694e3a3da2340801"),
}
PATTERNS = {"status": "[a-z]+(?: [a-z]+)*", "complete": "true|false",
            "transaction.complete": "true|false", "transaction.error_code": "[0-9]{1,6}"}


def example(html):
    raw, = re.findall(r"<pre[^>]*><code>(\s*\{.*?)</code></pre>", html, re.S)
    return json.loads(plain(raw))


def documented_statuses(engine, rest, files):
    cell, = re.findall(r"<td>status</td>\s*<td>(.*?)</td>", engine, re.S)
    statuses = re.findall(r"<em>(.*?)</em>", cell)
    rest_cell, = re.findall(r"<td>status</td>\s*<td>string</td>\s*<td>(.*?)</td>", rest, re.S)
    if len(set(statuses)) != 15 or [code.strip() for code in rest_cell.split("<br>")[1:-1]] != statuses:
        raise ValueError("GET payrequest status inventories differ")
    sdk = files["usaepay.js"]
    if "got.get(self.baseUrl + 'paymentengine/payrequests/'" not in sdk:
        raise ValueError("Missing GET payrequest endpoint in the independent SDK")
    # Its interruption list is a comment. The SDK handles those statuses via its fallback.
    start = sdk.index("var pendingStatuses = [")
    end = sdk.index("if (result.transaction", start)
    first_line = sdk[:start].count("\n") + 1
    sdk_lines = {code: line for line, text in enumerate(sdk[start:end].splitlines(), first_line)
                 for code in re.findall(r"'([^']+)'", text)}
    if set(sdk_lines) != set(statuses):
        raise ValueError("GET payrequest status list differs from the independent SDK")
    evidence = {("status", code): [cite(ENGINE_GET, code), cite(f"{SDK_FILE}#L{sdk_lines[code]}", code)]
                for code in statuses}
    pending = example(section(files["examples.html"], "pending-payment"))
    if pending["status"] != "sent to device" or "transaction" in pending or "complete" in pending:
        raise ValueError("Unexpected pending payrequest example")
    evidence["status", pending["status"]].append(cite(EXAMPLES + "#pending-payment", pending["status"]))
    return evidence


def completion_fields(engine, rest, files):
    rest_row, = [row for row in table_rows(rest) if row[0] == "complete"]
    engine_row, = [row for row in table_rows(engine) if row[0] == "complete"]
    if rest_row[1] != "string" or any("true or false" not in description or
                                       "complete:false" not in description or
                                       "signature_required" not in description
                                       for description in (rest_row[-1], engine_row[-1])):
        raise ValueError("Missing documented type, values or signature qualification for complete")
    evidence = {("complete", code): [cite(REST_GET, "complete"), cite(REST_GET, "string"), cite(ENGINE_GET, code)]
                for code in ("true", "false")}
    evidence["complete", "false"].append(cite(ENGINE_GET, "signature_required"))

    approved = example(engine)
    published = example(section(files["examples.html"], "payment-approved-with-tokenization"))
    txn = approved["transaction"]
    if (approved != published or approved["status"] != "transaction complete" or "complete" in approved
            or txn["result_code"] != "A" or txn["result"] != "Approved" or txn["error_code"] != "00000"
            or txn["complete"] is not True):
        raise ValueError("Unexpected field path, scalar type or result in approved payrequest example")
    sample_url = EXAMPLES + "#payment-approved-with-tokenization"
    evidence["transaction.complete", "true"] = [cite(ENGINE_GET, '"complete": true'),
                                                cite(sample_url, '"result_code": "A"')]
    evidence["transaction.error_code", "00000"] = [cite(ENGINE_GET, '"error_code": "00000"'),
                                                   cite(sample_url, '"result_code": "A"')]
    return evidence


def build(directory=None):
    files = sources(directory, FILES)
    engine = section(files["engine.html"], "get-payrequests-key")
    rest = section(files["rest.html"], "retrieve-specific-request")
    evidence = {**documented_statuses(engine, rest, files), **completion_fields(engine, rest, files)}
    rows = []
    with (ROOT / "scripts/usaepay_payrequests.tsv").open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source, delimiter="\t"):
            key = (row["field"], row["code"])
            if key not in evidence:
                raise ValueError(f"Duplicate or unsupported assignment {key}")
            rows.append({**SCOPE, **row, "audience": "merchant", "cardStatus": "unknown",
                         "rules": [], "sources": evidence.pop(key)})
    if evidence:
        raise ValueError(f"Missing assignments {sorted(evidence)}")
    fields = {field: sum(r["field"] == field for r in rows) for field in PATTERNS}
    return {"processors": [{**SCOPE, "fields": fields, "codePatterns": PATTERNS}], "entries": with_excerpts(rows)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Read the hash-checked inputs from this directory")
    parser.add_argument("--check", action="store_true", help="Compare with the bundled payrequest profile")
    args = parser.parse_args()
    try:
        result = build(args.upstream)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text())
            for key, expected in result.items():
                actual = [row for row in catalog_collection(catalog, key) if all(row[k] == v for k, v in SCOPE.items())]
                if actual != expected:
                    raise ValueError(f"Bundled payrequest {key} differ from the reviewed build")
            print(f"Verified {len(result['entries'])} USAePay Payment Engine payrequest assignments.")
        else:
            print(json.dumps(result, indent=2, ensure_ascii=False))
    except (OSError, ValueError) as error:
        parser.exit(1, f"USAePay payrequest build failed: {error}\n")
