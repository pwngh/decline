"""Reproduce reviewed Authorize.net rows from public, pinned implementations."""
import argparse
from catalog_format import catalog_entries
import csv
import hashlib
from html import unescape
import json
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
DATE = "2026-12-03"
SIMPLEGEO = "simplegeo/authorize", "7135f3ccc1a9a12ea7557a7033f30bf228b99cd3"
BADU = "badu/authorize.net", "bb8dda0e1d9156ebb77f7db414cc4036d6153e69"
JAVA = "AuthorizeNet/sdk-java", "8ff2789a64f8e4c09f628164edacffafb6e4a116"
PERL = "gitpan/Business-OnlinePayment-AuthorizeNet-AIM-ErrorCodes", "4bf7f9692cc249f20a55a5feeee94fc68bfe4f84"
GOX = "gox-ai/two-minute-billing", "c5815054e22b7aece06c54795b4956b55eec45eb"
NODE = "AuthorizeNet/sdk-node", "8db0c070f2086cd5cee7e3f383e063c4c59f5b7a"
FILES = {
    "node-contracts.js": (*NODE, "lib/apicontracts.js", "9a645e1cd1266b8c6cef5772b0016026911087e9918399a9cd4ed148a3e97016"),
    "node-controller.js": (*NODE, "lib/apicontrollers.js", "e4008ae20000e868719766ed07329e5df4c6a0c67a5f122105fc0f7f32d5d861"),
    "node-transport.js": (*NODE, "lib/apicontrollersbase.js", "70def2f74fb50c71fd20e9672fe63afaba56cce25fed1e292edd0e0fab488b10"),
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

REFERENCE = "https://developer.authorize.net/api/reference/"
SCHEMA = "https://api.authorize.net/xml/v1/schema/AnetApiSchema.xsd"
FAQ = "https://developer.authorize.net/support/faqs.html"
RECEIPT_GUIDE = "https://touristtown.ca/pdf/2017-02-2715382AIM_guide_XML.pdf"
RECEIPT_GUIDE_SHA256 = "b1b3291e9224b35aea473a9c044749434ceb5f452f1a4cb34f97c4349be8b06a"
OPERATIONS = {
    "customer-profiles-create-a-customer-profile-from-a-transaction":
        ("createCustomerProfileResponse", "E00099 E00100 E00101 E00102 E00103"),
    "customer-profiles-get-customer-shipping-address":
        ("getCustomerShippingAddressResponse", "E00098 E00121"),
    "customer-profiles-get-customer-payment-profile":
        ("getCustomerPaymentProfileResponse", "E00121"),
    "customer-profiles-delete-customer-payment-profile":
        ("deleteCustomerPaymentProfileResponse", "E00105"),
    "customer-profiles-delete-customer-profile":
        ("deleteCustomerProfileResponse", "E00106"),
    "customer-profiles-delete-customer-shipping-address":
        ("deleteCustomerShippingAddressResponse", "E00107"),
    "recurring-billing-get-a-list-of-subscriptions":
        ("ARBGetSubscriptionListResponse", "E00087"),
    "recurring-billing-update-a-subscription":
        ("ARBUpdateSubscriptionResponse", "E00091 E00108 E00109 E00110 E00111 E00144"),
    "accept-suite-get-an-accept-payment-page":
        ("getHostedPaymentPageResponse", "E00119 E00138"),
    "payment-transactions-charge-a-customer-profile":
        ("createTransactionResponse", "E00090 E00091 E00092 E00093 E00095"),
    "recurring-billing-get-subscription-status":
        ("ARBGetSubscriptionStatusResponse", "E00059"),
    "transaction-reporting-get-unsettled-transaction-list":
        ("getUnsettledTransactionListResponse", "E00094"),
    "transaction-reporting-get-account-updater-job-details":
        ("getAUJobDetailsResponse", "E00112"),
    "customer-profiles-create-customer-payment-profile":
        ("createCustomerPaymentProfileResponse", "E00113 E00115 E00116 E00117 E00141"),
    "mobile-in-app-transactions-create-a-google-pay-transaction":
        ("createTransactionResponse", "E00142"),
    "transaction-reporting-get-batch-statistics":
        ("getBatchStatisticsResponse", "E00118"),
    "transaction-reporting-get-merchant-details":
        ("getMerchantDetailsResponse", "E00124"),
}
APPLE_PAY_GUIDE = "https://support.authorize.net/knowledgebase/Knowledgearticle/?code=000002395"
IN_APP_GUIDE = "https://developer.authorize.net/api/reference/features/in-app.html"
APPLE_REASONS_DIGEST = "6c5fdfefd458defc98db7382091d6c2ac849843137e04e73c2b40a540709d7c5"
GOOGLE_PAY_GUIDE = "https://support.authorize.net/knowledgebase/Knowledgearticle/?code=KA-05458"
# bksi's CC BY-SA 4.0 Apple Pay authorization example, https://stackoverflow.com/revisions/59221441/1.
APPLE_PAY_REVISION = "5ADF4397-DBBF-40C9-92FC-69829D484326"
OPERATION_DIGEST = "c6ec428cac4ec675899a168764e91690f6d7aa24b3c1ed2a9d9de9a91a05120b"


def read_input(name, url, directory):
    if directory:
        return (directory / name).read_bytes()
    with urlopen(Request(url, headers={"User-Agent": "Decline catalog source verification"}), timeout=30) as response:
        return response.read()


def read_source(name, directory):
    repo, revision, path, digest = FILES[name]
    data = read_input(name, f"https://raw.githubusercontent.com/{repo}/{revision}/{path}", directory)
    if hashlib.sha256(data).hexdigest() != digest:
        raise ValueError(f"Unexpected content for pinned {name}")
    return data.decode().splitlines()


def ref(name, lines):
    repo, revision, path, _ = FILES[name]
    return f"https://github.com/{repo}/blob/{revision}/{path}#L{lines}"


def cite(url, token, date=DATE):
    return {"url": url, "checkedAt": date, "quote": token}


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


def reporting_indexes(sources, wire):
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


def mobile_index(sources, wire):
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


def checked_page(directory, name, url, tokens):
    html = read_input(name, url, directory).decode()
    text = " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())
    if any(token not in text for token in tokens):
        raise ValueError(f"Reviewed evidence changed in {name}")
    return text


def verify_apple_pay_fields(directory):
    if directory:
        fields = json.loads((directory / "apple-pay-153-fields.json").read_bytes())
    else:
        # The published request and response stay in memory.
        url = f"https://api.stackexchange.com/2.3/revisions/{APPLE_PAY_REVISION}?site=stackoverflow&filter=withbody"
        report = json.loads(read_input("apple-pay-revision", url, None))["items"][0]
        request, _, remainder = unescape(report["body"]).partition("Response:")
        response_block = re.search(r"<pre><code>(.*?)</code></pre>", remainder, re.DOTALL)
        if (report["post_id"] != 59221441 or '"dataDescriptor":"COMMON.APPLE.INAPP.PAYMENT"' not in request
                or '"transactionType":"authOnlyTransaction"' not in request or not response_block):
            raise ValueError("The reviewed Apple Pay request and response example changed")
        response = json.loads(response_block[1])
        transaction = response["transactionResponse"]
        fields = {"revision": report["revision_guid"], "transactionResponse.responseCode": transaction["responseCode"],
                  ERROR: [e["errorCode"] for e in transaction["errors"]],
                  ENVELOPE: [m["code"] for m in response["messages"]["message"]]}
    expected = {"revision": APPLE_PAY_REVISION, "transactionResponse.responseCode": "3",
                ERROR: ["153"], ENVELOPE: ["E00027"]}
    if fields != expected:
        raise ValueError("The reviewed Apple Pay transaction error moved or changed")


def wallet_errors(directory, wire, contracts):
    message = "153 There was an error processing the payment data."
    page = read_input("apple-pay-reasons.html", APPLE_PAY_GUIDE, directory).decode()
    tables = [body for body in re.findall(r"<table\b[^>]*>(.*?)</table>", page, re.S)
              if "Reason Response Code</th>" in body and "Response Reason Text</th>" in body]
    if len(tables) != 1 or "Apple Pay Specific Reason Response Codes" not in page:
        raise ValueError("Review the Apple Pay error table")
    table = " ".join(unescape(re.sub(r"<[^>]+>", " ", tables[0])).split())
    if hashlib.sha256(table.encode()).hexdigest() != APPLE_REASONS_DIGEST:
        raise ValueError("Review the five Apple Pay error codes and their explanations")
    checked_page(directory, "in-app.html", IN_APP_GUIDE,
                 ("To process an Apple Pay transaction, use the createTransactionRequest API call with the opaqueData field",))
    checked_page(directory, "google-pay-reasons.html", GOOGLE_PAY_GUIDE, ("Google Pay specific Reason Response Codes", message))
    verify_apple_pay_fields(directory)
    if ("new TransactionResponse.Errors.Error(item)" not in contracts[4174]
            or "this.setErrorCode(obj.errorCode)" not in contracts[4425]):
        raise ValueError("The SDK transaction error array binding changed")
    observed = [cite(APPLE_PAY_GUIDE, "153"), cite(GOOGLE_PAY_GUIDE, "153"), cite(FAQ, "transactionResponse.errors.errorCode"),
            cite(ref("node-contracts.js", "4173-L4176"), "TransactionResponse.Errors.Error"),
            cite(ref("node-contracts.js", 4426), "this.setErrorCode(obj.errorCode)"),
            cite(ref("badu-errors.go", wire["153"]), '"153"')]
    result = {"153": observed}
    # 155 already has an independently sourced entry in the catalog.
    for code in ("154", "156", "261"):
        result[code] = [cite(url, token, "2026-12-04") for url, token in (
            (APPLE_PAY_GUIDE, code), (IN_APP_GUIDE, "createTransactionRequest"),
            (FAQ, "transactionResponse.errors.errorCode"),
            (ref("node-contracts.js", 4426), "this.setErrorCode(obj.errorCode)"),
            (ref("badu-errors.go", wire[code]), f'"{code}"'))]
    return result


def operation_index(directory, wire, sources):
    faq = read_input("faq.html", FAQ, directory).decode()
    if "transactionResponse.errors.errorCode - numeric" not in faq:
        raise ValueError("The documented numeric transaction error field changed")
    if "messages.message.code - alphanumeric, in the format Ixxxxx or Exxxxx" not in faq:
        raise ValueError("The documented envelope code format changed")
    feed = json.loads(read_input("responseCodes.json", REFERENCE + "dist/json/responseCodes.json", directory))
    codes = {code for _, assigned in OPERATIONS.values() for code in assigned.split()}
    codes.update(("E00060", "E00123", "E00135", "E00136", "E00139"))
    facts = sorted((row["code"], row["text"], row["description"]) for row in feed if row["code"] in codes)
    digest = hashlib.sha256(json.dumps(facts, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    if len(facts) != len(codes) or digest != OPERATION_DIGEST:
        raise ValueError("The reviewed operation code assignments or meanings changed")
    index = {code: [cite(REFERENCE + "responseCodes.html?code=" + code, code),
                    cite(FAQ, "messages.message.code"),
                    cite(ref("badu-errors.go", wire[code]), f'"{code}"')] for code in codes}

    schema = ElementTree.fromstring(read_input("AnetApiSchema.xsd", SCHEMA, directory))
    ns = {"x": "http://www.w3.org/2001/XMLSchema"}
    base = "./x:complexType[@name='ANetApiResponse']//x:element[@name='messages'][@type='anet:messagesType']"
    messages = "./x:complexType[@name='messagesType']//x:element[@name='message'][@maxOccurs='unbounded']"
    if schema.find(base, ns) is None or schema.find(messages + "//x:element[@name='code'][@type='xs:string']", ns) is None:
        raise ValueError("The API envelope message field changed")

    # Page 57 names the receipt error. Page 58 shows the XML response envelope.
    guide = read_input("AIM_guide_XML_2015.pdf", RECEIPT_GUIDE, directory)
    if hashlib.sha256(guide).hexdigest() != RECEIPT_GUIDE_SHA256:
        raise ValueError("The archived receipt guide differs from the reviewed February 2015 edition")
    receipt = "./x:element[@name='sendCustomerTransactionReceiptResponse']//x:extension[@base='anet:ANetApiResponse']"
    contracts = sources["node-contracts.js"]
    if (schema.find(receipt, ns) is None or "'sendCustomerTransactionReceiptRequest' : this" not in contracts[7363]
            or "SendCustomerTransactionReceiptResponse extends ANetApiResponse" not in contracts[7396]
            or "obj.message.forEach(" not in contracts[2209]
            or "SendCustomerTransactionReceiptController extends APIOperationBase" not in sources["node-controller.js"][885]):
        raise ValueError("The receipt request or its JSON message list binding changed")
    index["E00060"].extend([
        cite(RECEIPT_GUIDE + "#page=57", "E00060 in the <code> field"),
        cite(RECEIPT_GUIDE + "#page=58", "sendCustomerTransactionReceiptResponse"),
        cite(SCHEMA, "sendCustomerTransactionReceiptResponse"),
        cite(ref("node-contracts.js", 7397), "SendCustomerTransactionReceiptResponse extends ANetApiResponse"),
        cite(ref("node-contracts.js", 2210), "obj.message.forEach"),
    ])

    page = read_input("api-reference.html", REFERENCE + "index.html", directory).decode()
    parts = re.split(r'<h3 id="([^"]+)">', page)
    sections = dict(zip(parts[1::2], parts[2::2]))
    for anchor, (response_name, assigned) in OPERATIONS.items():
        section = sections[anchor]
        extension = f"./x:element[@name='{response_name}']//x:extension[@base='anet:ANetApiResponse']"
        if schema.find(extension, ns) is None:
            raise ValueError(f"Unexpected response schema for {anchor}")
        samples = {}
        for kind in ("sample-response", "sample-json-response"):
            pattern = rf'<pre class="{kind}"[^>]*>\s*<code[^>]*>(.*?)</code>'
            match = re.search(pattern, section, re.DOTALL)
            if not match:
                raise ValueError(f"Missing {kind} for {anchor}")
            samples[kind] = unescape(match[1])
        xml = ElementTree.fromstring(samples["sample-response"])
        example = json.loads(samples["sample-json-response"])
        messages = example["messages"]["message"]
        if response_name == "getAUJobDetailsResponse":
            # The published success example shows a singleton. The sandbox error returns an array.
            code = messages["code"]
        else:
            code = messages[0]["code"]
        expected_code = "E00035" if response_name == "ARBGetSubscriptionStatusResponse" else "I00001"
        if xml.tag.rpartition("}")[2] != response_name or code != expected_code:
            raise ValueError(f"Unexpected API response example for {anchor}")
        for code in assigned.split():
            index[code].append(cite(REFERENCE + "index.html#" + anchor, response_name))

    accept = REFERENCE + "features/acceptjs.html"
    checked_page(directory, "acceptjs.html", accept, ("one-time-use token", "The nonce is valid for 15 minutes.", "dataDescriptor"))
    for code in ("E00113", "E00115", "E00116", "E00117"):
        index[code].append(cite(accept, "dataDescriptor"))
    observed = ("https://community.developer.cybersource.com/t5/Integration-and-Testing/"
                "Authorize-net-Error-when-adding-new-Customer-with-payment/m-p/71374/highlight/true")
    index["E00116"].append(cite(observed, "E00116"))
    profiles = REFERENCE + "features/customer-profiles.html"
    checked_page(directory, "customer-profiles.html", profiles,
                 ("liveMode", "E00142", "recurringBilling", "processingOptions.isSubsequentAuth", "processingOptions.isStoredCredentials"))
    index["E00141"].append(cite(profiles, "liveMode"))
    index["E00142"].append(cite(profiles, "E00142"))
    changes = "https://developer.authorize.net/api/changes.html"
    checked_page(directory, "changes.html", changes, ("whitelisting to customer profiles, recurring billing and reporting API requests", "E00118"))
    index["E00118"].append(cite(changes, "E00118"))
    oauth = REFERENCE + "features/oauth.html"
    text = checked_page(directory, "oauth.html", oauth, ("<isTestMode>false</isTestMode>", "updateMerchantDetailsRequest", "merchantAuthentication"))
    xml = re.search(r"<updateMerchantDetailsResponse\b.*?</updateMerchantDetailsResponse>", text).group()
    ns = {"a": "AnetApi/xml/v1/schema/AnetApiSchema.xsd"}
    if ElementTree.fromstring(xml).findtext("a:messages/a:message/a:code", namespaces=ns) != "E00124":
        raise ValueError("The documented OAuth error moved or changed")
    for code in ("E00123", "E00124", "E00139"):
        index[code].append(cite(oauth, "E00124" if code == "E00124" else "accessToken"))

    # The OAuth guide shows XML. The official Node client sends the same operation as JSON.
    transport = sources["node-transport.js"]
    if ("updateMerchantDetailsRequest" not in sources["node-contracts.js"][7645]
            or "extends ANetApiResponse" not in sources["node-contracts.js"][7670]
            or "extends APIOperationBase" not in sources["node-controller.js"][995]
            or "JSON.stringify(this._request)" not in transport[98] or "JSON.stringify(response.data)" not in transport[108]):
        raise ValueError("The merchant update JSON transport or response binding changed")
    for code in ("E00135", "E00136"):
        index[code].extend([cite(oauth, "isTestMode"), cite(ref("node-contracts.js", 7646), "updateMerchantDetailsRequest"),
                            cite(ref("node-contracts.js", 7671), "ANetApiResponse"), cite(ref("node-transport.js", 99), "JSON.stringify")])
    return index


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
    wire = wire_index(sources["badu-errors.go"])
    fields = {"error": ERROR, "message": MESSAGE, "mobile": ENVELOPE, "arb": ENVELOPE,
              "operation": ENVELOPE, "reporting": REPORTING, "reporting_perl": REPORTING}
    evidence = {**adapter_indexes(sources), **reporting_indexes(sources, wire), "mobile": mobile_index(sources, wire),
                "arb": arb_index(sources), "operation": operation_index(directory, wire, sources)}
    evidence["error"].update(wallet_errors(directory, wire, sources["node-contracts.js"]))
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
    for code in ("E00059", "E00124"):
        entries[ENVELOPE, code]["tested"] = {"sandbox": "Authorize.net sandbox",
                                             "endpoint": "https://apitest.authorize.net/xml/v1/request.api",
                                             "date": "2026-12-03"}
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
            actual = {(row["field"], row["code"]): row for row in catalog_entries(catalog)
                      if row["processor"] == "authorize.net" and row["api"] == "json"
                      and (row["field"] == REPORTING or (row["field"], row["code"]) in entries)}
            profiles = [p for p in catalog["processors"] if p["processor"] == "authorize.net" and p["api"] == "json"]
            if (len(profiles) != 1 or profiles[0]["codePatterns"].get(REPORTING) != "[0-9]{1,4}"
                    or profiles[0]["fields"].get(REPORTING) != sum(field == REPORTING for field, code in entries)):
                raise ValueError("The reporting field coverage or input grammar differs")
            envelope = [r["code"] for r in catalog_entries(catalog) if r["processor"] == "authorize.net"
                        and r["api"] == "json" and r["field"] == ENVELOPE]
            if (len(set(envelope)) != len(envelope) or profiles[0]["fields"].get(ENVELOPE) != len(envelope)
                    or profiles[0]["codePatterns"].get(ENVELOPE) != "[EI][0-9]{5}"):
                raise ValueError("The envelope field coverage or input grammar differs")
            if actual != entries:
                raise ValueError("The bundled rows differ from the reviewed build")
            print(f"Verified {len(entries)} Authorize.net assignments.")
        else:
            json.dump(list(entries.values()), sys.stdout, indent=2, ensure_ascii=False)
            print()
    except (KeyError, IndexError, OSError, ValueError, ElementTree.ParseError) as error:
        parser.exit(1, f"Unable to regenerate Authorize.net assignments: {error}\n")


if __name__ == "__main__":
    main()
