"""Reproduce reviewed Authorize.net rows from public, pinned implementations."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
DATE = "2026-12-03"
SIMPLEGEO = "simplegeo/authorize", "7135f3ccc1a9a12ea7557a7033f30bf228b99cd3"
BADU = "badu/authorize.net", "bb8dda0e1d9156ebb77f7db414cc4036d6153e69"
JAVA = "AuthorizeNet/sdk-java", "8ff2789a64f8e4c09f628164edacffafb6e4a116"
PERL = "gitpan/Business-OnlinePayment-AuthorizeNet-AIM-ErrorCodes", "4bf7f9692cc249f20a55a5feeee94fc68bfe4f84"
GOX = "gox-ai/two-minute-billing", "c5815054e22b7aece06c54795b4956b55eec45eb"
FILES = {
    "gox-fixtures.ts": (*GOX, "scripts/conformance/fixtures/authorizenet.ts", "b591a8285cd82b833019d5c501e8e5486a1177d4a3eed5579a518005b0f08e5d"),
    "gox-adapter.ts": (*GOX, "src/providers/authorizenet.ts", "f26405563a09202108098789e8b9b4b37ab80802f685fb10a5f107cc8ec5897d"),
    "badu-mobile.go": (*BADU, "mobile.go", "07a9459dfe3309ebc26c0e4e0f5f97f503771f48e04bf5f67c54c37b9d0140be"),
    "badu-response.go": (*BADU, "response.go", "430c9f71d43c04012d489d00e3b425ef0cd651008c5fe25e9657f70388d8f839"),
    "badu-errors.go": (*BADU, "errors.go", "82b5bc67fe8b8b34730a79784f3dbf811eeec6c0f2122a0c3110b8f846db9118"),
    "badu-payment.go": (*BADU, "payment.go", "78cd1e06dbac909e76f6147523b6bdd89e4d6225f490f8c96bddf6812a18a3b3"),
    "java-8ff2789-ResponseReasonCode.java": (*JAVA, "src/main/java/net/authorize/ResponseReasonCode.java", "4faf529bbd49f3f3c24634a8b9a76cd133075dd1eb739c128c575ca95bd8e7b2"),
    "cpan-errors.pm": (*PERL, "lib/Business/OnlinePayment/AuthorizeNet/AIM/ErrorCodes.pm", "13ec25dd130cdc971b30f54c09b7912df7da2c06116ab427827b32c5462e3df8"),
    "simple-geo-responses.py": (*SIMPLEGEO, "authorize/responses.py", "d98cf26c42c64b8cd7119e0d88341ab249a7226f48a7d79703f5e455f84edc42"),
    "simple-geo-arb.py": (*SIMPLEGEO, "authorize/arb.py", "ac37dfec30a98d288498710494b8378e1d4dc7ec3c542058359465d99c331b0a"),
}
ERROR = "transactionResponse.errors[].errorCode"
MESSAGE = "transactionResponse.messages[].code"
REPORTING = "transaction.responseReasonCode"
REPORTING_DOC = "https://developer.authorize.net/api/reference/index.html#transaction-reporting-get-transaction-details"
REPORTING_EXCLUSIONS = {"0", "32", "84", "85", "86", "87", "88", "89", "90", "185"}
ENVELOPE = "messages.message[].code"
ARB_FIXTURE = "https://github.com/stymiee/authnetjson/blob/05ba850df3a2b9d5c92f78bd5ffa5dc0b99ec27e/tests/Authnetjson/AuthnetJsonArbTest.php#L135-L139"


def read_source(name, directory):
    repo, revision, path, digest = FILES[name]
    if directory:
        data = (directory / name).read_bytes()
    else:
        with urlopen(f"https://raw.githubusercontent.com/{repo}/{revision}/{path}", timeout=30) as response:
            data = response.read()
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected content for pinned {name}")
    return data.decode().splitlines()


def ref(name, lines):
    repo, revision, path, _ = FILES[name]
    return f"https://github.com/{repo}/blob/{revision}/{path}#L{lines}"


def cite(url, token):
    return {"url": url, "checkedAt": DATE, "quote": token}


def arb_index(sources):
    table = sources["simple-geo-responses.py"]
    methods = sources["simple-geo-arb.py"]
    start = table.index("_arb_response_codes = [")
    end = table.index("]", start)
    if "resp.arb_map" not in methods[41] or "populate(arb_map, _arb_response_codes)" not in table:
        raise ValueError("Unexpected subscription response lookup")
    index = {}
    for line in range(start + 1, end):
        match = re.match(r"    \['([EI][0-9]{5})'", table[line])
        if match:
            code = match[1]
            if code in index:
                raise ValueError(f"Duplicate subscription code {code}")
            index[code] = [cite(ref("simple-geo-responses.py", line + 1), code),
                           cite(ref("simple-geo-arb.py", "29-L42"), "resp.arb_map"),
                           cite(ARB_FIXTURE, "message")]
    existing = {f"E{n:05}" for n in (*range(1, 20), 27, 29, 37)}
    if len(index) != 37 or not existing <= index.keys():
        raise ValueError("Unexpected ARB registry inventory")
    return {code: citations for code, citations in index.items() if code not in existing}


def wire_index(source):
    codes = {}
    for i, line in enumerate(source[:-1]):
        match = re.fullmatch(r'\s*case "([0-9]+|[EI][0-9]{5})":', line)
        if not match:
            continue
        code = match[1]
        enum = f"Err{code}" if code.isdigit() else code
        if code in codes or source[i + 1].strip() != f"*e = {enum}":
            raise ValueError(f"Unexpected JSON code decoder assignment at {code}")
        codes[code] = i + 1
    return codes


def reporting_indexes(sources):
    wire = wire_index(sources["badu-errors.go"])
    report = sources["badu-payment.go"]
    if 'json:"responseReasonCode"' not in report[506] or 'json:"transaction,omitempty"' not in report[550]:
        raise ValueError("Unexpected transaction reporting field")
    java = {}
    for line, value in enumerate(sources["java-8ff2789-ResponseReasonCode.java"], 1):
        match = re.match(r"\s*(RRC_\d+_(\d+))\(ResponseCode\.\w+,\s*(\d+)\s*,", value)
        if match:
            symbol, code, argument = match.groups()
            if code != argument or code in java:
                raise ValueError(f"Duplicate or ambiguous numeric reason {code}")
            java[code] = cite(ref("java-8ff2789-ResponseReasonCode.java", line), symbol)
    if len(java) != 192 or not REPORTING_EXCLUSIONS <= java.keys():
        raise ValueError("Historical reporting enum inventory changed")
    perl = {}
    for line, value in enumerate(sources["cpan-errors.pm"], 1):
        match = re.match(r"\s*'(\d+)'\s*=>\s*\{", value)
        if match:
            code = match[1]
            if code in perl:
                raise ValueError(f"Duplicate reason code {code} in Perl lookup")
            perl[code] = cite(ref("cpan-errors.pm", line), code)
    if len(perl) != 178:
        raise ValueError("AIM lookup inventory changed")
    indexes = {}
    for family, assigned in (("reporting", java.keys() - REPORTING_EXCLUSIONS), ("reporting_perl", perl.keys() - java.keys())):
        rows = {}
        for code in assigned:
            if code not in wire:
                raise ValueError(f"Reason absent from independent JSON decoder: {code}")
            historical = java[code] if family == "reporting" else perl[code]
            rows[code] = [cite(ref("badu-errors.go", wire[code]), f'"{code}"'), historical,
                          cite(REPORTING_DOC, "responseReasonCode")]
            if code == "3":
                rows[code].append(cite("https://developer.authorize.net/api/reference/responseCodes.html?code=3", "referral"))
        indexes[family] = rows
    return indexes


def mobile_index(sources):
    wire = wire_index(sources["badu-errors.go"])
    mobile = sources["badu-mobile.go"]
    response = sources["badu-response.go"]
    if (mobile[40].strip() != "ANetApiResponse" or mobile[47].strip() != "ANetApiResponse"
            or any(tag not in response[i] for i, tag in (
                (8, 'json:"code"'), (15, 'json:"message"'), (20, 'json:"messages"')))):
        raise ValueError("Unexpected mobile API response binding")
    codes = ("I00005", "I00006", "E00054", "E00055", "E00056", "E00057", "E00058")
    return {code: [cite(ref("badu-errors.go", wire[code]), f'"{code}"'),
                   cite(ref("badu-mobile.go", "40-L49"), "ANetApiResponse"),
                   cite("https://developer.authorize.net/api/reference/features/errorandresponsecodes.html", code)]
            for code in codes}


def adapter_indexes(sources):
    adapter, fixtures = sources["gox-adapter.ts"], sources["gox-fixtures.ts"]
    if ("OUTCOME_UNKNOWN_REASONS.has(err.errorCode)" not in adapter[521]
            or 'errors: [{ errorCode: "2"' not in fixtures[251]
            or 'messages: [{ code: "310"' not in fixtures[362]):
        raise ValueError("Unexpected adapter or fixture field")
    match = re.fullmatch(r'const OUTCOME_UNKNOWN_REASONS = new Set\(\[(.+)\]\);', adapter[95])
    if not match:
        raise ValueError("Missing adapter outcome-unknown code set")
    errors = {n: [cite(ref("gox-adapter.ts", "91-L96"), f'"{n}"'),
                  cite(ref("gox-adapter.ts", "520-L523"), "OUTCOME_UNKNOWN_REASONS.has(err.errorCode)")]
              for n in re.findall(r'"([0-9]+)"', match[1])}
    errors["2"] = [cite(ref("gox-fixtures.ts", "249-L254"), 'errorCode: "2"'),
                   cite("https://github.com/magento/magento2/issues/22373", '"errorCode":"2"')]
    messages = {"310": [cite(ref("gox-fixtures.ts", "354-L364"), 'code: "310"'),
                        cite(ref("gox-adapter.ts", 1895), "message 310")]}
    for rows in (errors, messages):
        for n, citations in rows.items():
            citations.append(cite("https://developer.authorize.net/api/reference/responseCodes.html?code=" + n, n))
    return {"error": errors, "message": messages}


def generate(directory):
    sources = {name: read_source(name, directory) for name in FILES}
    fields = {"error": ERROR, "message": MESSAGE, "mobile": ENVELOPE, "arb": ENVELOPE, "reporting": REPORTING, "reporting_perl": REPORTING}
    evidence = {**adapter_indexes(sources), "mobile": mobile_index(sources), "arb": arb_index(sources), **reporting_indexes(sources)}
    entries = {}
    with (ROOT / "scripts/authorizenet_review.tsv").open(encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file, delimiter="\t"):
            group, field = row["group"], fields[row["group"]]
            for code in row["codes"].split(","):
                key = field, code
                if key in entries or code not in evidence[group]:
                    raise ValueError(f"Duplicate or unsupported assignment {group}/{code}")
                entries[key] = {
                    "processor": "authorize.net", "api": "json", "field": field, "code": code,
                    "processorText": row["meaning"], "reason": row["reason"], "errorKind": row["errorKind"],
                    "audience": row["audience"], "cardStatus": row["cardStatus"], "baseAction": row["baseAction"],
                    "rules": [], "sources": evidence[group][code],
                }
    required = {(fields[group], code) for group, mapping in evidence.items() for code in mapping}
    if set(entries) != required:
        raise ValueError("The editorial rows differ from the reviewed source inventories")
    return entries


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream-dir", type=Path, help="Read pinned inputs from a local source cache")
    parser.add_argument("--check", action="store_true", help="Compare these assignments with the bundled catalog")
    args = parser.parse_args()
    try:
        entries = generate(args.upstream_dir)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text())
            actual = {(row["field"], row["code"]): row for row in catalog["entries"]
                      if row["processor"] == "authorize.net" and row["api"] == "json"
                      and (row["field"] == REPORTING or (row["field"], row["code"]) in entries)}
            profiles = [p for p in catalog["processors"] if p["processor"] == "authorize.net" and p["api"] == "json"]
            if (len(profiles) != 1 or profiles[0]["codePatterns"].get(REPORTING) != "[0-9]{1,4}"
                    or profiles[0]["fields"].get(REPORTING) != sum(field == REPORTING for field, code in entries)):
                raise ValueError("The reporting field coverage or input grammar differs")
            if actual != entries:
                raise ValueError("The bundled rows differ from the reviewed build")
            print(f"Verified {len(entries)} Authorize.net assignments.")
        else:
            json.dump(list(entries.values()), sys.stdout, indent=2, ensure_ascii=False)
            print()
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"Unable to regenerate Authorize.net assignments: {error}\n")


if __name__ == "__main__":
    main()
