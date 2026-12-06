"""Reproduce USAePay REST v2 transaction fields and request errors."""
import argparse
from catalog_format import catalog_collection
import csv
import hashlib
from html import unescape
import json
from pathlib import Path
import re
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {"processor": "usaepay", "api": "rest-v2"}
HELP = "https://help.usaepay.info/"
REST = HELP + "api/rest/"
SALE = HELP + "developer/rest-api/transactions/processing/sale/"
OBJECTS = HELP + "developer/rest-api/more/commonobjects/"
REF = HELP + "developer/reference/"
ERRORS = HELP + "developer/downloads/errorcodelist.pdf"
SPIRE = "Spire-Recovery-Solutions/UsaEPay.NET"
REV = "0c43a34535c778cc2ac3446912cce941526d990c"
MODEL = "UsaEPay.NET/Models/Classes/UsaEPayResponse.cs"
TESTS = "UsaEPay.NET.Tests/IntegrationTests/DeclineTests.cs"
FIXTURE = "UsaEPay.NET.Tests/TestData/sandbox-get-declined-return-bin.json"
PROBES = "docs/ENDPOINT-VALIDATION-CHECKLIST.md"
JAVA = "src/test/java/usaepay/batchesbatchkeytransactionsgetTest.java"
JAVA_REV = "0dc35bf20a8d00976d3192a31948b8a7977ef870"
PHP_REV = "81a9feefa0716d0887268a369c4158b1a126f5ad"
GITLAB = "https://gitlab.com/usaepay/sdk/"
RAW = f"https://raw.githubusercontent.com/{SPIRE}/{REV}/"
FILES = {
    "rest.html": (REST, "6ecf5365e55e67c62070a33870167c86aef70c948e282ae99327c6e2332e4b88"),
    "sale.html": (SALE, "7443c0b449deffabeb70f6f4968e48bcd9c8626b147c9506b1c012cad7678a9d"),
    "objects.html": (OBJECTS, "20c11e0615bae1237c5412bf3b4861b269d32988d7263d61babc312456d096ec"),
    "avs.html": (REF + "avs/", "fcae75dbbec25ed466d90b1287f4043a70894a513876e14acbdd1e7c83c2c480"),
    "cvv2.html": (REF + "cvv2/", "d33236ee0e2bcc8ea622544beb1673f27554a655d7e8829d5ca79744addd564f"),
    "transactioncodes.html": (REF + "transactioncodes/", "f7589d2bb3400b9b3ada2a016854bfc905203472bfe4ed901a7ac82a24a90d6c"),
    "DeclineTests.cs": (RAW + TESTS, "f5a1828257acb3b4f7ef436908c15a51599ddf7ed2e2af9bf0395986478e141d"),
    "UsaEPayResponse.cs": (RAW + MODEL, "71d893a43528ad18336365bb19ce06a836be99fcc75a030cac426a1e1c0d290f"),
    "declined.json": (RAW + FIXTURE, "2e0550584abdf486bf422200964a080a88d27f4708c21cd710eec61f6f84e6a6"),
    "validation.md": (RAW + PROBES, "cef35918c6e1805ebedee4cb0437f842b32475687c0238a11ae292e50716049f"),
    "batch.java": (GITLAB + f"java/-/raw/{JAVA_REV}/{JAVA}", "8bf1a05954af11979a15a45cf33d692761b358f249a4af7d70cd831205203dd1"),
    "API.php": (GITLAB + f"php/-/raw/{PHP_REV}/lib/API.php", "657a3228f600f0b6451ee59fa432919251b338836fa1f295596cfa9d1d03563d"),
}
PATTERNS = {
    "result_code": "[A-Z]", "status_code": "[A-Z]",
    "avs.result_code": "[A-Z]{1,3}| {3}", "cvc.result_code": "[A-Z]",
    "error_code": "[0-9]{1,6}", "errorcode": "0|[1-9][0-9]{0,5}",
}


def sources(directory, files=FILES):
    contents = {}
    for name, (url, digest) in files.items():
        if directory:
            data = (directory / name).read_bytes()
        else:
            with urlopen(url, timeout=30) as response:
                data = response.read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Source digest changed for {name}")
        contents[name] = data.decode("utf-8-sig")
    return contents


def cite(url, quote):
    return {"url": url, "checkedAt": "2026-12-03", "quote": quote}


def github(path, line, quote):
    return cite(f"https://github.com/{SPIRE}/blob/{REV}/{path}#L{line}", quote)


def plain(html):
    return unescape(re.sub(r"<[^>]+>", "", html)).strip()


def table_rows(html):
    return [[plain(cell) for cell in re.findall(r"<td>(.*?)</td>", row, re.S)]
            for row in re.findall(r"<tr>\s*(<td>.*?)</tr>", html, re.S)]


def section(html, anchor):
    match = re.search(rf"""<h([1-6]) id=['"]{re.escape(anchor)}['"]>.*?</h\1>""", html, re.S)
    if not match:
        raise ValueError(f"Missing section {anchor}")
    return re.split(rf"<h[1-{match[1]}]\b", html[match.end():], maxsplit=1)[0]


def documented_fields(files):
    evidence = {}
    results = next(row[2] for row in table_rows(files["sale.html"]) if row[0] == "result_code")
    for code in re.findall(r"'([A-Z])'\s*=", results):
        evidence["result_code", code] = [cite(SALE, "result_code"), cite(SALE, code)]
    detail = section(files["rest.html"], "retrieve-transaction-detail")
    if not any(row[0] == "status_code" for row in table_rows(detail)) or \
            REF + "transactioncodes/#transaction-status-codes" not in detail:
        raise ValueError("Missing status_code binding to the transaction status table")
    for code, _ in table_rows(section(files["transactioncodes.html"], "transaction-status-codes")):
        evidence["status_code", code] = [cite(REST + "#retrieve-transaction-detail", "status_code"),
                                         cite(REF + "transactioncodes/#transaction-status-codes", code)]
    for obj, page, url in (("avs", "avs.html", REF + "avs/"), ("cvc", "cvv2.html", REF + "cvv2/")):
        binding = section(files["objects.html"], obj)
        if not any(row[0] == "result_code" for row in table_rows(binding)) or url not in binding:
            raise ValueError(f"Missing REST result binding for {obj}")
        for row in table_rows(files[page]):
            if row[0] == "(blank)":
                continue
            codes = [row[0]]
            if obj == "avs":
                codes.extend(alias.strip() for alias in row[1].split(",") if alias.strip())
            for code in codes:
                evidence[obj + ".result_code", code] = [cite(OBJECTS + "#" + obj, "result_code"), cite(url, code)]
    refund = plain(section(files["rest.html"], "credit-debit-open-refund"))
    if not re.search(r'"avs"\s*:\s*\{\s*"result_code"\s*:\s*"   "', refund):
        raise ValueError("Missing three-space AVS result in the refund example")
    return evidence


def error_fields(files):
    evidence = {}
    if 'JsonPropertyName("error_code")' not in files["UsaEPayResponse.cs"] or \
            "Assert.That(response.ErrorCode).IsEqualTo(expectedErrorCode)" not in files["DeclineTests.cs"]:
        raise ValueError("Missing REST decline field assertion")
    for line, source in enumerate(files["DeclineTests.cs"].splitlines(), 1):
        match = re.search(r'\[Arguments\("\d+", "\d+", (\d+),', source)
        if match:
            code = match[1]
            page = 7 if code == "10127" else 9 if code == "10297" else 8
            evidence["error_code", code] = [github(TESTS, line, code), github(MODEL, 178, "error_code"),
                                            cite(f"{ERRORS}#page={page}", code)]
    declined = json.loads(files["declined.json"])
    if declined["error_code"] != "10127" or declined["result_code"] != "D":
        raise ValueError("Unexpected recorded decline")
    evidence["error_code", "10127"].append(github(FIXTURE, 11, '"10127"'))
    if not all(item in files["batch.java"] for item in ('Transaction.put("result_code","A")', 'Transaction.put("error_code","12")')):
        raise ValueError("Missing transaction error spelling from the Java mock")
    evidence["error_code", "12"] = [cite(GITLAB + f"java/-/blob/{JAVA_REV}/{JAVA}#L32", '"12"'),
                                    cite(ERRORS + "#page=1", "12")]
    if "error_code: 20019 (int not string)" not in files["validation.md"]:
        raise ValueError("Missing integer command error")
    evidence["error_code", "20019"] = [github(PROBES, 216, "error_code: 20019"), cite(ERRORS + "#page=11", "20019")]

    if "$response->error,$response->errorcode" not in files["API.php"]:
        raise ValueError("Missing API error envelope binding")
    for number, anchor in ((47, "retrieve-batch-transactions"), (155, "rate-limits"), (156, "ip-access-restrictions")):
        body = plain(section(files["rest.html"], anchor))
        raw, = re.findall(r'\{\s*"error"\s*:\s*"[^"]+",\s*"errorcode"\s*:\s*\d+\s*\}', body)
        if json.loads(raw)["errorcode"] != number:
            raise ValueError(f"Unexpected numeric envelope error in {anchor}")
        evidence["errorcode", str(number)] = [cite(REST + "#" + anchor, str(number)),
                                              cite(GITLAB + f"php/-/blob/{PHP_REV}/lib/API.php#L185", "errorcode")]
    return evidence


def assignments():
    # Both APIs refer to the same verification tables. Their wire paths and sources differ.
    aliases = {"UMavsResultCode": "avs.result_code", "UMcvv2ResultCode": "cvc.result_code"}
    shared = {("UMresult", "A"): ("result_code", "A"), ("UMresult", "V"): ("result_code", "V"),
              ("UMerrorcode", "10127"): ("error_code", "10127"),
              ("UMerrorcode", "10205"): ("error_code", "10205")}
    for name in ("usaepay.tsv", "usaepay_rest.tsv"):
        with (ROOT / "scripts" / name).open(encoding="utf-8", newline="") as source:
            for row in csv.DictReader(source, delimiter="\t"):
                field = row.pop("field")
                for code in row.pop("codes").split(","):
                    key = (field, code)
                    if name == "usaepay_rest.tsv":
                        yield key, row
                    elif field in aliases:
                        yield (aliases[field], code), row
                    elif key in shared:
                        yield shared[key], row


def build(directory=None):
    files = sources(directory)
    evidence = {**documented_fields(files), **error_fields(files)}
    fixture = json.loads(files["declined.json"])
    for field, line in (("result_code", 8), ("status_code", 12), ("avs.result_code", 24), ("cvc.result_code", 28)):
        value = fixture
        for segment in field.split("."):
            value = value[segment]
        evidence[field, value].append(github(FIXTURE, line, json.dumps(value)))
    rows = {}
    for (field, code), row in assignments():
        key = (field, code)
        if key in rows or key not in evidence:
            raise ValueError(f"Duplicate or unsupported assignment {key}")
        rows[key] = {**SCOPE, "field": field, "code": code, **row, "rules": [], "sources": evidence[key]}
    if rows.keys() != evidence.keys():
        raise ValueError("Reviewed REST assignments differ from the source inventories")
    counts = {field: sum(key[0] == field for key in rows) for field in PATTERNS}
    if list(counts.values()) != [5, 11, 36, 6, 8, 3]:
        raise ValueError(f"Unexpected REST profile counts: {counts}")
    return {"processors": [{**SCOPE, "fields": counts, "codePatterns": PATTERNS}],
            "entries": [rows[key] for key in sorted(rows)]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Read the hash-checked inputs from this directory")
    parser.add_argument("--check", action="store_true", help="Compare against the bundled REST profile")
    args = parser.parse_args()
    try:
        result = build(args.upstream)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text())
            for key, expected in result.items():
                actual = [row for row in catalog_collection(catalog, key) if all(row[k] == v for k, v in SCOPE.items())]
                if key == "entries":
                    actual.sort(key=lambda row: (row["field"], row["code"]))
                if expected != actual:
                    raise ValueError(f"USAePay REST {key} differ from the reviewed build")
            print("Verified 69 USAePay REST v2 assignments.")
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as error:
        parser.exit(1, f"USAePay REST build failed: {error}\n")
