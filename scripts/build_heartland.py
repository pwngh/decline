"""Rebuild the sourced Heartland US Portico SOAP response fields."""
import argparse
from catalog_format import catalog_collection
import hashlib
import json
from pathlib import Path
import re
from urllib.request import urlopen
from xml.etree import ElementTree as XML

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {"processor": "heartland", "api": "portico-soap-v1"}
HEADER = "Header.GatewayRspCode"
STATUS = "CheckQuery.TransactionStatus"
SCHEMA_DOC = "https://cert.api2.heartlandportico.com/gateway/porticosoapschema/build/default/PosGateway_xsd~"
XSD = "https://cert.api2.heartlandportico.com/Hps.Exchange.PosGateway/PosGatewayService.asmx?schema=schema1"
RUBY = "hps/heartland-ruby/blob/fe58db2fa3c8b955b8ba6f482ce86d859475ac20/lib/hps/infrastructure/"
NODE = "hps/heartland-nodejs/blob/3e9c216007d037e281a7e1c39a50aee1492460f7/lib/"
SOURCES = {
    "portico.xsd": (XSD, "95f7a89e5a78fcc0b81212efcc12ce021f9a1bb5437673db38588198f7d666b1"),
    "exceptions.json": (RUBY + "exceptions.json", "1d5e86005a41c974130329ac4b8cc27b570461741cacd0e3e3e0677abc2c91ea"),
    "header.rb": (RUBY + "hps_gateway_response_validation.rb", "35fd80754f16600da94eb8478b3c9e5236cce3b049cdd23c7e845e1f3d5c78e6"),
    "exceptions.js": (NODE + "infrastructure/exception-mapper.js", "c2bb76f230a65baf2dd21ce4912a5cff7c37ac1d98982768396d582991b53d1b"),
    "credit.js": (NODE + "services/secure-submit/hps-credit-service.js", "3deb8674812c6449b8f308425abd872d1a16cd6d39d7aac5dc52d9a20df6ade3"),
}
# Canonical decimal strings for xs:int, including the asymmetric negative limit.
INT32 = ("0|-?[1-9][0-9]{0,8}|-?(?:1[0-9]{9}|20[0-9]{8}|21[0-3][0-9]{7}|214[0-6][0-9]{6}|"
         "2147[0-3][0-9]{5}|21474[0-7][0-9]{4}|214748[0-2][0-9]{3}|2147483[0-5][0-9]{2}|"
         "21474836[0-3][0-9]|214748364[0-7])|-2147483648")
NS = {"x": "http://www.w3.org/2001/XMLSchema"}
HEADER_ROWS = {
    "-2": (221, "merchant_config", "merchant_config", "developer", "fix_merchant_setup",
           "Portico could not authenticate the integration. Verify the configured gateway credentials."),
    "0": (8, "request_ok", "gateway_state", "merchant", "inspect_response",
          "Portico processed the request. Read the transaction result for its outcome. For a credit authorization or sale, check the issuer response."),
    "1": (230, "gateway_error", "gateway_error", "merchant", "check_status_first",
          "Portico reported a gateway error. Check the original transaction’s status before submitting it again."),
    "3": (238, "invalid_request", "gateway_rejection", "merchant", "fix_request",
          "Portico could not use the original transaction referenced by this request. Verify the transaction and its reference."),
    "5": (247, "request_error", "gateway_state", "merchant", "check_status_first",
          "This operation requires an open batch. Check the merchant’s batch state."),
    "12": (257, "invalid_request", "gateway_rejection", "developer", "fix_request",
           "Portico rejected the CPC data. Check the supplementary purchase details in the request."),
    "13": (268, "invalid_request", "gateway_rejection", "developer", "fix_request",
           "The SecureSubmit Ruby and Node SDKs identify invalid card data for this gateway response. Check the card fields submitted for this operation."),
    "14": (278, "invalid_card", "gateway_rejection", "customer", "reverify_card",
           "The card number failed gateway validation. Ask the customer to check their payment details in the secure checkout."),
    "30": (288, "timeout_or_unknown", "communication_error", "merchant", "check_status_first",
           "Portico timed out. Reconcile the original transaction and any reversal the integration already issued."),
}
CHECK_ROWS = {
    "RequestReceived": ("transaction_pending", "check_status_first",
                        "The check processor received the request. Check the transaction again for its processing outcome."),
    "Processed": ("processing_complete", "check_status_first",
                  "The check processor reports that it processed the transaction. Reconcile settlement separately."),
    "Returned": ("payment_returned", "inspect_response",
                 "The check processor reports a return. Review the transaction’s return details for the reason."),
    "Voided": ("voided", "inspect_response",
               "The check processor reports that the transaction was voided. Match the void to the original payment."),
    "Refunded": ("refunded", "inspect_response",
                 "The check processor reports a refund. Reconcile it against the original payment."),
    "Reinitiated": ("payment_reinitiated", "check_status_first",
                    "The check processor already shows another initiation. Check that attempt’s status before taking further action."),
    "Rejected": ("transaction_unsuccessful", "inspect_response",
                 "The check processor rejected the transaction. Review any accompanying response information for the cause."),
}


def read(name, directory):
    path, digest = SOURCES[name]
    if directory is not None:
        raw = (directory / name).read_bytes()
    else:
        url = path if path.startswith("https:") else "https://raw.githubusercontent.com/" + path.replace("/blob/", "/")
        with urlopen(url, timeout=30) as response:
            raw = response.read()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Reviewed source changed: {name}")
    return raw.decode()


def cite(url, token):
    return {"url": url, "checkedAt": "2026-12-03", "quote": token}


def sdk_line(sources, name, line, token, end=None):
    if not any(token in text for text in sources[name].splitlines()[line - 1:end or line]):
        raise ValueError(f"Missing {token} at {name}:{line}")
    anchor = f"#L{line}-L{end}" if end else f"#L{line}"
    return cite(f"https://github.com/{SOURCES[name][0]}{anchor}", token)


def entry(field, code, reason, kind, audience, action, meaning, refs):
    return {**SCOPE, "field": field, "code": code, "processorText": meaning, "reason": reason, "errorKind": kind,
            "audience": audience, "cardStatus": "unknown", "baseAction": action, "rules": [], "sources": refs}


def header_entries(sources, version):
    header_code = version.find("x:complexType/x:sequence/x:element[@name='Header']/"
                               "x:complexType/x:sequence/x:element[@name='GatewayRspCode']", NS)
    if header_code is None or header_code.get("type") != "xs:int" or header_code.get("minOccurs") != "1":
        raise ValueError("Expected the Portico response header to contain an xs:int GatewayRspCode")
    mappings = json.loads(sources["exceptions.json"])["exception_mappings"]
    ruby = [row for row in mappings if row.get("category") == "gateway"]
    node = [json.loads(block) for block in re.findall(r'\{[^{}]*"category": "gateway"[^{}]*\}', sources["exceptions.js"])]
    for table in (ruby, node):
        if sorted(code for row in table for code in row["exception_codes"]) != sorted(HEADER_ROWS.keys() - {"0"}):
            raise ValueError("The SDK gateway exception inventory differs from the review")
        card_data, = [row for row in table if "13" in row["exception_codes"]]
        if (card_data["param"], card_data["mapping_code"]) != ("card", "invalid_card_data"):
            raise ValueError("Expected SecureSubmit to classify gateway 13 as invalid card data")
    binding = sdk_line(sources, "header.rb", 4, "GatewayRspCode")
    issuer = sdk_line(sources, "credit.js", 741, "b.RspCode")
    timeout = sdk_line(sources, "credit.js", 756, "reverseWithTransactionId")
    rows = []
    for code, (line, *guidance) in HEADER_ROWS.items():
        evidence = sdk_line(sources, "header.rb" if code == "0" else "exceptions.json", line, f'"{code}"')
        refs = [evidence, binding]
        if code == "0":
            refs.extend([sdk_line(sources, "credit.js", 753, "responseCode !== 0"), issuer])
        elif code == "13":
            refs = [sdk_line(sources, "exceptions.json", 265, "invalid_card_data", 272),
                    sdk_line(sources, "exceptions.js", 131, "invalid_card_data", 136), binding]
        elif code == "30":
            refs.append(timeout)
        rows.append(entry(HEADER, code, *guidance, refs))
    return rows


def check_entries(schema, version):
    operation = version.find("x:complexType/x:sequence/x:element[@name='Transaction']/"
                             "x:complexType/x:sequence/x:choice/x:element[@name='CheckQuery']", NS)
    status = schema.find("x:complexType[@name='PosCheckQueryRspType']/x:sequence/x:element[@name='TransactionStatus']", NS)
    if (operation is None or operation.get("type") != "tns:PosCheckQueryRspType" or status is None
            or status.get("type") != "tns:CheckTransactionStatus" or status.get("minOccurs") != "0"):
        raise ValueError("Unexpected CheckQuery response status binding")
    enum = schema.findall("x:simpleType[@name='CheckTransactionStatus']/x:restriction[@base='xs:string']/x:enumeration", NS)
    values = [value.attrib["value"] for value in enum]
    if values != list(CHECK_ROWS):
        raise ValueError("CheckQuery status values differ from the review")
    field = cite(SCHEMA_DOC + "c-PosCheckQueryRspType.html", "TransactionStatus")
    rows = []
    for code in values:
        reason, action, meaning = CHECK_ROWS[code]
        enum_page = SCHEMA_DOC + "s-CheckTransactionStatus.html#:~:text=" + code
        rows.append(entry(STATUS, code, reason, "gateway_state", "merchant", action, meaning,
                          [cite(enum_page, code), field]))
    return rows


def generate(directory):
    sources = {name: read(name, directory) for name in SOURCES}
    schema = XML.fromstring(sources["portico.xsd"])
    version = schema.find("x:element[@name='PosResponse']/x:complexType/x:sequence/x:element[@name='Ver1.0']", NS)
    if version is None or schema.get("targetNamespace") != "http://Hps.Exchange.PosGateway":
        raise ValueError("Missing Portico Ver1.0 SOAP response")
    headers = header_entries(sources, version)
    statuses = check_entries(schema, version)
    profile = {**SCOPE, "fields": {HEADER: len(headers), STATUS: len(statuses)},
               "codePatterns": {HEADER: INT32, STATUS: "[A-Za-z]+"}}
    return {"processors": [profile], "entries": headers + statuses}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream-dir", type=Path, help="Directory containing the pinned inputs named in SOURCES")
    parser.add_argument("--check", action="store_true", help="Compare the reviewed source build to the bundled profile")
    args = parser.parse_args()
    result = generate(args.upstream_dir)
    if args.check:
        catalog = json.loads((ROOT / "data/catalog.json").read_text())
        for key, group in result.items():
            if [r for r in catalog_collection(catalog, key) if all(r.get(k) == v for k, v in SCOPE.items())] != group:
                raise SystemExit(f"Heartland {key} differ from the reviewed build")
        print(f"Verified {len(result['entries'])} Portico assignments.")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
