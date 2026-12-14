"""Build NMI's field-qualified reporting records from public docs and pinned Query fixtures."""
import argparse
from catalog_format import catalog_collection
from collections import Counter, defaultdict
import csv
import hashlib
from html import unescape
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
DOCS = "https://docs.nmi.com/reference/"
QUERY = "classic-query"
GATEWAY_HOOKS = "gateway-webhooks"
SIGNUP_HOOKS = "payments-signup-webhooks"
EVENT = "event_type"
EVENT_PATTERN = r"[a-z][a-z0-9_-]*(?:\.[a-z][a-z0-9_-]*)+"
CHECK_ACTION = "event_body.action.action_type"
CONDITION = "transaction.condition"
ACTION = "transaction.action."
CODES = DOCS + "response-codes"
ERRORS = "https://support.nmi.com/hc/en-gb/articles/360033371552-Processor-Errors"
CHECK_GUIDE = "https://support.nmi.com/hc/en-gb/articles/16172046403345-Electronic-Check-Processing-Virtual-Terminal-Guide"
CARROT = "CarrotCat-Corp/PaymentGatewayDotnet"
CARROT_REV = "4e290df0694e9f351f12c2ff2f7c8da0be063793"
CONDITION_PATH = "PaymentGatewayDotnet/QueryApi/Enums/Condition.cs"
MEDUSA = "Kaelbroersma/medusa-payment-nmi"
MEDUSA_REV = "cadb8871fb5085072a6f8442136e944c6174de80"
FIXTURE_PATH = "tests/nmi-client-resilience.test.ts"
DECODER = f"https://github.com/{CARROT}/blob/{CARROT_REV}/{CONDITION_PATH}"
FIXTURE = f"https://github.com/{MEDUSA}/blob/{MEDUSA_REV}/{FIXTURE_PATH}"
INPUTS = {
    "sendmerchantchargebackaddedevent.md": DOCS + "sendmerchantchargebackaddedevent.md",
    "sendmerchantretrievaladdedevent.md": DOCS + "sendmerchantretrievaladdedevent.md",
    "check-status.md": DOCS + "check-status.md",
    "chargeback-events.md": DOCS + "chargeback-events.md",
    "query.md": DOCS + "query.md",
    "response-codes.md": CODES + ".md",
    "check-guide.json": "https://support.nmi.com/api/v2/help_center/en-gb/articles/16172046403345.json",
    "processor-errors.json": "https://support.nmi.com/api/v2/help_center/en-gb/articles/360033371552.json",
    "Condition.cs": f"https://raw.githubusercontent.com/{CARROT}/{CARROT_REV}/{CONDITION_PATH}",
    "nmi-client-resilience.test.ts": f"https://raw.githubusercontent.com/{MEDUSA}/{MEDUSA_REV}/{FIXTURE_PATH}",
}
PATTERNS = {QUERY: {CONDITION: "[a-z]+(?:_[a-z]+)*", ACTION + "action_type": "[a-z][a-z0-9_]*",
                    ACTION + "success": "[0-9]", ACTION + "response_code": "[0-9]{3}"},
            GATEWAY_HOOKS: {EVENT: EVENT_PATTERN, CHECK_ACTION: "[a-z][a-z0-9_]*"},
            SIGNUP_HOOKS: {EVENT: EVENT_PATTERN}}


def read(name, directory):
    if directory:
        return (directory / name).read_text(encoding="utf-8-sig")
    request = Request(INPUTS[name], headers={"User-Agent": "decline-source-verifier"})
    with urlopen(request, timeout=25) as stream:
        return stream.read().decode("utf-8-sig")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def openapi(markdown):
    return json.loads(markdown.split("````json\n", 1)[1].split("\n````", 1)[0])


def article_text(html):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", html)).split())


def query_sources(docs):
    page = DOCS + "query"
    spec = openapi(docs["query.md"])
    operation = spec["paths"]["/query.php"]["post"]
    conditions = operation["requestBody"]["content"]["application/x-www-form-urlencoded"]["schema"]["properties"]["condition"]
    digest = hashlib.sha256(conditions["description"].encode()).hexdigest()
    require(digest == "faa68881a8ee904d91ee2467873e8562986692efb01f0ac62a9e81d0d1402e47", "Review changed condition meanings")
    decoder = docs["Condition.cs"]
    literals = re.findall(r'case "([a-z_]+)":', decoder)
    require(set(literals) == set(conditions["enum"]), "Query filter and response decoder disagree")
    sources = {}
    for code in literals:
        line = decoder[:decoder.index(f'case "{code}"')].count("\n") + 1
        sources[QUERY, CONDITION, code] = [(page, code), (DECODER + f"#L{line}", code)]

    xml = operation["description"].split("```xml\n", 1)[1].split("\n```", 1)[0]
    transaction = ElementTree.fromstring(xml).find("transaction")
    require(transaction.findtext("condition") in literals, "Unexpected transaction XML condition")
    for action in transaction.findall("action"):
        for field in ("action_type", "success", "response_code"):
            code = action.findtext(field)
            require(code, f"Query action missing {field}")
            sources[QUERY, ACTION + field, code] = [(page, code)]

    # This independent client's XML fixture exercises a failed sale, a separate successful
    # void and an authorization. The test supplies the 200 code through the XML template.
    fixture = docs["nmi-client-resilience.test.ts"]
    require('<action_type>${o.type ?? "sale"}</action_type>' in fixture and
            '<response_code>${o.code ?? "100"}</response_code>' in fixture, "Query fixture bindings changed")
    for action, success in re.findall(r"<action><action_type>(\w+)</action_type><success>([01])</success></action>", fixture):
        for field, code in (("action_type", action), ("success", success)):
            sources.setdefault((QUERY, ACTION + field, code), []).append((FIXTURE + "#L430-L431", code))
    require('queryXml(txnXml({ condition: "pending", type: "auth" }))' in fixture, "Missing Query auth case")
    sources[QUERY, ACTION + "action_type", "auth"] = [(page, "auth"), (FIXTURE + "#L185", "auth")]
    require('queryXml(txnXml({ condition: "failed", success: "0", text: "DECLINE", code: "200" }))' in fixture
            and re.search(r"^\|\s*200\s*\|", docs["response-codes.md"], re.M), "Missing Query decline evidence")
    sources[QUERY, ACTION + "response_code", "200"] = [(CODES, "200"), (FIXTURE + "#L214", "200")]

    article = json.loads(docs["processor-errors.json"])["article"]["body"]
    table = re.search(r"<table\b[^>]*>.*?</table>", article, re.S)[0]
    words = article_text(table)
    require(hashlib.sha256(words.encode()).hexdigest() == "fceb0857ff96d54e55c4a0c3c935730579be797e69bdf06600e66994197a260a"
            and "<response_code>410</response_code>" in unescape(article), "Review changed Query processor error evidence")
    for code in re.findall(r"<td\b[^>]*>\s*(\d{3})\s*</td>", table):
        sources[QUERY, ACTION + "response_code", code] = [(ERRORS, code)]
    # The support article also describes this mapping on the immediate API response.
    text = article_text(article)
    nuvei = re.search(r"On Nuvei \(Pivotal\) card transactions,[^.]+\.", text)
    require(nuvei and hashlib.sha256(nuvei[0].encode()).hexdigest() ==
            "094950a0e32a7f758823fc76ed916f7e28888d38d43cc83bb066876c5932fb68" and
            "some methods such as API will show the code" in text, "Review changed Direct Post 440 evidence")
    return sources


def gateway_webhook_sources(docs):
    check_outcomes = {
        "transaction.check.status.settle": ("complete", "settle", "marked as settled", "checks are funded"),
        "transaction.check.status.return": ("failed", "check_return", "before the funds are deposited", "a transaction is rejected"),
        "transaction.check.status.latereturn": ("failed", "check_late_return", "after the merchant was funded", "funding is pulled back"),
    }
    guide = article_text(json.loads(docs["check-guide.json"])["article"]["body"])
    statements = re.findall(r"(?:When checks are funded,|A (?:Late )?Return is when )[^.]+\.", guide)
    digest = hashlib.sha256("\n".join(statements).encode()).hexdigest()
    require(digest == "5a5949d555aebafdf3de848a27828114d835dd7fa43ce9dbb3abfcd86a9ee38a",
            "Review changed check funding and return definitions")
    sources = {}
    for name in ("check-status", "chargeback-events"):
        page = DOCS + name
        markdown = docs[name + ".md"]
        listed = set(re.findall(r"^\|\s*([a-z_]+(?:\.[a-z_]+)+)\s*\|", markdown, re.M))
        examples = re.findall(r"^```json [^\n]*\n(.*?)\n```", markdown, re.M | re.S)
        events = [json.loads(block) for block in examples]
        require(listed and listed == {e["event_type"] for e in events}, f"{name}: event table and samples differ")
        for event in events:
            code, body = event["event_type"], event["event_body"]
            sources[GATEWAY_HOOKS, EVENT, code] = [(page, code)]
            if name == "check-status":
                action = body["action"]
                require(body["transaction_type"] == "ck" and action["success"] == "1" and action["response_code"] == "100",
                        "Review changed check action result")
                condition, action_type, event_quote, action_quote = check_outcomes[code]
                require((body["condition"], action["action_type"]) == (condition, action_type),
                        "Review changed event, condition and action combination")
                require(event_quote in guide and action_quote in guide, "Missing funding guide citation")
                sources[GATEWAY_HOOKS, EVENT, code].append((CHECK_GUIDE, event_quote))
                sources[GATEWAY_HOOKS, CHECK_ACTION, action_type] = [(page, action_type), (CHECK_GUIDE, action_quote)]
            else:
                require(body["chargebacks"] and all(item["reason"] for item in body["chargebacks"]),
                        "Review changed chargeback batch structure")
    return sources


def generate(directory):
    docs = {name: read(name, directory) for name in INPUTS}
    sources = query_sources(docs)
    sources.update(gateway_webhook_sources(docs))
    for slug in ("sendmerchantchargebackaddedevent", "sendmerchantretrievaladdedevent"):
        spec = openapi(docs[slug + ".md"])
        (code, webhook), = spec["webhooks"].items()
        payload = webhook["post"]["requestBody"]["content"]["application/json"]
        sample = payload["examples"]["eventExample"]["value"]
        require(code == sample["event_type"] and code in spec["components"]["schemas"]["event-types"]["enum"]
                and set(payload["schema"]["properties"]["event_body"]["required"]) <= sample["event_body"].keys(),
                f"Review changed Payments Sign-Up webhook {code}")
        sources[SIGNUP_HOOKS, EVENT, code] = [(DOCS + slug, code)]
    entries = []
    with (ROOT / "scripts/nmi_reporting.tsv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            api, field, code = (row[k] for k in ("api", "field", "code"))
            citations = sources.pop((api, field, code))
            require(re.fullmatch(PATTERNS[api][field], code), f"Invalid {field} code {code}")
            entries.append({"processor": "nmi", **row, "audience": "merchant", "cardStatus": "unknown", "rules": [],
                            "sources": [{"url": url, "checkedAt": "2026-12-03", "quote": quote} for url, quote in citations]})
    require(not sources, f"Missing reviewed rows for {list(sources)}")
    counts = defaultdict(Counter)
    for row in entries:
        counts[row["api"]][row["field"]] += 1
    profiles = [{"processor": "nmi", "api": api, "fields": dict(counts[api]), "codePatterns": patterns}
                for api, patterns in PATTERNS.items()]
    return {"processors": profiles, "entries": entries}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-dir", type=Path, help="Read the named public inputs offline")
    parser.add_argument("--check", action="store_true", help="Compare the generated profiles to the catalog")
    args = parser.parse_args()
    shard = generate(args.source_dir)
    if args.check:
        catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
        for group, expected in shard.items():
            actual = [row for row in catalog_collection(catalog, group) if row["processor"] == "nmi" and row["api"] in PATTERNS]
            # The indexed catalog groups entries by field. Compare the rows without their order.
            canonical = lambda row: json.dumps(row, ensure_ascii=False, sort_keys=True)
            require(sorted(map(canonical, actual)) == sorted(map(canonical, expected)),
                    f"Published NMI reporting {group} differ")
        print(f"Verified {len(shard['entries'])} NMI reporting assignments.")
    else:
        print(json.dumps(shard, indent=2, ensure_ascii=False))
