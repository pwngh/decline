"""Verify selected Authorize.net codes against their historical response fields."""
import argparse
from catalog_format import catalog_collection
from collections import defaultdict
import csv
import hashlib
from io import BytesIO
import json
from pathlib import Path
import re
import sys

from pypdf import PdfReader

from build_authorizenet import ROOT, cite, read_input, read_source, ref, wire_index

CP = "card-present-nvp"
CP_RESPONSE = "Response Code"
CP_REASON = "Reason Code"
SIM = "sim-hosted"
EMV = "in-person-emv"
ADC = "adc-relay-v3"
ARB = "arb-xml-2007-02"
ARB_RESULT = "messages/resultCode"
EMV_SDKS = (
    ("android", "ccfc0757450eae6e4387bb0b461595e8f09650a2", "8ccbcf5bf323509cf588405869f643bf6501c7f153880fbc787820b4dd629c8d"),
    ("ios", "4e79ad2435f2605dd6e43e307aeabde9296b577d", "28900bb99544e945b8d486861bbf228e7a4311095966f720e305608eaa18de8c"),
)
ARB_GUIDE = "https://web.archive.org/web/20070216083655id_/http://www.authorize.net:80/support/ARB_guide.pdf"
ADC_GUIDE = "https://health.uconn.edu/information-technology/wp-content/uploads/sites/45/2015/10/09inauth.pdf"
SIM_GUIDE = "https://www.authorize.net/content/dam/anet-redesign/documents/SIM_guide.pdf"
CP_GUIDE = "https://web.archive.org/web/20131010181037id_/http://www.authorize.net/support/CP_guide.pdf"
CP_PHP = "https://github.com/AuthorizeNet/sdk-php/blob/0748cc272092883ccfb07f068b15f3c18c266ecb/lib/AuthorizeNetCP.php"
CP_REASON_NOTES_DIGEST = "5ae3f113274ed27035ecf5fdf3256634346ae3ee5d5ee561b7a732df7b0a8225"


def pinned(name, url, digest, directory):
    raw = read_input(name, url, directory)
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Unexpected content for {name}")
    return raw


def raw_url(blob):
    return blob.replace("github.com/", "raw.githubusercontent.com/").replace("/blob/", "/")


def pdf_rows(pages, guide, selected, field_source):
    sources = {}
    for page, codes in selected.items():
        assignments = re.findall(r"^3 +([0-9]+) ", pages[page - 1].extract_text(), re.MULTILINE)
        for code in codes:
            if assignments.count(code) != 1 or code in sources:
                raise ValueError(f"Cannot verify reason {code} on page {page}")
            sources[code] = [cite(f"{guide}#page={page}", code), field_source]
    return sources


def card_present_outcomes(pages):
    field_table = pages[33].extract_text()
    response_field, = re.findall(r"^2 Response Code (.*?)^3 Reason Code ", field_table, re.MULTILINE | re.DOTALL)
    field_values = re.findall(r"^([0-9]+) = (.+?)\s*$", response_field, re.MULTILINE)
    response_table = pages[37].extract_text().rsplit("Response Codes\n", 1)[1]
    responses = [(code, " ".join(description.split()))
                 for code, description in re.findall(r"^([0-9]+) (.+)$", response_table, re.MULTILINE)]
    reviewed_responses = [("1", "This transaction has been approved."),
                          ("2", "This transaction has been declined."),
                          ("3", "There has been an error processing this transaction."),
                          ("4", "This transaction is being held for review.")]
    if (field_values != [("1", "Approved"), ("2", "Declined"), ("3", "Error"), ("4", "Held for Review")]
            or responses != reviewed_responses):
        raise ValueError("Review the Card-Present overall response codes")

    reason_table = pages[38].extract_text()
    reasons = re.findall(r"^([0-9]+) +([0-9]+) +(.*?)(?=^[0-9]+ +[0-9]+ |\Z)",
                         reason_table, re.MULTILINE | re.DOTALL)[:4]
    reviewed_pairs = [("1", "1", "approved"), ("2", "2", "declined"),
                      ("2", "3", "declined"), ("2", "4", "declined")]
    notes = []
    for row, expected in zip(reasons, reviewed_pairs, strict=True):
        response, reason, description = row
        expected_response, expected_reason, outcome = expected
        response_text, period, note = " ".join(description.split()).partition(".")
        if ((response, reason) != (expected_response, expected_reason)
                or response_text + period != f"This transaction has been {outcome}."):
            raise ValueError("Review the first four Card-Present reason codes and their overall response codes")
        notes.append(note.strip())
    # The approval has no note. The other notes identify issuer decline, referral and a lost or stolen card.
    if hashlib.sha256("\n".join(notes).encode()).hexdigest() != CP_REASON_NOTES_DIGEST:
        raise ValueError("Review the issuer notes for the first four Card-Present reason codes")

    response_source = cite(f"{CP_GUIDE}#page=34", "2 Response Code")
    reason_source = cite(f"{CP_GUIDE}#page=34", "3 Reason Code")
    response_sdk = cite(f"{CP_PHP}#L171", "response_code")
    reason_sdk = cite(f"{CP_PHP}#L172", "response_reason_code")
    return ({code: [cite(f"{CP_GUIDE}#page=38", code), response_source, response_sdk] for code, _ in responses},
            {reason: [cite(f"{CP_GUIDE}#page=39", reason), reason_source, reason_sdk] for _, reason, _ in reasons})


def card_present(directory):
    pdf = pinned("CP_guide.pdf", CP_GUIDE, "e02becbf10d79c2356a3c6c6f8ffd23cbca0fca1da1adbc898b623efb3ed8308", directory)
    pages = PdfReader(BytesIO(pdf)).pages
    if "x_response_format is set to “1,”" not in pages[32].extract_text() or "3 Reason Code" not in pages[33].extract_text():
        raise ValueError("The Card-Present guide does not bind field 3 to the delimited response")
    sdk = pinned("AuthorizeNetCP.php", raw_url(CP_PHP), "1de3fa12ca029ca8bd000a49d27e35acfb7bb295880cb2d1b184251cb24df06a", directory)
    sdk_lines = sdk.splitlines()
    if (b"$this->response_code = $this->_response_array[1];" != b" ".join(sdk_lines[170].split())
            or b"$this->response_reason_code = $this->_response_array[2];" not in sdk_lines[171]):
        raise ValueError("Unexpected Card-Present PHP field decoder")
    selected = {43: ("84", "85"), 44: ("86", "87", "88", "89", "90"), 46: ("185",)}
    rows = pdf_rows(pages, CP_GUIDE, selected, cite(f"{CP_GUIDE}#page=34", "3 Reason Code"))
    for sources in rows.values():
        sources.append(cite(f"{CP_PHP}#L170-L173", "response_reason_code"))
    if "x_response_format is set to “0,”" not in pages[35].extract_text() or "XML as follows" not in pages[35].extract_text():
        raise ValueError("Unexpected XML response format in the Card-Present guide")
    rows["86"].extend([cite(f"{CP_GUIDE}#page=33", "x_response_format"), cite(f"{CP_GUIDE}#page=36", "x_response_format")])
    responses, reasons = card_present_outcomes(pages)
    return responses, {**rows, **reasons}


def adc_relay(directory):
    pdf = pinned("09inauth.pdf", ADC_GUIDE, "5debd14a94903f96616700599e1bfab11ff71f26139df8126092a8be222abd78", directory)
    pages = PdfReader(BytesIO(pdf)).pages
    version, relay, appendix = [" ".join(pages[i].extract_text().split()) for i in (16, 19, 21)]
    if ("In Authorize.Net Version 3.0" not in version or "ADC Relay Response method" not in relay
            or "will return an HTML form POST" not in relay
            or "x_response_reason_ code A code representing more details" not in relay
            or "obtained from Authorize.Net" not in appendix or "Response Subcode, a Response Reason Code" not in appendix):
        raise ValueError("Review the ADC v3 relay field and reason table attribution")
    sources = {}
    field_source = cite(f"{ADC_GUIDE}#page=20", "x_response_reason_code")
    for page in (24, 25):
        body = pages[page - 1].extract_text().split("Response Reason Text Notes", 1)[1]
        # Table entries start with a code and a capitalized response. Wrapped lines can start with "5 minutes."
        for code in re.findall(r"^([0-9]+) (?=[A-Z])", body, re.MULTILINE):
            if code in sources:
                raise ValueError(f"Duplicate ADC v3 reason {code} on page {page}")
            sources[code] = [cite(f"{ADC_GUIDE}#page={page}", code), field_source]
    if list(sources) != [str(n) for n in range(1, 36)]:
        raise ValueError("Review the ADC v3 response reason inventory")
    return sources


def arb_responses(directory):
    pdf = pinned("ARB_2007_guide.pdf", ARB_GUIDE, "0fa332cbdc674321b4b512aaed5cb3c33d0f9ae1f7fa4ea676eb4601b2a1b983", directory)
    pages = PdfReader(BytesIO(pdf)).pages
    schedule, success, error, table, reasons = [" ".join(pages[i].extract_text().split()) for i in (8, 15, 16, 17, 18)]
    if ("payment schedule and total occurrences may not exceed three years" not in schedule
            or '<ErrorResponse xmlns="AnetApi/xml/v1/schema/AnetApiSchema.xsd">' not in error
            or "<messages> <resultCode>Error</resultCode> <message> <code>E00003</code>" not in error
            or "Error Codes The following table lists the common error codes" not in table
            or "E00023 The subscription duration cannot exceed three years." not in reasons):
        raise ValueError("Review the February 2007 ARB schedule, XML error response and common error table")
    if ('<ARBCreateSubscriptionResponse xmlns="AnetApi/xml/v1/schema/AnetApiSchema.xsd">' not in success
            or "<messages> <resultCode>Ok</resultCode> <message> <code>I00001</code>" not in success
            or "ARBUpdateSubscriptionResponse and ARBCancelSubscriptionResponse are the same as ARBCreateSubscriptionResponse" not in error
            or "output elements for an error response to any of the requested API methods" not in error):
        raise ValueError("Review the February 2007 ARB success and error envelopes")
    field_source = cite(f"{ARB_GUIDE}#page=17", "<message>")
    sources = {}
    for page in (18, 19):
        for code in re.findall(r"^(E[0-9]{5})\b", pages[page - 1].extract_text(), re.MULTILINE):
            if code in sources:
                raise ValueError(f"Duplicate ARB error {code} on page {page}")
            sources[code] = [cite(f"{ARB_GUIDE}#page={page}", code), field_source]
    if list(sources) != [f"E{n:05d}" for n in range(1, 39)]:
        raise ValueError("Review the February 2007 ARB error inventory")
    if "for credit card subscriptions." not in reasons:
        raise ValueError("Review the continuation of the E00021 row on page 19")
    identity_fields = " ".join(pages[10].extract_text().split())
    if ("Wells Fargo SecureSource program, the payment method is bank account, AND tax ID is blank" not in identity_fields
            or "payment method is bank account AND driver’s license information is blank" not in identity_fields):
        raise ValueError("Review the bank-account identification requirements for E00019")
    sources["E00019"].append(cite(f"{ARB_GUIDE}#page=11", "Wells Fargo SecureSource"))
    sources["E00021"].append(cite(f"{ARB_GUIDE}#page=19", "for credit card subscriptions."))
    sources["E00023"].append(cite(f"{ARB_GUIDE}#page=9", "total occurrences"))
    other_methods = cite(f"{ARB_GUIDE}#page=17", "ARBCancelSubscriptionResponse")
    sources["I00001"] = [cite(f"{ARB_GUIDE}#page=16", "<code>I00001</code>"), other_methods]
    results = {"Ok": [cite(f"{ARB_GUIDE}#page=16", "<resultCode>Ok</resultCode>"), other_methods],
               "Error": [cite(f"{ARB_GUIDE}#page=17", "<resultCode>Error</resultCode>")]}
    return sources, results


def sim_hosted(directory):
    pdf = pinned("SIM_guide.pdf", SIM_GUIDE, "f426630ab9c01dc7ede2a46e4204b17a206e4cb658cd391d8eed599003acf294", directory)
    pages = PdfReader(BytesIO(pdf)).pages
    field_table = pages[67].extract_text()
    if ("Table 17 Fields in the Payment Gateway Response" not in field_table
            or "x_response_reason_code" not in "".join(field_table.split())
            or "SIM Relay Response" not in pages[75].extract_text()
            or "Table 20 Response Reason Codes" not in pages[87].extract_text()
            or not re.search(r"x_response_reason_code +1\|1", pages[88].extract_text())):
        raise ValueError("Unexpected SIM relay field or response reason table")
    return pdf_rows(pages, SIM_GUIDE, {88: ("312", "313")}, cite(f"{SIM_GUIDE}#page=68", "x_response_reason_code"))


def in_person(directory):
    tables = []
    for platform, revision, digest in EMV_SDKS:
        blob = f"https://github.com/AuthorizeNet/inperson-sdk-{platform}/blob/{revision}/README.md"
        raw = pinned(f"inperson-{platform}.md", raw_url(blob), digest, directory)
        lines = raw.decode().splitlines()
        header = lines.index("Field Order | Response Code | Response Reason Code | Text")
        table = {}
        for index in range(header + 2, len(lines)):
            if not lines[index].strip():
                break
            match = re.fullmatch(r"3 \| 2 \| ([0-9]{3})\s*\| .+", lines[index])
            if not match or match[1] in table:
                raise ValueError(f"Unexpected reason row in the {platform} field table")
            code = match[1]
            table[code] = cite(f"{blob}#L{header + 1}-L{index + 1}", code)
        tables.append(table)
    android, ios = tables
    if not android or android.keys() != ios.keys():
        raise ValueError("The two In-Person SDKs disagree on the published reason codes")
    return {code: [source, ios[code]] for code, source in android.items()}


def generate(directory):
    arb_messages, arb_results = arb_responses(directory)
    cp_responses, cp_reasons = card_present(directory)
    fields = [
        (CP, CP_REASON, "[0-9]{1,3}", cp_reasons),
        (CP, CP_RESPONSE, "[0-9]", cp_responses),
        (SIM, "x_response_reason_code", "[0-9]{1,3}", sim_hosted(directory)),
        (EMV, "Response Reason Code", "[0-9]{3}", in_person(directory)),
        (ADC, "x_response_reason_code", "[0-9]{1,2}", adc_relay(directory)),
        (ARB, "messages/message/code", "[EI][0-9]{5}", arb_messages),
        (ARB, ARB_RESULT, "Ok|Error", arb_results),
    ]
    profiles, assignments = {}, {}
    fields_by_code = defaultdict(list)
    for api, field, pattern, codes in fields:
        profile = profiles.setdefault(api, {"processor": "authorize.net", "api": api, "fields": {}, "codePatterns": {}})
        profile["fields"][field] = len(codes)
        profile["codePatterns"][field] = pattern
        for code, evidence in codes.items():
            assignments[api, field, code] = evidence
            fields_by_code[api, code].append(field)
    decoder = wire_index(read_source("badu-errors.go", directory))
    with (ROOT / "scripts/anet_legacy.tsv").open(encoding="utf-8", newline="") as src:
        reviewed = list(csv.DictReader(src, delimiter="\t"))
    with (ROOT / "scripts/anet_cp_outcomes.tsv").open(encoding="utf-8", newline="") as src:
        reviewed.extend({"api": CP, **row} for row in csv.DictReader(src, delimiter="\t"))
    entries = []
    used = set()
    for row in reviewed:
        api, code = row["api"], row["code"]
        field = row.pop("field", None)
        if field is None:
            candidates = fields_by_code[api, code]
            if len(candidates) != 1:
                raise ValueError(f"Specify the response field for {api} code {code}")
            field = candidates[0]
        key = api, field, code
        if key in used or key not in assignments:
            raise ValueError(f"Duplicate or unsupported assignment {api}/{field}/{code}")
        used.add(key)
        evidence = assignments[key]
        if field not in {ARB_RESULT, CP_RESPONSE}:
            if code not in decoder:
                raise ValueError(f"Independent decoder has no such identifier: {code}")
            evidence = [*evidence, cite(ref("badu-errors.go", decoder[code]), f'"{code}"')]
        entries.append({"processor": "authorize.net", "field": field, **row, "cardStatus": "unknown", "rules": [],
                        "sources": evidence})
    if used != assignments.keys():
        raise ValueError("The reviewed rows differ from the field-specific sources")
    return {"processors": list(profiles.values()), "entries": entries}


def canonical(row):
    return json.dumps(row, ensure_ascii=False, sort_keys=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream-dir", type=Path, help="Read the named source inputs locally")
    parser.add_argument("--check", action="store_true", help="Compare with the published profile entries")
    args = parser.parse_args()
    try:
        result = generate(args.upstream_dir)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
            apis = {p["api"] for p in result["processors"]}
            for key in result:
                scoped = [r for r in catalog_collection(catalog, key) if r["processor"] == "authorize.net" and r["api"] in apis]
                # The indexed catalog groups entries by field. Compare the rows without their order.
                if sorted(map(canonical, result[key])) != sorted(map(canonical, scoped)):
                    raise ValueError(f"Published {key} differ from the reviewed protocol sources")
            fields = sum(len(p["fields"]) for p in result["processors"])
            print(f"Verified {len(result['entries'])} Authorize.net assignments in {fields} historical response fields.")
        else:
            print(json.dumps(result, indent=2, ensure_ascii=False))
    except (OSError, ValueError) as error:
        parser.exit(1, f"Cannot verify historical Authorize.net codes: {error}\n")


if __name__ == "__main__":
    main()
