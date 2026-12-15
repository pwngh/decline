"""Reproduce ACH transfer, return-code and event assignments from Dwolla's public sources."""
import argparse
from catalog_format import catalog_collection
from citation_excerpts import with_excerpts
import hashlib
import json
from pathlib import Path
import re
from urllib.request import urlopen

import build_nacha

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {"processor": "dwolla", "api": "ach-transfers"}
EVENT_SCOPE = {"processor": "dwolla", "api": "ach-failure-events"}
HOOKS = "https://developers.dwolla.com/docs/webhook-events"
REV = "607e27de881aacf06c3e3a7dd267952cc10504da"
BLOB = f"https://github.com/Dwolla/dwolla-openapi/blob/{REV}/specs/"
RAW = f"https://raw.githubusercontent.com/Dwolla/dwolla-openapi/{REV}/specs/"
LIFE = "https://developers.dwolla.com/docs/transfer-lifecycle"
FAIL = "https://developers.dwolla.com/docs/transfer-failures"
STATUS_FILE = "schemas/transfers/Transfer.yml"
FAIL_FILE = "resources/transfers/retrieveTransferFailureReason.yml"
STATUSES = {
    "pending": ("payment_pending", "check_status_first", "Dwolla is still processing the transfer. Check its current status before taking another action."),
    "processed": ("processing_complete", "inspect_response", "For a Dwolla Wallet, the funds are available. For a bank destination, the expected clearing period has elapsed. A processed ACH transfer can still be returned."),
    "cancelled": ("payment_canceled", "inspect_response", "Dwolla or the application cancelled the transfer. Check the original transfer when reconciling the payment."),
    "failed": ("transaction_unsuccessful", "inspect_response", "The bank returned this ACH transfer. Open its failure link to find the return code and affected bank account."),
}
EVENTS = {
    "transfer_failed": ("transaction_unsuccessful", "inspect_response",
                        "A transfer belonging to the primary Dwolla account failed. Open the linked transfer and follow its failure link, when available, for the bank’s return code."),
    "customer_transfer_failed": ("transaction_unsuccessful", "inspect_response",
                                 "A customer transfer failed. Open the linked transfer for the affected resource and follow its failure link, when available, for the return code."),
    "customer_bank_transfer_failed": ("transaction_unsuccessful", "inspect_response",
                                      "A transfer between a verified customer’s bank and Dwolla failed. Check the linked transfer and its failure details to identify the cause."),
    "customer_deactivated": ("account_restricted", "pause_customer_transfers",
                             "The Dwolla customer was deactivated. Pause transfers involving this customer and review the linked customer’s current status and the reason for deactivation."),
    "customer_suspended": ("account_restricted", "pause_customer_transfers",
                           "Dwolla suspended the customer. Pause transfers involving this customer and review the account with Dwolla before resuming."),
    "customer_funding_source_unverified": ("funding_source_unverified", "inspect_response",
                                           "Dwolla marked the customer’s linked funding source unverified. Review its current verification status and any related transfer failure before using it again."),
    "customer_funding_source_removed": ("funding_source_removed", "inspect_response",
                                        "Review the removal on the linked customer funding source. If another bank payment is appropriate, ask the customer to choose an eligible account in the secure payment flow."),
}
DIGESTS = {
    "Event.yml": "2d3ab2298d66b5e12324e613cfc03b6f9671a0261d33c24361921f739fa2aaf9",
    "ACH event sections": "61543528530368a0a3ea950d329a7de3d142d38cb794cc1efdd5fbff61027e23",
    "Transfer.yml": "465076af3860f9ab60091ddf6ecb54a6d50e48b7c03dbfbdf5304522a26e0607",
    "retrieveTransferFailureReason.yml": "d8cc919b78df2f74e0e4d66952b3a3717ecbda899d7e610fddfa2aec1a37d726",
    "lifecycle.md": "be142317c3a7a3c7084259cc5380ad662c76660972c890839664ebe6f495522f",
    "failures.md": "904c0b759d73f33525229e48d826a5d0a242354aaa8a4672ba05a1e63414578e",
}


def read(directory, name, url):
    if directory:
        return (directory / name).read_bytes()
    with urlopen(url, timeout=25) as response:
        return response.read()


def check_digest(name, data):
    if hashlib.sha256(data).hexdigest() != DIGESTS[name]:
        raise ValueError(f"Reviewed Dwolla evidence changed in {name}")


def section(directory, name, url, heading, end):
    page = read(directory, name, url + ".md").decode()
    text = page.split(heading + "\n", 1)[1].split(end, 1)[0]
    check_digest(name, " ".join(text.split()).encode())
    return text


def cite(url, quote):
    return {"url": url, "checkedAt": "2026-12-03", "quote": quote}


def field_binding(directory, filename, field):
    name = filename.split("/")[-1]
    data = read(directory, name, RAW + filename)
    check_digest(name, data)
    lines = data.decode().splitlines()
    start, = [n for n, line in enumerate(lines, 1) if line.strip() == field + ":"]
    if lines[start].strip() != "type: string":
        raise ValueError(f"Unexpected type for Dwolla's {field} field")
    return cite(f"{BLOB}{filename}#L{start}-L{start + 1}", field)


def processor_actions(cell):
    actions = []
    for label, detail in (("Customer Suspended", "suspending the customer"), ("Customer Deactivated", "deactivating the customer"),
                          ("Funding Source Unverified", "marking the funding source unverified"),
                          ("Funding Source Removed", "removing the funding source"), ("Funding Source Blocklisted", "blocklisting the funding source")):
        if label in cell:
            actions.append(detail)
    if not actions:
        if cell.strip() != "None":
            raise ValueError(f"Unrecognized Dwolla action: {cell}")
        return ""
    changes = actions[0] if len(actions) == 1 else ", ".join(actions[:-1]) + " and " + actions[-1]
    return f" Possible Dwolla actions include {changes}. Check the funding source and customer events for the actual changes."


def generate(directory):
    status_source = field_binding(directory, STATUS_FILE, "status")
    body = section(directory, "lifecycle.md", LIFE, "## Transfer Statuses", "\n## ")
    states = re.findall(r"^\* `([a-z]+)` -", body, re.M)
    if set(states) != STATUSES.keys() or len(states) != len(STATUSES):
        raise ValueError("Transfer status vocabulary changed")
    entries = []
    for code in states:
        reason, action, text = STATUSES[code]
        sources = [cite(LIFE + "#transfer-statuses", code), status_source]
        if code == "processed":
            sources.append(cite("https://www.dwolla.com/p/customer-integration-guide/", code))
        entries.append({**SCOPE, "field": "status", "code": code, "reason": reason, "errorKind": "gateway_state",
                        "processorText": text, "audience": "merchant", "cardStatus": "unknown", "baseAction": action,
                        "rules": [], "sources": sources})
    binding = field_binding(directory, FAIL_FILE, "code")
    body = section(directory, "failures.md", FAIL, "### List of possible return codes, descriptions, and actions",
                   "\nThis documentation is built")
    standard = {r["code"]: r for r in build_nacha.generate(read(directory, "addenda99.go", build_nacha.RAW))}
    returns = {}
    for line in body.splitlines():
        if line.startswith("#### "):
            category = line.removeprefix("#### ").lower().replace(" ", "-")
        elif re.match(r"^\| R[0-9]{2} \|", line):
            _, code, _, _, policy, _ = [v.strip() for v in line.split("|")]
            if code in returns:
                raise ValueError(f"Duplicate Dwolla return code {code}")
            row = standard[code]
            returns[code] = {**row, **SCOPE, "field": "code", "processorText": row["processorText"] + processor_actions(policy),
                             "sources": [cite(FAIL + "#" + category, code), binding, *row["sources"]]}
    entries.extend(returns.values())
    profile = {**SCOPE, "fields": {"status": len(states), "code": len(returns)}, "codePatterns": {"status": "[a-z]+", "code": "R[0-9]{2}"}}
    return {"processors": [profile], "entries": with_excerpts(entries)}


def event_section(page, heading):
    marker = heading + "\n"
    if page.count(marker) != 1:
        raise ValueError(f"Missing or repeated Dwolla heading: {heading}")
    return re.split(r"^#{2,5} ", page.split(marker, 1)[1], maxsplit=1, flags=re.M)[0].strip()


def generate_events(directory):
    binding = field_binding(directory, "schemas/events/Event.yml", "topic")
    failures = read(directory, "failures.md", FAIL + ".md").decode()
    webhooks = read(directory, "webhook-events.md", HOOKS + ".md").decode()
    headings = ("### Retrieving the reason for a failed bank transfer", "#### Systematic actions taken against the Customer",
                "#### Systematic actions taken against the bank funding source")
    anchors = {}
    sections = [event_section(webhooks, "## Webhook payload")]
    for heading in headings:
        section = event_section(failures, heading)
        sections.append(section)
        for topic in re.findall(r"`([a-z]+(?:_[a-z]+)+)`", section):
            if topic in anchors:
                raise ValueError(f"Repeated Dwolla ACH failure event {topic}")
            anchors[topic] = heading.lstrip("# ").lower().replace(" ", "-")
    if anchors.keys() != EVENTS.keys():
        raise ValueError("Review the event topics in the Dwolla transfer failure guide")
    entries = []
    for code, (reason, action, text) in EVENTS.items():
        sources = [cite(FAIL + "#" + anchors[code], code), binding]
        if code.startswith("customer_"):
            sections.append(event_section(webhooks, f"#### `{code}`"))
            sources.append(cite(HOOKS + "#" + code, code))
        entries.append({**EVENT_SCOPE, "field": "topic", "code": code, "reason": reason,
                        "errorKind": "gateway_state", "processorText": text, "audience": "merchant",
                        "cardStatus": "unknown", "baseAction": action, "rules": [], "sources": sources})
    check_digest("ACH event sections", " ".join(" ".join(sections).split()).encode())
    for code, subject in (("customer_transfer_cancelled", "customer transfer"),
                          ("customer_bank_transfer_cancelled", "customer bank transfer")):
        passage = "will not process further"
        if passage not in event_section(webhooks, f"#### `{code}`"):
            raise ValueError(f"Review Dwolla event {code}")
        entries.append({**EVENT_SCOPE, "field": "topic", "code": code, "reason": "payment_canceled",
                        "errorKind": "gateway_state", "processorText": f"The pending {subject} was cancelled.",
                        "audience": "merchant", "cardStatus": "unknown", "baseAction": "inspect_response",
                        "rules": [], "sources": [dict(cite(HOOKS + "#" + code, passage), checkedAt="2026-12-05"), binding]})
    profile = {**EVENT_SCOPE, "fields": {"topic": len(entries)}, "codePatterns": {"topic": "[a-z]+(?:_[a-z]+)+"}}
    return {"processors": [profile], "entries": with_excerpts(entries)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Directory containing the sources for the selected profile")
    parser.add_argument("--check", action="store_true", help="Compare the source-backed group with the published data")
    parser.add_argument("--events", action="store_true", help="Build the ACH failure event topics")
    args = parser.parse_args()
    scope = EVENT_SCOPE if args.events else SCOPE
    result = generate_events(args.upstream) if args.events else generate(args.upstream)
    if args.check:
        catalog = json.loads((ROOT / "data/catalog.json").read_text())
        for key, group in result.items():
            if [r for r in catalog_collection(catalog, key) if all(r.get(k) == v for k, v in scope.items())] != group:
                raise SystemExit(f"Dwolla {key} differ from the reviewed sources")
        print(f"Verified {len(result['entries'])} Dwolla assignments.")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
