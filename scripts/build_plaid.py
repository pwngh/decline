"""Reproduce common Plaid Auth errors and Auth webhooks from the documented API responses."""
import argparse
from catalog_format import catalog_collection
import hashlib
import json
from pathlib import Path
import re
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {"processor": "plaid", "api": "auth-get-2020-09-14"}
DOC = "https://plaid.com/docs/errors"
NODE = "plaid/plaid-node/54c0b38e797d1c6c3b9d804d8b547fc53d9b5b58"
LINK = "plaid/react-native-plaid-link-sdk/5679960c34822b0cf7413075b340f9487a291109"
SDK = {
    "link-errors.ts": (LINK, "src/ReactNativePlaidLinkSdk.types.ts"),
    "auth-permissions.ts": (NODE, "src/api/types/ProductPermissionsRequiredAuthWebhook.ts"),
    "product-ready.ts": (NODE, "src/api/types/AssetsProductReadyWebhook.ts"),
    "auth-client.ts": (NODE, "src/api/resources/auth/client/Client.ts"),
    "plaid-error.ts": (NODE, "src/api/types/PlaidError.ts"),
}
# Both pages were reviewed again on 2026-12-14 after their Markdown link format changed.
FAMILIES = {
    "item": "dc68273dc0c2241d3e1fcb839c782abcb78685c923c4da7afd3cad75e98f4bae",
    "institution": "f5b6b255621b7396e4df9ae8fe1cc3ac1da8d22157e274c9441791cc89954dfc",
}
FAMILY_REVIEWED = "2026-12-14"
WEBHOOKS = {"processor": "plaid", "api": "auth-webhooks-2020-09-14"}
WEBHOOK_DOC = "https://plaid.com/docs/api/products/auth"
WEBHOOK_REVIEWED = "2026-12-14"
WEBHOOK_SDK = {
    "automatically-verified.ts": (NODE, "src/api/types/AutomaticallyVerifiedWebhook.ts"),
    "verification-expired.ts": (NODE, "src/api/types/VerificationExpiredWebhook.ts"),
    "auth-default-update.ts": (NODE, "src/api/types/AuthDefaultUpdateWebhook.ts"),
    "sms-microdeposits.ts": (NODE, "src/api/types/HostedMmdVerificationWebhook.ts"),
}
# Each webhook concerns bank account data or verification. None reports a transfer's outcome.
WEBHOOK_CODES = {
    "AUTOMATICALLY_VERIFIED": (
        "automatically-verified.ts", "Fired when an Item is verified via automated micro-deposits.",
        "processing_complete", "no_action",
        "Plaid verified the account with automated microdeposits. Request Auth data when you need the account and routing numbers. This verification does not show that a transfer settled."),
    "VERIFICATION_EXPIRED": (
        "verification-expired.ts", "was not verified via automated micro-deposits after seven days",
        "verification_failed", "contact_customer",
        "The account was not verified within seven days of the automated microdeposit. Ask the account holder to verify a bank account again."),
    "DEFAULT_UPDATE": (
        "auth-default-update.ts", "for Items that undergo a change in Auth data",
        "api_information", "inspect_response",
        "Auth data changed for this connection. When the webhook lists accounts with updated Auth data, stop using their stored numbers and request Auth data again before the next transfer."),
    "SMS_MICRODEPOSITS_VERIFICATION": (
        "sms-microdeposits.ts", "Contains the state of an SMS Same-Day Micro-deposits verification session.",
        "verification_result_unavailable", "inspect_response",
        "This webhook reports the final state of an SMS same-day microdeposit verification. Read its status field for the result."),
}
WEBHOOK_STATUSES = {
    "MANUALLY_VERIFIED": (
        "processing_complete", "no_action",
        "The account holder completed SMS same-day microdeposit verification. Request Auth data when you need the account and routing numbers. This verification does not show that a transfer settled."),
    "VERIFICATION_FAILED": (
        "verification_failed", "contact_customer",
        "SMS same-day microdeposit verification failed. Ask the account holder to verify a bank account again."),
}
STATUS_QUOTE = "Will always be `MANUALLY_VERIFIED` or `VERIFICATION_FAILED`."
# Independent guidance for Auth requests. Other products can have different recovery steps.
GUIDANCE = {
    "ITEM_LOGIN_REQUIRED": ("authentication_required", "reconnect_bank", "Ask the account holder to reopen their existing bank connection in Plaid Link update mode and complete the requested sign-in."),
    "PRODUCT_NOT_READY": ("verification_pending", "check_status_first", "Auth data is not ready. For an account being verified with microdeposits, complete manual verification or wait for automatic verification before requesting Auth data again."),
    "PRODUCTS_NOT_SUPPORTED": ("product_not_supported", "inspect_response", "This connection does not support Auth as requested. Check the Item’s supported products with /item/get and the institution’s capabilities."),
    "NO_ACCOUNTS": ("no_eligible_account", "inspect_response", "Plaid could not find an eligible open account on this connection. Check the account filters and which accounts the holder shared. If access previously worked, the holder can grant it again in Link update mode with account selection enabled."),
    "NO_AUTH_ACCOUNTS": ("no_eligible_account", "inspect_response", "Plaid could not retrieve account details for an Auth-eligible account. Check the account filters, permissions and eligibility. If needed, offer the holder a different eligible account."),
    "ACCESS_NOT_GRANTED": ("authorization_required", "contact_customer", "Confirm whether the account holder wishes to share the account and routing numbers needed for Auth. If so, open Link update mode for their existing connection so they can grant that permission."),
    "INSTITUTION_NOT_RESPONDING": ("institution_unavailable", "check_status_first", "Plaid could not get a response from the institution. Check its connection status and try the Auth data request later."),
    "INSTITUTION_DOWN": ("institution_unavailable", "check_status_first", "The bank’s connection is down. Check the institution’s status and request Auth data again after service recovers."),
}


def read(directory, name, url):
    if directory:
        return (directory / name).read_text(encoding="utf-8")
    with urlopen(url, timeout=30) as response:
        return response.read().decode()


def cite(url, token, checked="2026-12-03"):
    return {"url": url, "checkedAt": checked, "quote": token}


def sdk_citation(sources, name, line, token, checked="2026-12-03"):
    if token not in sources[name][line - 1]:
        raise ValueError(f"Missing {token} at {name}:{line}")
    location, path = {**SDK, **WEBHOOK_SDK}[name]
    owner, repo, commit = location.split("/")
    return cite(f"https://github.com/{owner}/{repo}/blob/{commit}/{path}#L{line}", token, checked)


def applies_to_auth(cell):
    labels = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", cell)
    products = [label.strip().strip("*_`") for label in labels.split(",")]
    return products == ["All institution-based products"] or "Auth" in products


def common_codes(overview):
    table = overview.split("#### Most common errors", 1)[1].split("#### Errors overview", 1)[0]
    selected = {}
    for line in table.splitlines():
        if not line.startswith("| ["):
            continue
        link, applicability = (cell.strip() for cell in line.split("|")[1:3])
        match = re.fullmatch(r"\[([A-Z_]+)\]\(https://plaid\.com/docs/errors/([a-z-]+)/[^#)]*#([\w-]+)\)", link.replace("\\", ""))
        if match and match[2] in FAMILIES and applies_to_auth(applicability):
            code, family, anchor = match.groups()
            if code in selected:
                raise ValueError(f"Duplicated common error {code}")
            selected[code] = family, anchor
    if selected.keys() != GUIDANCE.keys():
        raise ValueError("The Auth-applicable common error inventory changed")
    return selected


def check_responses(page, family, selected):
    sections = re.split(r"^#### (.+?)\s*$", page, flags=re.M)
    reviewed = {}
    for title, body in zip(sections[1::2], sections[2::2]):
        code = title.replace("\\", "").split()[0]
        if code not in selected:
            continue
        sample, = re.findall(r"```json\nhttp code 400\n(\{.*?\})\n```", body, re.S)
        error = json.loads(sample)
        if code in reviewed or (error.get("error_type"), error.get("error_code")) != (family.upper() + "_ERROR", code):
            raise ValueError(f"Wrong Plaid error response for {code}")
        reviewed[code] = " ".join(body.split())
    digest = hashlib.sha256(json.dumps(reviewed, sort_keys=True, ensure_ascii=False, separators=(",", ":")).encode()).hexdigest()
    if reviewed.keys() != selected or digest != FAMILIES[family]:
        raise ValueError(f"The reviewed {family} error documentation changed")


def generate(directory):
    selected = common_codes(read(directory, "overview.md", DOC + ".md"))
    for family in FAMILIES:
        wanted = {code for code, (category, _) in selected.items() if category == family}
        check_responses(read(directory, family + ".md", f"{DOC}/{family}.md"), family, wanted)
    sources = {name: read(directory, name, f"https://raw.githubusercontent.com/{repo}/{path}").splitlines()
               for name, (repo, path) in SDK.items()}
    sdk_citation(sources, "auth-client.ts", 81, '"auth/get"')
    sdk_citation(sources, "auth-client.ts", 106, "case 400:")
    sdk_citation(sources, "auth-client.ts", 108, "as Plaid.PlaidError")
    binding = sdk_citation(sources, "plaid-error.ts", 11, "error_code: string")
    entries = []
    for code, (family, anchor) in selected.items():
        if code in ("ACCESS_NOT_GRANTED", "PRODUCT_NOT_READY"):
            name = "auth-permissions.ts" if code == "ACCESS_NOT_GRANTED" else "product-ready.ts"
            source = sdk_citation(sources, name, 6, code)
        else:
            token = f'{code} = "{code}"'
            line, = [i for i, text in enumerate(sources["link-errors.ts"], 1) if text.strip() == token + ","]
            source = sdk_citation(sources, "link-errors.ts", line, code)
        reason, action, text = GUIDANCE[code]
        refs = [cite(f"{DOC}/{family}/#{anchor}", code, FAMILY_REVIEWED),
                cite(DOC + "/#most-common-errors", code), source, binding]
        if code == "ITEM_LOGIN_REQUIRED":
            refs.append(cite("https://plaid.com/docs/link/update-mode/", code))
        entries.append({**SCOPE, "field": "error_code", "code": code, "processorText": text,
                        "reason": reason, "errorKind": "communication_error" if family == "institution" else "gateway_state",
                        "audience": "merchant",
                        "cardStatus": "unknown", "baseAction": action, "rules": [], "sources": refs})
    token_error = "could not find matching access token"
    if token_error not in read(directory, "invalid-input.md", DOC + "/invalid-input.md"):
        raise ValueError("Review Plaid's invalid access token response")
    entries.append({**SCOPE, "field": "error_code", "code": "INVALID_ACCESS_TOKEN",
                    "processorText": "Plaid could not match the supplied access token. Check the token and its environment.",
                    "reason": "invalid_request", "errorKind": "gateway_error", "audience": "developer",
                    "cardStatus": "unknown", "baseAction": "fix_request", "rules": [],
                    "sources": [dict(cite(DOC + "/invalid-input/#invalid_access_token", token_error), checkedAt="2026-12-05"),
                                binding, sdk_citation(sources, "auth-client.ts", 81, '"auth/get"')]})
    profile = {**SCOPE, "fields": {"error_code": len(entries)}, "codePatterns": {"error_code": "[A-Z][A-Z0-9_]{0,63}"}}
    return {"processors": [profile], "entries": entries}


def webhook_section(reference, code):
    """Read one webhook's description and its two discriminating properties."""
    heading = "#### " + code.replace("_", "\\_")
    body, = re.findall(rf"^{re.escape(heading)}\s*$(.*?)(?=^\\=\\\*=|\Z)", reference, re.M | re.S)
    lines = [line.strip() for line in body.splitlines() if line.strip()]
    for name, value in (("webhook_type", "AUTH"), ("webhook_code", code)):
        if lines[lines.index(f"**{name}** (string)") + 1] != f"`{value}`":
            raise ValueError(f"Plaid no longer documents {name} {value} for {code}")
    return " ".join(lines)


def generate_webhooks(directory):
    reference = read(directory, "auth-api.md", WEBHOOK_DOC + ".md")
    sources = {name: read(directory, name, f"https://raw.githubusercontent.com/{repo}/{path}").splitlines()
               for name, (repo, path) in WEBHOOK_SDK.items()}

    def entry(field, code, reason, action, text, refs):
        return {**WEBHOOKS, "field": field, "code": code, "processorText": text, "reason": reason,
                "errorKind": "gateway_state", "audience": "merchant", "cardStatus": "unknown",
                "baseAction": action, "rules": [], "sources": refs}

    codes = []
    for code, (name, quote, reason, action, text) in WEBHOOK_CODES.items():
        section = webhook_section(reference, code)
        if quote not in section:
            raise ValueError(f"Review Plaid's {code} webhook description")
        codes.append(entry("webhook_code", code, reason, action, text, [
            cite(f"{WEBHOOK_DOC}/#{code.lower()}", quote, WEBHOOK_REVIEWED),
            sdk_citation(sources, name, 11, f"`{code}`", WEBHOOK_REVIEWED),
            sdk_citation(sources, name, 9, "`AUTH`", WEBHOOK_REVIEWED),
        ]))
    if STATUS_QUOTE not in webhook_section(reference, "SMS_MICRODEPOSITS_VERIFICATION"):
        raise ValueError("Review Plaid's SMS microdeposit verification statuses")
    statuses = [entry("status", code, reason, action, text, [
        cite(WEBHOOK_DOC + "/#HostedMMDVerificationWebhook-status", STATUS_QUOTE, WEBHOOK_REVIEWED),
        sdk_citation(sources, "sms-microdeposits.ts", 13, f"`{code}`", WEBHOOK_REVIEWED),
        sdk_citation(sources, "sms-microdeposits.ts", 11, "`SMS_MICRODEPOSITS_VERIFICATION`", WEBHOOK_REVIEWED),
    ]) for code, (reason, action, text) in WEBHOOK_STATUSES.items()]
    pattern = "[A-Z][A-Z0-9_]{0,63}"
    profile = {**WEBHOOKS, "fields": {"webhook_code": len(codes), "status": len(statuses)},
               "codePatterns": {"webhook_code": pattern, "status": pattern}}
    return {"processors": [profile], "entries": codes + statuses}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Directory containing the reviewed docs and SDK inputs")
    parser.add_argument("--webhooks", action="store_true", help="Reproduce the Auth webhook profile")
    parser.add_argument("--check", action="store_true", help="Compare regenerated entries and profile with the catalog")
    args = parser.parse_args()
    scope = WEBHOOKS if args.webhooks else SCOPE
    result = generate_webhooks(args.upstream) if args.webhooks else generate(args.upstream)
    if args.check:
        catalog = json.loads((ROOT / "data/catalog.json").read_text())
        for key, group in result.items():
            if [r for r in catalog_collection(catalog, key) if all(r.get(k) == v for k, v in scope.items())] != group:
                raise SystemExit(f"Plaid {key} differ from the reviewed sources")
        print(f"Verified {len(result['entries'])} Plaid Auth {'webhook ' if args.webhooks else ''}assignments.")
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2))
