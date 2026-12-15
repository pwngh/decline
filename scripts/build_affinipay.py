"""Reproduce AffiniPay gateway fields from pinned code and reviewed API documentation."""
import argparse
from catalog_format import catalog_collection
from citation_excerpts import with_excerpts
import csv
import hashlib
from html import unescape
import json
from pathlib import Path
import re
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {"processor": "affinipay", "api": "chargeio-v1"}
SUMMIT = "OpenStackweb/summit-api/blob/b3c455dcd2aa0d3c1657b7e7f36395104be9c56a/app/Services/Apis/PaymentGateways/"
RUBY_TESTS = "https://github.com/affinipay/chargeio-gem/blob/18d8828db1374d765ac2eb28de88fbfdb1d72ef6/spec/integration/"
PHP = "affinipay/chargeio-php/blob/082b5f997dcb09dd92ce8b42ef5db7ad12bdde03/lib/ChargeIO/ApiError.php"
NET = "affinipay/chargeio-net/blob/46d1b526b95983426e72ee22ad3db3bebf6948b6/chargeio/models/Transaction.cs"
CHARGE_DTO = ("mariano9478/payment-service/blob/ec87c2174b18fc43d8617cbe5f18ccf83f6bc282/"
              "src/infrastructure/providers/payment/implementations/LawPay/dto/charge.dto.ts")
DTO_DIGEST = "26ffdb69f99894e35d64df198d5c3e52988f86f4ec0da73d776fea629798db92"
DOCS = "https://developers.8am.com/reference/api.html#"
DOCS_DIGEST = "50daee0a51662cf05db7dbfc4e3520018743ee7b2baefc41438f6935c7876998"
MESSAGE = "messages[].code"
SUB_CODE = "messages[].sub_code"
STORED_DECLINE = "recurring_chargeoccurrencefailed"
DOCUMENTED_MESSAGES = (
    "server_error", "version_conflict", "no_bank_details_or_token_present", "ach_declined",
    "ach_declined_hold", "ach_declined_duplicate", "ach_invalid_account_number", "ach_invalid_routing_number",
    "ach_insufficient_funds", "ach_account_not_found", "ach_account_closed", "ach_account_frozen",
    "ach_limit_exceeded", "ach_invalid_merchant_configuration", "ach_processor_not_available", "ach_processing_error",
    "no_occurrences_for_schedule", "first_occurrence_due_immediately", "update_results_in_no_occurrences",
)
STORED_ECHECK_FAILURES = {
    "ach_not_authorized": "charge",
    "ach_authorization_revoked": "charge",
    "ach_payment_stopped": "charge",
    "ach_payment_refused": "charge",
    "ach_deferred_refund_rejected_charge_failed": "refund",
}
FILES = {
    "LawPayGeneralMessages.php": "2998813d40f2fc507789cdbd3a7721a46d5d7757daad38edbb100e36774b87ad",
    "LawPayCardValidationMessages.php": "c4db2a34ec853d124992d4eed7089ca20f56ac0e104e2791d25321af651413ba",
    "LawPayCardProcessingMessages.php": "e5fa6e1769356573c7ea64998e7fe22e7bb4ccd018108a74827b93001e57bc64",
    "ILawPayApiChargeStatus.php": "85da2555503e0c389aa1d51aacde77003359f5e6f26b5e5ca33d6a30eed1e7fc",
}
FORMATS = {MESSAGE: "[a-z]+(?:_[a-z]+)*", "failure_code": "[a-z]+(?:_[a-z]+)*",
           "status": "[A-Z]+(?:_[A-Z]+)*", "avs_result": "[A-Z][A-Z0-9]*(?:_[A-Z][A-Z0-9]*)*",
           "cvv_result": "[A-Z]+(?:_[A-Z]+)*", SUB_CODE: "[a-z]+(?:_[a-z]+)*"}


def citation(url, quote):
    return {"url": url, "checkedAt": "2026-12-03", "quote": quote}


def read_source(blob, digest, cache):
    filename = blob.rsplit("/", 1)[1]
    if cache:
        raw = (cache / filename).read_bytes()
    else:
        url = "https://raw.githubusercontent.com/" + blob.replace("/blob/", "/", 1)
        with urlopen(url, timeout=20) as response:
            raw = response.read()
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Source digest changed for {filename}")
    return raw.decode().splitlines()


def normalized_prose(markup):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def reference(cache):
    if cache:
        return (cache / "docs.html").read_text(encoding="utf-8")
    with urlopen(DOCS.removesuffix("#"), timeout=20) as response:
        return response.read().decode("utf-8")


def published_evidence(cache):
    document = reference(cache)
    headings = list(re.finditer(r'<h[1-4]\b[^>]*\bid="([^"]+)"[^>]*>', document))
    record_types = set(STORED_ECHECK_FAILURES.values())
    anchors = {*DOCUMENTED_MESSAGES, "invalid_data", STORED_DECLINE, *STORED_ECHECK_FAILURES, *record_types}
    samples = {}
    for heading, next_heading in zip(headings, headings[1:]):
        name = heading[1]
        if name not in anchors:
            continue
        section = document[heading.end():next_heading.start()]
        if name in record_types:
            fields = re.findall(r"<tr><td>failure_code</td>.*?</tr>", section, re.S)
            field, = fields
            samples[name] = {"prose": normalized_prose(field), "references": re.findall(r'href="([^"]+)"', field)}
            continue
        prose, _, pre = section.partition("<pre>")
        samples[name] = {"prose": normalized_prose(prose)}
        if name in STORED_ECHECK_FAILURES:
            continue
        example, _, _ = pre.partition("</pre>")
        example_text = unescape(re.sub(r"<[^>]+>", "", example))
        # The recurring rejection examples use a standalone ellipsis for omitted fields.
        example_text = re.sub(r"(?m)^[ \t]*\.\.\.[ \t]*\n", "", example_text)
        samples[name]["example"] = json.loads(example_text)
        if name == "invalid_data":
            samples[name]["subcodes"] = re.findall(r"<li><b>([a-z_]+)</b>", prose)
    return samples


def documented_keys(cache):
    samples = published_evidence(cache)
    normalized = json.dumps(samples, sort_keys=True).encode("utf-8")
    if hashlib.sha256(normalized).hexdigest() != DOCS_DIGEST:
        raise ValueError("The reviewed AffiniPay API examples or descriptions changed")
    keys = {}
    for code in DOCUMENTED_MESSAGES:
        messages = samples[code]["example"]["messages"]
        if [message["code"] for message in messages] != [code]:
            raise ValueError(f"Unexpected AffiniPay message code under {code}")
        keys[MESSAGE, code] = [citation(DOCS + code, code)]
    keys[MESSAGE, "ach_processing_error"].append(citation(RUBY_TESTS + "ach_spec.rb#L219-L224", "ach_processing_error"))

    invalid = samples["invalid_data"]
    subcodes = set(invalid["subcodes"])
    if len(subcodes) != 7 or any(message["code"] != "invalid_data" or message["sub_code"] not in subcodes
                                 for message in invalid["example"]["messages"]):
        raise ValueError("Unexpected AffiniPay invalid_data subcodes")
    for code in sorted(subcodes):
        keys[SUB_CODE, code] = [citation(DOCS + "invalid_data", code)]
    for code, line in (("not_blank", 236), ("invalid_length", 267), ("below_minimum_value", 322)):
        keys[SUB_CODE, code].append(citation(f"{RUBY_TESTS}transaction_spec.rb#L{line}", code))

    event = samples[STORED_DECLINE]["example"]
    occurrence = event["data"]
    transaction, = occurrence["transactions"]
    if (event["type"] != "recurring_charge.occurrence.failed" or occurrence["status"] != "FAILED"
            or transaction["status"] != "FAILED" or transaction["failure_code"] != "card_declined"):
        raise ValueError("Unexpected AffiniPay recurring occurrence failure example")
    keys["failure_code", "card_declined"] = [
        citation(DOCS + STORED_DECLINE, "card_declined"),
        citation(f"https://github.com/{NET}#L28-L29", 'JsonProperty("failure_code")'),
    ]
    for code, record in STORED_ECHECK_FAILURES.items():
        if samples[record]["references"] != ["#gateway-messages-and-errors"]:
            raise ValueError(f"{record} failure_code no longer references the gateway codes")
        keys["failure_code", code] = [citation(DOCS + code, code), citation(DOCS + record, "failure_code")]
    return keys


def verification_keys(cache):
    lines = read_source(CHARGE_DTO, DTO_DIGEST, cache)
    keys = {}
    for enum, field in (("AVSResult", "avs_result"), ("CVVResult", "cvv_result")):
        start = lines.index(f"enum {enum} {{") + 1
        end = lines.index("}", start)
        binding = lines.index(f"  readonly {field}!: {enum};") + 1
        for line in range(start, end):
            match = re.fullmatch(r'  ([A-Z0-9_]+) = "([A-Z0-9_]+)",', lines[line])
            if not match or match[1] != match[2] or (field, match[1]) in keys:
                raise ValueError(f"Unexpected {enum} declaration at line {line + 1}")
            code = match[1]
            keys[field, code] = [
                citation(f"https://github.com/{CHARGE_DTO}#L{line + 1}", code),
                citation(f"https://github.com/{CHARGE_DTO}#L{binding}", field),
                citation(DOCS + "object-types-1", code),
            ]
    return keys


def evidence(cache):
    keys = verification_keys(cache)
    for filename, digest in FILES.items():
        blob = SUMMIT + filename
        lines = read_source(blob, digest, cache)
        field = "status" if filename == "ILawPayApiChargeStatus.php" else MESSAGE
        for line, text in enumerate(lines, 1):
            match = re.fullmatch(r"\s*const \w+ = '([\w]+)';", text)
            if not match:
                continue
            code = match[1]
            if code == "not_authorized_country_denied":
                # The publisher describes a recorded failure but does not show the exact field.
                continue
            if (field, code) in keys:
                raise ValueError(f"Duplicate {field} assignment {code}")
            references = [citation(f"https://github.com/{blob}#L{line}", code)]
            if field == MESSAGE:
                references += [citation(f"https://github.com/{PHP}#L10-L16", "$message['code']"), citation(DOCS + code, code)]
            else:
                references += [citation(f"https://github.com/{NET}#L25-L26", 'JsonProperty("status")')]
            keys[field, code] = references
    keys["failure_code", "settlement_failed"] = [
        keys[MESSAGE, "settlement_failed"][0],
        citation(f"https://github.com/{NET}#L28-L29", 'JsonProperty("failure_code")'),
        citation(DOCS + "settlement_failed", "settlement_failed"),
    ]
    for field, code, line in [("avs_result", "ADDRESS_AND_POSTAL_CODE", 22), ("cvv_result", "MATCHED", 21)]:
        keys[field, code].append(citation(f"{RUBY_TESTS}account_spec.rb#L{line}", code))
    return keys | documented_keys(cache)


def build(cache):
    keys = evidence(cache)
    with (ROOT / "scripts/affinipay.tsv").open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream, delimiter="\t"))
    if sorted((r["field"], r["code"]) for r in rows) != sorted(keys):
        raise ValueError("Authored entries and pinned assignments differ")
    entries = []
    counts = dict.fromkeys(FORMATS, 0)
    for row in rows:
        field, code = row["field"], row["code"]
        entries.append({**SCOPE, **row, "rules": [], "sources": keys[field, code]})
        counts[field] += 1
    return {"processors": [{**SCOPE, "fields": counts, "codePatterns": FORMATS}], "entries": with_excerpts(entries)}


EVENT_SCOPE = {"processor": "affinipay", "api": "chargeio-events-v1"}
EVENTS = {
    "transaction.created": ("api_information", "check_status_first",
        "The gateway created a transaction record. Check its current status before treating the payment as authorized or captured."),
    "transaction.authorized": ("payment_accepted", "check_status_first",
        "The gateway accepted the transaction. For a charge, authorization succeeded. Confirm capture separately before fulfillment."),
    "transaction.completed": ("processing_complete", "check_status_first",
        "The processor captured the transaction and settlement has started. Read data.type to identify what was captured. The published example is a refund."),
    "transaction.voided": ("voided", "inspect_response",
        "The transaction was voided by the caller or the gateway. Check the affected transaction in the event data."),
    "transaction.failed": ("transaction_unsuccessful", "inspect_response",
        "Processing failed after initial authorization. Read data.failure_code on the affected transaction, when present, for the specific cause."),
    "transaction.updated": ("api_information", "inspect_response",
        "A transaction detail changed while its status stayed the same. Review the updated details in the event data."),
    "transaction.pending_parent_settlement": ("refund_pending", "check_status_first",
        "The gateway created a deferred eCheck refund. Follow the original refund while authorization awaits settlement of its parent charge."),
}
EVENT_PROSE_DIGEST = "fef95db09d65fcc8b9a25124873f6fa01aad5030d86f4210c664b4782c918342"
EVENT_ENUM_LINES = {"transaction.authorized": 28, "transaction.completed": 36, "transaction.failed": 43}


def reference_sections(document):
    return dict(re.findall(r'<h[1-4]\b[^>]*\bid="([^"]+)"[^>]*>(.*?)(?=<h[1-4]\b|\Z)', document, re.S))


def build_events(cache):
    document = reference(cache)
    sections = reference_sections(document)
    if "<td>type</td><td>String</td><td>The type of the event" not in sections["event"]:
        raise ValueError("The Event type binding changed")
    if "identical to the content retrieved using the Events APIs" not in normalized_prose(sections["webhooks"]):
        raise ValueError("Review the webhook Event representation")

    # The first full List Events example shows creation and authorization of the same charge.
    example = re.search(r"<pre>(.*?)</pre>", sections["list-events"], re.S)[1]
    listed = json.loads(normalized_prose(example))["results"]
    if [(e["type"], e["data"]["type"], e["data"]["status"]) for e in listed] != [
            ("transaction.authorized", "CHARGE", "AUTHORIZED"), ("transaction.created", "CHARGE", "PENDING")
    ] or listed[0]["data"]["id"] != listed[1]["data"]["id"]:
        raise ValueError("Review the List Events creation example")
    anchors = {"transaction.created": "list-events"}
    prose = {}
    event_types = document.split('id="event-types-list"', 1)[1].split("<h3", 1)[0]
    for anchor, code in re.findall(r'<h4 id="([^"]+)">(transaction[.][^<]+)</h4>', event_types):
        body, example = sections[anchor].split("<pre>", 1)
        sample = normalized_prose(example.split("</pre>", 1)[0])
        if code == "transaction.completed":
            # The published refund has an unquoted invoice ID and a period in place of its trailing comma.
            sample = re.sub(r'("invoice_id":\s*)i_[A-Za-z0-9]+"\.', r'\1null,', sample, count=1)
        event = json.loads(sample)
        if event["type"] != code:
            raise ValueError(f"Unexpected Event type in the {code} example")
        data = event["data"]
        if code in {"transaction.completed", "transaction.pending_parent_settlement"}:
            status = "COMPLETED" if code == "transaction.completed" else "PENDING"
            if (data["type"], data["status"]) != ("REFUND", status):
                raise ValueError(f"Review the refund type and status in the {code} example")
        if code == "transaction.failed" and data.get("failure_code") != "settlement_failed":
            raise ValueError("Review the transaction.failed event detail field")
        anchors[code] = anchor
        prose[code] = normalized_prose(body)
    digest = hashlib.sha256(json.dumps(prose, sort_keys=True).encode()).hexdigest()
    if anchors.keys() != EVENTS.keys() or digest != EVENT_PROSE_DIGEST:
        raise ValueError("Review the Gateway transaction event names and descriptions")
    entries = []
    for code, (reason, action, meaning) in EVENTS.items():
        sources = [citation(DOCS + anchors[code], code), citation(DOCS + "event", "type")]
        if code in EVENT_ENUM_LINES:
            sources.append(citation(f"https://github.com/{SUMMIT}ILawPayApiEventType.php#L{EVENT_ENUM_LINES[code]}", code))
        entries.append({**EVENT_SCOPE, "field": "type", "code": code, "reason": reason, "baseAction": action,
                        "processorText": meaning, "errorKind": "gateway_state", "audience": "merchant",
                        "cardStatus": "unknown", "rules": [], "sources": sources})
    return {"processors": [{**EVENT_SCOPE, "fields": {"type": len(entries)},
                            "codePatterns": {"type": r"[a-z]+(?:_[a-z]+)*(?:\.[a-z]+(?:_[a-z]+)*)+"}}],
            "entries": entries}


OCCURRENCE_SCOPE = {"processor": "affinipay", "api": "chargeio-list-occurrences-v1"}
OCCURRENCE_STATUS_DIGEST = "2e1499bdabd30b1bc98b72f64039fe1e3414950e8e1d772dae7a0de13cce3396"
OCCURRENCES = {
    "PENDING": ("payment_pending", "no_action",
        "This scheduled payment is waiting for its first collection attempt."),
    "PAYING": ("payment_pending", "check_status_first",
        "The gateway is authorizing a charge for this occurrence. Check its status before taking further action."),
    "PAID": ("payment_accepted", "inspect_response",
        "Collection succeeded for this occurrence. Check the underlying charge for its capture and settlement status."),
    "IGNORED": ("api_information", "no_action",
        "The gateway will skip further automatic collection for this occurrence. Other payments on the schedule have their own statuses."),
    "FAILED": ("transaction_unsuccessful", "inspect_response",
        "The attempt to collect this scheduled payment failed. Inspect the latest charge in transactions for a failure_code when available."),
}


def build_occurrences(cache):
    sections = reference_sections(reference(cache))
    operation, list_sample = sections["list-occurrences"].split("<pre>", 1)
    listing = normalized_prose(operation)
    if ("GET /v1/recurring/charges/{id}/occurrences" not in listing
            or 'href="#recurring_charge_occurrence"' not in operation
            or "search_results instance containing the occurrences" not in listing
            or '<td>results</td><td>Array of resource types.' not in sections["search_results"]):
        raise ValueError("Review the List Occurrences response and results array")
    # The published list example omits commas after two nested type properties.
    sample = normalized_prose(list_sample.split("</pre>", 1)[0])
    sample = re.sub(r'("type"\s*:\s*"(?:CHARGE|card)")(?=\s*"(?:account_id|number)"\s*:)', r'\1,', sample)
    listed = json.loads(sample)["results"]
    if ({row["status"] for row in listed} != {"PENDING", "IGNORED", "PAID"}
            or not any(charge["type"] == "CHARGE" and charge["status"] == "AUTHORIZED"
                       for row in listed if row["status"] == "PAID" for charge in row["transactions"])):
        raise ValueError("Review the paid occurrence and its charge in the list example")
    event_text = sections[STORED_DECLINE].split("<pre>", 1)[1].split("</pre>", 1)[0]
    event = json.loads(normalized_prose(event_text))
    if (event["type"] != "recurring_charge.occurrence.failed" or event["data"]["status"] != "FAILED"
            or not any(charge["type"] == "CHARGE" and charge["status"] == "FAILED" and charge.get("failure_code")
                       for charge in event["data"]["transactions"])):
        raise ValueError("Review the failed occurrence and its underlying charge")
    status, = re.findall(r"<tr><td>status</td>.*?</tr>", sections["recurring_charge_occurrence"], re.S)
    codes = re.findall(r"<li><b>([^<]+)</b>", status)
    if (codes != list(OCCURRENCES)
            or hashlib.sha256(normalized_prose(status).encode()).hexdigest() != OCCURRENCE_STATUS_DIGEST):
        raise ValueError("Review the occurrence status values and meanings")
    field = "results[].status"
    entries = []
    for code, (reason, action, meaning) in OCCURRENCES.items():
        sources = [citation(DOCS + "recurring_charge_occurrence", code),
                   citation(DOCS + "list-occurrences", "search_results")]
        if code == "FAILED":
            sources.append(citation(DOCS + STORED_DECLINE, "failure_code"))
        entries.append({**OCCURRENCE_SCOPE, "field": field, "code": code, "reason": reason, "baseAction": action,
                        "processorText": meaning, "errorKind": "gateway_state", "audience": "merchant",
                        "cardStatus": "unknown", "rules": [], "sources": sources})
    return {"processors": [{**OCCURRENCE_SCOPE, "fields": {field: len(entries)}, "codePatterns": {field: FORMATS["status"]}}],
            "entries": entries}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Directory with the four Summit PHP files, charge.dto.ts and docs.html")
    parser.add_argument("--check", action="store_true", help="Compare with the bundled catalog")
    profile = parser.add_mutually_exclusive_group()
    profile.add_argument("--events", dest="build", action="store_const", const=build_events, help="Build transaction event types")
    profile.add_argument("--occurrences", dest="build", action="store_const", const=build_occurrences, help="Build scheduled occurrence statuses")
    parser.set_defaults(build=build)
    args = parser.parse_args()
    generated = args.build(args.upstream)
    scope = {key: generated["processors"][0][key] for key in ("processor", "api")}
    if args.check:
        catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
        for key, expected in generated.items():
            actual = [row for row in catalog_collection(catalog, key) if all(row[k] == v for k, v in scope.items())]
            if key == "entries":
                actual.sort(key=lambda row: (row["field"], row["code"]))
                expected.sort(key=lambda row: (row["field"], row["code"]))
            if actual != expected:
                raise SystemExit(f"AffiniPay {key} differ from the reviewed build")
        print(f"Verified {len(generated['entries'])} AffiniPay assignments.")
    else:
        print(json.dumps(generated, indent=2, ensure_ascii=False))
