"""Reproduce the current Authorize.net Get Transaction Details status assignments."""
import argparse
from catalog_format import catalog_entries
import csv
import hashlib
from html import unescape
import json
from pathlib import Path
import re
from xml.etree import ElementTree

from build_authorizenet import REFERENCE, REPORTING_DOC, ROOT, SCHEMA, cite, read_input, read_source, ref


SCOPE = {"processor": "authorize.net", "api": "json"}
FIELD = "transaction.transactionStatus"
PATTERN = "[A-Za-z]+"
DATE = "2026-12-04"
OPERATION = "transaction-reporting-get-transaction-details"
SUPPORT = "https://support.authorize.net/knowledgebase/Knowledgearticle/?code=KA-08229"
SUPPORT_DIGEST = "f941a26a73da2254612e0dc60b5efb5d7211c4b9540a62969c36bf7b4e15bd3b"
XML_NS = {"x": "http://www.w3.org/2001/XMLSchema", "a": "AnetApi/xml/v1/schema/AnetApiSchema.xsd"}
ENUM_ONLY = {"pendingSettlement", "updatingSettlement", "chargeback", "chargebackReversal", "authorizedPendingRelease"}


def plain(markup):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def response_block(section, kind):
    block, = re.findall(rf'<code\b[^>]*\bid="txtResp{kind}-get-transaction-details"[^>]*>(.*?)</code>', section, re.S)
    return unescape(block).strip()


def published_statuses(reference):
    section = reference.split(f'id="{OPERATION}"', 1)[1]
    section = section.split('id="transaction-reporting-get-batch-statistics"', 1)[0]
    # Top-level response fields use an unindented cell. oneBullet marks a direct member.
    transaction, = re.findall(r"<tr>\s*<td>transaction</td>(.*?)(?=<tr>\s*<td>|</table>)", section, re.S)
    status_row, = re.findall(r"""<tr>\s*<td class=["']oneBullet["']>transactionStatus</td>(.*?)</tr>""", transaction, re.S)
    if "String." not in plain(status_row):
        raise ValueError("Review the reporting status field type")
    codes = re.findall(r"<code>([A-Za-z]+)</code>", status_row)
    if len(codes) != 18 or len(set(codes)) != len(codes):
        raise ValueError("Review the Get Transaction Details status table")

    json_example = json.loads(response_block(section, "Jsn"))["getTransactionDetailsResponse"]
    xml_example = ElementTree.fromstring(response_block(section, "Xml"))
    xml_status = xml_example.findtext("a:transaction/a:transactionStatus", namespaces=XML_NS)
    if (json_example["messages"]["resultCode"] != "Ok"
            or json_example["transaction"]["transactionStatus"] != "settledSuccessfully"
            or xml_example.tag != f"{{{XML_NS['a']}}}getTransactionDetailsResponse"
            or xml_example.findtext("a:messages/a:resultCode", namespaces=XML_NS) != "Ok"
            or xml_status != "pendingFinalSettlement"):
        raise ValueError("Review the Get Transaction Details JSON and XML response examples")
    return set(codes) | {xml_status}


def verify_schema(schema, codes):
    binding = schema.find("x:element[@name='getTransactionDetailsResponse']/x:complexType/x:complexContent/"
                          "x:extension[@base='anet:ANetApiResponse']/x:sequence/x:element[@name='transaction']", XML_NS)
    status = schema.find("x:complexType[@name='transactionDetailsType']/x:sequence/"
                         "x:element[@name='transactionStatus']", XML_NS)
    enum = {row.get("value") for row in schema.findall("x:simpleType[@name='transactionStatusEnum']/"
                                                      "x:restriction[@base='xs:string']/x:enumeration", XML_NS)}
    if (binding is None or binding.get("type") != "anet:transactionDetailsType"
            or status is None or status.get("type") != "xs:string"
            or codes & ENUM_ONLY or enum != codes | ENUM_ONLY):
        raise ValueError("Review the wire binding and standalone reporting status enum")


def support_rows(page):
    rows = {}
    for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", page, re.S):
        cells = [plain(cell) for cell in re.findall(r"<td\b[^>]*>(.*?)</td>", row, re.S)]
        if len(cells) == 5:
            rows[cells[0]] = cells[-1]
    return rows


def build(directory):
    reference = read_input("api-reference.html", REFERENCE, directory).decode()
    codes = published_statuses(reference)
    schema = ElementTree.fromstring(read_input("AnetApiSchema.xsd", SCHEMA, directory))
    verify_schema(schema, codes)
    sdk = read_source("node-contracts.js", directory)
    if ("this.setTransactionStatus(obj.transactionStatus)" not in sdk[3340]
            or "new TransactionDetailsType(obj.transaction)" not in sdk[6777]):
        raise ValueError("Review the Authorize.net Node SDK reporting field binding")

    with (ROOT / "scripts/anet_reporting_status.tsv").open(encoding="utf-8", newline="") as source:
        rows = list(csv.DictReader(source, delimiter="\t"))
    if len(rows) != len(codes) or {row["code"] for row in rows} != codes:
        raise ValueError("Reporting status editorial rows differ from the current API reference")

    support = support_rows(read_input("transaction-status-support.html", SUPPORT, directory).decode())
    labels = [row["supportLabel"] for row in rows if row["supportLabel"]]
    evidence = [(label, support[label]) for label in labels]
    normalized = json.dumps(evidence, ensure_ascii=False, separators=(",", ":"))
    if hashlib.sha256(normalized.encode()).hexdigest() != SUPPORT_DIGEST:
        raise ValueError("Review changes to Authorize.net's merchant status explanations")

    binding = cite(ref("node-contracts.js", "3330-L3343"), "transactionStatus", DATE)
    entries = []
    for row in rows:
        label = row.pop("supportLabel")
        sources = [cite(REPORTING_DOC, row["code"], DATE), binding]
        if label:
            sources.append(cite(SUPPORT, label, DATE))
        entries.append({**SCOPE, "field": FIELD, **row, "errorKind": "gateway_state", "audience": "merchant",
                        "cardStatus": "unknown", "rules": [], "sources": sources})
    return entries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream-dir", type=Path, help="Read reviewed inputs from a local source cache")
    parser.add_argument("--check", action="store_true", help="Compare these assignments with the bundled catalog")
    args = parser.parse_args()
    try:
        entries = build(args.upstream_dir)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
            profile, = [row for row in catalog["processors"] if all(row[k] == v for k, v in SCOPE.items())]
            actual = [row for row in catalog_entries(catalog) if all(row[k] == v for k, v in SCOPE.items()) and row["field"] == FIELD]
            if (actual != entries or profile["fields"].get(FIELD) != len(entries)
                    or profile["codePatterns"].get(FIELD) != PATTERN):
                raise ValueError("The bundled field differs from the reviewed build")
            print(f"Verified {len(entries)} Authorize.net reporting statuses.")
        else:
            print(json.dumps(entries, indent=2, ensure_ascii=False))
    except (KeyError, IndexError, OSError, ValueError, ElementTree.ParseError) as error:
        parser.exit(1, f"Unable to regenerate Authorize.net reporting statuses: {error}\n")


if __name__ == "__main__":
    main()
