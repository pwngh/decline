"""Reproduce the Elavon Converge XML card-sale response profile."""
import argparse
from catalog_format import catalog_collection
import csv
import hashlib
import json
from pathlib import Path
import re
from urllib.request import urlopen
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {"processor": "elavon", "api": "converge-xml-v1"}
PORTAL = "https://developer.elavon.com/products/xml-api/v1/"
API = PORTAL + "api-reference#tag/Process-Transaction-Online"
SALE = "https://developer-uat.elavon.com/products/converge/v1/ccsale"
CARD_MESSAGES = "https://developer-uat.elavon.com/products/converge/v1/credit-card-codes"
CMS = "https://content.usbank.com/content/developer-portal-solutions/en-us/elavon/products/xml-api/v1/"
SPEC = "https://content.usbank.com/content/dam/developer-portal-solutions/en-us/elavon/media/files/products/converge/converge_19.yaml"
AM = "activemerchant/active_merchant"
AM_REV = "a0214be588f12b03ca2cf5b6cf989730f5baa227"
AM_PATH = "test/unit/gateways/elavon_test.rb"
OMNI = "christopheaic/omnipay-elavon"
OMNI_REV = "61d5c8bcc636ed1c383bacbfc52392355e0fa28b"
OMNI_PATH = "tests/Mock/ConvergePurchaseDeclinedResponse.txt"
RAW = "https://raw.githubusercontent.com/"
INPUTS = {
    "converge_19.yaml": (SPEC, "32710df34dd296fd9989aa26492afef399c7b5c34bb5bd8d4d6bdde9be563f20"),
    "ccsale.html": (SALE, "810202aaf1254bba5c06136e3db75270731f94a0bd19f914235f6b1a4ea12574"),
    "credit-card-codes.html": (CARD_MESSAGES, "b6dae1465c72cfb272626e61c07368a776ba972238e5c31aa890c474c781f2eb"),
    "response-codes.json": (CMS + "response-codes.cfdata.json", "af0666c279b85fcfe5a5775caf8e4b2e71cb48c582b40ecf1a4844decd29b0af"),
    "error-codes.json": (CMS + "error-codes.cfdata.json", "ff2701d7ab4ce7dc438d660434da5ecc69ed12763d1e5bc77376bb1103d225b5"),
    "3d-secure-2.json": (CMS + "3d-secure-2.cfdata.json", "6c134bbc2265e691726ec1e84bead6f2b43fb3597ece7c61d3f135672f48d63f"),
    "elavon_test.rb": (RAW + f"{AM}/{AM_REV}/{AM_PATH}", "9a727d710fbd770eeee8f9396fb4e533492d2910057c4b453dfbb9bed72af798"),
    "ConvergePurchaseDeclinedResponse.txt": (RAW + f"{OMNI}/{OMNI_REV}/{OMNI_PATH}", "863ca3211a1e848534d7c3a08b6f6a3b16debb9e638cc936728fe2202ca9909f"),
}
# Captures of the same two pages on the production portal. Their documentation bodies match the digests above, so
# they stand in when the UAT host does not answer.
ARCHIVE = "https://web.archive.org/web/{}id_/https://developer.elavon.com/products/converge/v1/{}"
ARCHIVED = {
    "ccsale.html": ARCHIVE.format("20250117023122", "ccsale"),
    "credit-card-codes.html": ARCHIVE.format("20241110110729", "credit-card-codes"),
}
archived = []
# Definitions in the shared Credit card table that describe a different operation.
NON_SALE_MESSAGES = {
    "CANNOT CONVERT", "DECLINED T4", "DUP CHECK NBR", "INVLD R/T NBR", "MICR ERROR", "TOO MANY CHECKS",
    "INVLD VOID DATA", "SUCCESS", "ERROR",
}
PATTERNS = {
    "ssl_result": "[0-9]",
    "ssl_result_message": "[A-Za-z][A-Za-z .-]{0,39}|DECLINE CVV2|DECLINED T4|DECLINED-HELP 9999|INVLD TERM ID [12]",
    "ssl_issuer_response": "[0-9A-Z]{2}",
    "errorCode": "[0-9]{1,4}",
}


def read_sources(directory):
    files = {}
    for name, (url, digest) in INPUTS.items():
        if directory:
            data = (directory / name).read_bytes()
        else:
            try:
                with urlopen(url, timeout=30) as response:
                    data = response.read()
            except OSError:
                if name not in ARCHIVED:
                    raise
                with urlopen(ARCHIVED[name], timeout=60) as response:
                    data = response.read()
                archived.append(name)
        if name.endswith(".html"):
            # The public page wrapper changes with each portal build. Pin the documentation body.
            payload = re.search(rb'<script id="__NEXT_DATA__"[^>]*>(.*?)</script>', data, re.S)
            if not payload:
                raise ValueError(f"Missing Converge documentation in {name}")
            page = json.loads(payload[1])["props"]["pageProps"]["pageData"]
            if not page:
                raise ValueError(f"Converge documentation is unavailable in {name}")
            data = page["genericSection"]["body"].encode()
        elif name.endswith(".json"):
            # The content service wraps each page in metadata that this profile does not read.
            data = json.loads(data)["genericSection"]["body"].encode()
        if hashlib.sha256(data).hexdigest() != digest:
            raise ValueError(f"Source digest changed for {name}")
        files[name] = data.decode()
    return files


def cite(url, quote):
    return {"url": url, "checkedAt": "2026-12-03", "quote": quote}


def table(body, title=None):
    section = body.split("## " + title, 1)[1].split("\n## ", 1)[0] if title else body
    return [[cell.strip() for cell in line.strip("|").split("|")] for line in section.splitlines()
            if line.startswith("|") and line.strip("|").strip()]


def example(body, section):
    sample = body.split("### " + section, 1)[1].split("\n### ", 1)[0]
    response = sample.split("#### Response", 1)[1]
    return ET.fromstring(re.search(r"<txn>.*?</txn>", response, re.S)[0])


def fixture(files, name):
    ruby = files["elavon_test.rb"].split("  def " + name + "\n", 1)[1].split("  end", 1)[0]
    return ET.fromstring(re.search(r"<txn>.*?</txn>", ruby, re.S)[0])


def evidence(files):
    result, message = "ssl_result", "ssl_result_message"
    issuer, error = "ssl_issuer_response", "errorCode"
    spec = files["converge_19.yaml"]
    operation = spec.split("  /processxml.do:", 1)[1].split("\n  /", 1)[0]
    if any(f"#/components/schemas/{key}" not in operation for key in ("Transaction_Response", "Error_Response")):
        raise ValueError("Missing online XML response schema")
    sample = operation.split("                CC_Sale:", 1)[1].split("                CC_Sale_UseToken:", 1)[0]
    current = ET.fromstring(re.search(r"<txn>.*?</txn>", sample, re.S)[0])
    sale = files["ccsale.html"]
    fields = dict(table(sale, "Response")[2:])
    if 'id="credit-card-codes"' not in fields["`ssl_result_message`"] or \
            "potential-issuer-response-codes" not in fields["`ssl_issuer_response`"]:
        raise ValueError("Missing field binding in the sale operation")

    credit = PORTAL + "response-codes#credit-card"
    errors = PORTAL + "error-codes"
    sources = {}
    card_table = table(files["response-codes.json"], "Credit card")
    if card_table != table(files["credit-card-codes.html"]) or card_table[0] != ["Code", "Message", "Definition"]:
        raise ValueError("The sale field reference and XML Credit card table disagree")
    messages = [token for _, token, _ in card_table[2:]]
    if len(messages) != 35 or len(set(messages)) != 35 or not NON_SALE_MESSAGES <= set(messages):
        raise ValueError("Review the Credit card message inventory and sale exclusions")
    for token in set(messages) - NON_SALE_MESSAGES:
        sources[message, token] = [cite(credit, token), cite(SALE + "#response", message)]
    for token, _ in table(files["error-codes.json"], "Potential issuer response codes")[2:]:
        sources[issuer, token] = [cite(errors + "#potential-issuer-response-codes", token),
                                  cite(SALE + "#response", issuer)]
    for row in table(files["error-codes.json"], "Converge error codes"):
        # This section also contains prose before the gateway error table.
        if re.fullmatch(r"[0-9]+", row[0]):
            sources[error, row[0]] = [cite(errors + "#converge-error-codes", row[0]), cite(API, error)]

    fraud = files["3d-secure-2.json"]
    if "(`ssl_result_message`) of Declined when a fraud rule is triggered" not in fraud or "| `ccsale` |" not in fraud:
        raise ValueError("Missing fraud-rule result message")
    sources[message, "Declined"] = [cite(PORTAL + "3d-secure-2#fraud-prevention-matrix", "Declined")]

    partial = example(sale, "Sale with Partial Approval")
    declined = example(sale, "MasterCard Transaction declined with MAC value M03/M21")
    approved = fixture(files, "successful_purchase_with_multi_currency_response")
    failed = fixture(files, "failed_purchase_response")
    if (current.findtext(result), current.findtext(message)) != ("0", "APPROVAL") or \
            (approved.findtext("ssl_transaction_type"), approved.findtext(issuer), approved.findtext(message),
             approved.findtext(result)) != ("SALE", "00", "APPROVAL", "0"):
        raise ValueError("Published XML sale approval changed")
    if (partial.findtext(result), partial.findtext(message), partial.findtext("ssl_balance_due")) != \
            ("0", "PARTIAL APPROVAL", "0.05"):
        raise ValueError("Published partial approval changed")
    if (declined.findtext("ssl_transaction_type"), declined.findtext(result), declined.findtext(message)) != \
            ("SALE", "1", "DECLINED"):
        raise ValueError("Published XML sale decline changed")
    if failed.findtext(error) != "5000" or failed.find(result) is not None:
        raise ValueError("XML gateway error fixture changed")
    ascii_fields = dict(line.split("=", 1) for line in files["ConvergePurchaseDeclinedResponse.txt"].splitlines()
                        if line.startswith("ssl_") and "=" in line)
    if (ascii_fields[result], ascii_fields[message]) != ("1", "DECLINED"):
        raise ValueError("Independent Converge decline fixture changed")

    am = f"https://github.com/{AM}/blob/{AM_REV}/{AM_PATH}#L"
    omni = f"https://github.com/{OMNI}/blob/{OMNI_REV}/{OMNI_PATH}#L"
    partial_url = SALE + "#sale-with-partial-approval"
    decline_url = SALE + "#mastercard-transaction-declined-with-mac-value-m03m21"
    sources[result, "0"] = [cite(API, "<ssl_result>0</ssl_result>"), cite(partial_url, "PARTIAL APPROVAL")]
    sources[result, "1"] = [cite(decline_url, "<ssl_result>1</ssl_result>"), cite(omni + "19", "ssl_result=1")]
    sources[message, "APPROVAL"].extend([cite(API, "APPROVAL"), cite(am + "965", "APPROVAL")])
    sources[message, "DECLINED"].extend([cite(decline_url, "DECLINED"), cite(omni + "20", "DECLINED")])
    sources[message, "PARTIAL APPROVAL"].append(cite(partial_url, "PARTIAL APPROVAL"))
    sources[issuer, "00"].append(cite(am + "939", "<ssl_issuer_response>00</ssl_issuer_response>"))
    sources[error, "5000"].append(cite(am + "1079", "<errorCode>5000</errorCode>"))
    return sources


def build(directory=None):
    sources = evidence(read_sources(directory))
    rows = {}
    with (ROOT / "scripts/elavon.tsv").open(encoding="utf-8", newline="") as source:
        for row in csv.DictReader(source, delimiter="\t"):
            key = (row["field"], row["code"])
            if key in rows or key not in sources:
                raise ValueError(f"Duplicate or unsupported assignment {key}")
            rows[key] = {**SCOPE, **row, "audience": "merchant", "cardStatus": "unknown",
                         "rules": [], "sources": sources[key]}
    message_keys = {key for key in sources if key[0] == "ssl_result_message"}
    if message_keys != {key for key in rows if key[0] == "ssl_result_message"}:
        raise ValueError("Card-sale message assignments do not match the source inventory")
    counts = {field: sum(key[0] == field for key in rows) for field in PATTERNS}
    if list(counts.values()) != [2, 27, 15, 10]:
        raise ValueError(f"Unexpected Converge counts: {counts}")
    return {"processors": [{**SCOPE, "fields": counts, "codePatterns": PATTERNS}],
            "entries": [rows[key] for key in sorted(rows)]}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Read the named INPUTS files from a local directory")
    parser.add_argument("--check", action="store_true", help="Compare the generated profile with the bundled catalog")
    args = parser.parse_args()
    try:
        expected = build(args.upstream)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text())
            for key, values in expected.items():
                actual = [row for row in catalog_collection(catalog, key) if all(row[k] == v for k, v in SCOPE.items())]
                if key == "entries":
                    actual.sort(key=lambda row: (row["field"], row["code"]))
                if actual != values:
                    raise ValueError(f"Bundled Elavon {key} differ from the reviewed assignments")
            note = f" Elavon’s UAT portal did not answer: {' and '.join(archived)} came from the Internet Archive." if archived else ""
            print("Verified 54 Elavon Converge XML card-sale assignments." + note)
        else:
            print(json.dumps(expected, ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, IndexError) as exc:
        parser.exit(1, f"Elavon build failed: {exc}\n")
