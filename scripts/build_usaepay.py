"""Reproduce USAePay CGI or PHP SDK assignments from pinned public sources."""
import argparse
from catalog_format import catalog_collection
import csv
import hashlib
import json
from pathlib import Path
import re
from urllib.parse import parse_qs
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {"processor": "usaepay", "api": "transaction-api"}
ERROR = "UMerrorcode"
RESULT = "UMresult"
CVV = "UMcvv2ResultCode"
AVS = "UMavsResultCode"
FORMATS = {ERROR: "[0-9]{5}", RESULT: "[A-Z]", CVV: "[A-Z]", AVS: "[A-Z]{1,3}|XX | {3}"}
ACTIVE = "activemerchant/active_merchant/blob/a0214be588f12b03ca2cf5b6cf989730f5baa227/lib/active_merchant/billing/gateways/"
MOCK = "ilanco/omnipay-usaepay/blob/2e41416ea3062af9af25bb67a922ae153491a7a4/tests/Mock/"
DOC = "https://help.usaepay.com/developer/transaction-api/"
ERRORS = "https://help.usaepay.com/developer/downloads/errorcodelist.pdf"
AO = "ao-apps/ao-payments-usaepay/blob/3fbf66ac57643bbf574e88d0a79a9396646e431e/src/main/java/com/aoapps/payments/usaepay/"
FILES = {
    "USAePay.java": (AO, "44b4d0728200003c6b56852a6316d5f8a494d52862bdccedd4dad6c85de366d6"),
    "usa_epay_transaction.rb": (ACTIVE, "b1f968ea57deea73485a346bbb016cb4fd96fec474ef8704ef8c67f82b018ff1"),
    "AuthorizeFailure.txt": (MOCK, "b2656b991b013c87f084c3e873b0f5440c2b6c046bf86044dfe47e5d3a438585"),
    "CreateSubscriptionFailure.txt": (MOCK, "1696a10c35341319f21e4b5ba36a71a598be6ba8bbbcf5e486f299a509d0f23d"),
    "VoidSuccess.txt": (MOCK, "ab5aab04b14e9ebfdb547a50ee04303aa15afb0fd8bee452028f098ecf28034e"),
    "VoidFailure.txt": (MOCK, "76f14ba33ad41b7b990027022d8972743a728458b2336106845459af1d52403f"),
    "CaptureFailure.txt": (MOCK, "b70a0a360347e856a4437a89b7d651923b81be53f85b68a6457cc0f2b75f3ad1"),
    "RefundSuccess.txt": (MOCK, "4c01062645f7cd46452e09deff44b0a240ebcfbe2bd5a8dfd39e4094766dec1c"),
    "RefundFailure.txt": (MOCK, "62f7b0a2f097d7698b2298a84e51de6364136c4f0e559f590d38f471186d28b5"),
}


def sources(cache, files=FILES):
    result = {}
    for name, (base, digest) in files.items():
        if cache:
            data = (cache / name).read_bytes()
        else:
            url = "https://raw.githubusercontent.com/" + base.replace("/blob/", "/", 1) + name
            with urlopen(url, timeout=20) as response:
                data = response.read()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Source digest changed for {name}")
        result[name] = data.decode().splitlines()
    return result


def citation(url, quote):
    return {"url": url, "checkedAt": "2026-12-03", "quote": quote}


def line_ref(name, line, quote):
    return citation(f"https://github.com/{FILES[name][0]}{name}#L{line}", quote)


def error_index(files):
    name = "usa_epay_transaction.rb"
    lines = files[name]
    if "fields['UMerrorcode']" not in lines[319] or "STANDARD_ERROR_CODE_MAPPING[response[:error_code]]" not in lines[330]:
        raise ValueError("Unexpected field binding in USAePay adapter")
    entries = {}
    for line, text in enumerate(lines, 1):
        match = re.fullmatch(r"\s*'(\d{5})' => STANDARD_ERROR_CODE\[:\w+\],?", text)
        if match:
            code = match[1]
            if code in entries:
                raise ValueError(f"Duplicate adapter error {code}")
            entries[code] = [line_ref(name, line, f"'{code}'"), line_ref(name, 320, "fields['UMerrorcode']")]
    if len(entries) != 16:
        raise ValueError("Unexpected error map size")
    return entries


def fixtures(files):
    for name, lines in files.items():
        if not name.endswith(".txt"):
            continue
        bodies = [(i, line) for i, line in enumerate(lines, 1) if line.startswith("UMversion=")]
        if len(bodies) != 1:
            raise ValueError(f"Expected one encoded response in {name}")
        index, body = bodies[0]
        yield name, index, parse_qs(body, keep_blank_values=True)


def check_index(files, field, variable, count, section):
    name = "USAePay.java"
    lines = files[name]
    binding = f'{variable} = results.get("{field}")'
    matches = [i for i, line in enumerate(lines, 1) if binding in line]
    if len(matches) != 1:
        raise ValueError(f"Unexpected source binding for {field}")
    keys = {}
    for i, line in enumerate(lines, 1):
        match = re.search(r'"([A-Z]+)"\.equals\(' + variable + r'\)', line)
        if match:
            code = match[1]
            if code in keys:
                raise ValueError(f"Duplicate {field} assignment {code}")
            keys[code] = [line_ref(name, i, f'"{code}".equals({variable})'),
                          line_ref(name, matches[0], field), citation(DOC + section, code)]
    if len(keys) != count:
        raise ValueError(f"Unexpected {field} token count")
    return keys


def build(cache=None):
    files = sources(cache)
    errors = error_index(files)
    results = {}
    padded_avs = set()
    for name, line, body in fixtures(files):
        padded_avs.update(code for code in body.get(AVS, []) if code and code.endswith(" "))
        for field, index in ((ERROR, errors), (RESULT, results)):
            code, = body[field]
            index.setdefault(code, []).append(line_ref(name, line, f"{field}={code}"))
    if padded_avs != {"XX ", "   "}:
        raise ValueError("Unexpected space-padded AVS fixture values")
    if len(errors) != 20 or results.keys() != {"A", "D", "E"}:
        raise ValueError("Unexpected inventory in URL-encoded response fixtures")
    for code, refs in errors.items():
        number = int(code)
        if number:
            page = 1 if number <= 17 else 2 if number <= 43 else 7 if number <= 10127 else 8
            refs.append(citation(f"{ERRORS}#page={page}", str(number)))
    if "fields['UMresult']" not in files["usa_epay_transaction.rb"][317]:
        raise ValueError("Unexpected result field binding")
    for code in ("A", "D", "E", "P", "V"):
        refs = results.setdefault(code, [])
        refs.append(line_ref("usa_epay_transaction.rb", 318, "fields['UMresult']"))
        refs.append(citation(DOC + "#cgi-result-variables", "A, P, D, E, or V"))
    results["P"].append(citation(DOC + "#base-fields", "UMauthAmount"))
    results["V"].append(citation(DOC + "#cgi-result-variables", "UMacsurl"))
    fields = {ERROR: errors, RESULT: results,
              CVV: check_index(files, CVV, "cvv2ResultCode", 6, "#card-id-result-codes"),
              AVS: check_index(files, AVS, "avsResultCode", 36, "#address-verification-system")}
    evidence = {(field, code): refs for field, members in fields.items() for code, refs in members.items()}
    entries = {}
    with (ROOT / "scripts/usaepay.tsv").open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            field = row["field"]
            for code in row.pop("codes").split(","):
                key = field, code
                if key in entries or key not in evidence:
                    raise ValueError(f"Duplicate or unsupported assignment {key}")
                entries[key] = {**SCOPE, **row, "code": code, "rules": [], "sources": evidence[key]}
    if entries.keys() != evidence.keys():
        raise ValueError("Curated assignments do not match source identifiers")
    counts = {field: sum(key[0] == field for key in entries) for field in FORMATS}
    return {"processors": [{**SCOPE, "fields": counts, "codePatterns": FORMATS}],
            "entries": [entries[key] for key in sorted(entries)]}


PHP_SCOPE = {"processor": "usaepay", "api": "php-sdk-1.7.1"}
PHP_BASE = "usaepay/usaepay-php/blob/5f7ead44488ab41eb9c37d0cd1acc5eaac678b72/"
PHP_FILES = {"usaepay.php": (PHP_BASE, "10dcb6e0217cea177ac1aefbcde3a6efb5aaa8b8c91239a50ee92104028d83bf")}
PHP_CODES = {
    "10129": (412, "invalid_request", "fix_request",
              "The PHP SDK stopped before submission because required transaction data was missing or invalid. Read error and correct the request."),
    "10130": (1190, "merchant_config", "fix_merchant_setup",
              "The PHP SDK could not select a usable HTTPS transport. Check its transport setting and the PHP HTTPS support."),
    "10131": (1204, "merchant_config", "fix_merchant_setup",
              "The PHP SDK could not initialize its cURL transport. Check the PHP runtime and its cURL setup."),
    "10132": (520, "api_information", "check_status_first",
              "The PHP SDK could not open the connection, received an empty or unreadable reply, or received a response without UMerrorcode. Check resultcode first. Even an approval can carry this fallback. If the outcome is unclear, check the original transaction before submitting again."),
}


def build_php(cache):
    lines = sources(cache, PHP_FILES)["usaepay.php"]
    url = f"https://github.com/{PHP_BASE}usaepay.php"

    def ref(line, quote, end=None):
        if quote not in "\n".join(lines[line - 1:end or line]):
            raise ValueError(f"Unexpected SDK source at line {line}")
        anchor = f"L{line}-L{end}" if end else f"L{line}"
        return {"url": f"{url}#{anchor}", "checkedAt": "2026-12-04", "quote": quote}

    entries = []
    for code, (line, reason, action, meaning) in PHP_CODES.items():
        refs = [ref(line, f"$this->errorcode={code}"), ref(403, "function Process()")]
        if code == "10132":
            refs += [ref(1258, "$this->errorcode=10132", 1269), ref(1326, "$this->errorcode=10132", 1332),
                     ref(1345, "$this->errorcode=10132", 1353), ref(539, '"10132"'), ref(560, 'resultcode == "A"')]
        entries.append({**PHP_SCOPE, "field": "errorcode", "code": code, "reason": reason,
                        "baseAction": action, "processorText": meaning, "errorKind": "client_diagnostic",
                        "audience": "developer", "cardStatus": "unknown", "rules": [], "sources": refs})
    return {"processors": [{**PHP_SCOPE, "fields": {"errorcode": len(entries)},
                            "codePatterns": {"errorcode": "[0-9]{1,6}"}}], "entries": entries}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Read the pinned source files from this directory")
    parser.add_argument("--check", action="store_true", help="Compare this profile with the bundled catalog")
    parser.add_argument("--php", action="store_true", help="Build the PHP 1.7.1 SDK diagnostics")
    args = parser.parse_args()
    try:
        scope = PHP_SCOPE if args.php else SCOPE
        result = build_php(args.upstream) if args.php else build(args.upstream)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text())
            for key, expected in result.items():
                actual = [row for row in catalog_collection(catalog, key) if all(row.get(k) == v for k, v in scope.items())]
                if key == "entries":
                    actual.sort(key=lambda row: (row["field"], row["code"]))
                if actual != expected:
                    raise ValueError(f"USAePay {key} differ from the reviewed build")
            print(f"Verified {len(result['entries'])} USAePay assignments.")
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (OSError, ValueError) as error:
        parser.exit(1, f"USAePay build failed: {error}\n")
