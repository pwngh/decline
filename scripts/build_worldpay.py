"""Reproduce the Worldpay Access Card Payments v7 authorization profile."""
import argparse
from catalog_format import catalog_collection
from citation_excerpts import with_excerpts
import csv
import hashlib
from html import unescape
import json
from pathlib import Path
import re
import sys
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
NS = {"processor": "worldpay", "api": "access-card-payments-v7"}
DOCS = "https://docs.worldpay.com/access/"
SPEC_URL = DOCS + "_bundle/products/card-payments/@v7/openapi.json?download="
RESPONSE_SHA = "b738107f776b3dbff056fc536018efcbbc0dfdce32db1c864695826417da5a98"
MEDIA = "application/vnd.worldpay.payments-v7+json"
REF = "#/components/schemas/"
ADVICE = "advice.code"
ADVICE_URL = DOCS + "products/reference/refusal-response"
ADVICE_HEADING = "refusal-advice-codes"
ADVICE_TABLE_SHA = "f4b460021f136bf95ecdcd535f74899e90d68cd86ffa12de4c2d5decd760a498"
ADVICE_CONTEXT_SHA = "39a6f338358ffc36fa02be699ea550c15e4d9bd7209432bed1646b1b4841913f"
RISK_GUIDE_SHA = "a7f4918a9061d9afc498d1ebd28f1e5c180839af776e156d944684da953c0543"
PAYPAL_REV = "90e8041ffe02d80c452d2b476bedd59a8d219bdc"
PAYPAL_SHA = "14db0b9e0d7440e38595b823724599edc7ab8b7a2b41ac442463e81b7d477fd6"
PAYPAL_PATH = "openapi/checkout_orders_v2.json"
RISK_FIELDS = {key: f"riskFactors[].{key}" for key in ("type", "risk", "detail")}
PATTERNS = {"outcome": "[A-Za-z]+(?: [A-Za-z]+)*", ADVICE: "[0-9]{2}",
            **{field: "[A-Za-z]+" for field in RISK_FIELDS.values()}}
OPERATIONS = (
    ("customerInitiatedTransactions", "authorize", "", "authorize-a-payment"),
    ("merchantInitiatedTransactions", "recurring", "_mit", "repeat-payments"),
)
OUTCOMES = {
    "authorized": "payments_authorize_201_response",
    "Sent for Settlement": "payments_sentForSettlement_201_response",
    "refused": "payments_authorize_201_refusal",
}


def read_source(cache, filename, url):
    if cache:
        return (cache / filename).read_bytes()
    with urlopen(url, timeout=25) as response:
        return response.read()


def cite(url, quote):
    return {"url": url, "quote": quote, "checkedAt": "2026-12-03"}


def response_digest(spec):
    """Pin both HTTP 201 definitions, examples and the schemas they reference transitively."""
    responses = {}
    for endpoint, _, _, _ in OPERATIONS:
        post = spec["paths"]["/cardPayments/" + endpoint]["post"]
        responses[endpoint] = {"operationId": post["operationId"], "201": post["responses"]["201"]}

    schemas = {}
    pending = [responses]
    while pending:
        node = pending.pop()
        if isinstance(node, dict):
            pending.extend(node.values())
        elif isinstance(node, list):
            pending.extend(node)
        elif isinstance(node, str) and node.startswith(REF) and node not in schemas:
            # The discriminator mappings also refer to schemas outside a $ref key.
            schemas[node] = spec["components"]["schemas"][node[len(REF):]]
            pending.append(schemas[node])

    scoped = {"responses": responses, "schemas": schemas}
    return hashlib.sha256(json.dumps(scoped, sort_keys=True, separators=(",", ":")).encode()).hexdigest()


def authorization_responses(cache):
    spec = json.loads(read_source(cache, "card-payments-v7.json", SPEC_URL))
    if (spec["openapi"], spec["info"]["title"], spec["info"]["version"]) != ("3.0.1", "Card Payments", "7"):
        raise ValueError("Unexpected Worldpay API version")
    if response_digest(spec) != RESPONSE_SHA:
        raise ValueError("The Worldpay v7 authorization responses or their schemas changed. Review before updating RESPONSE_SHA.")
    schemas = spec["components"]["schemas"]
    responses = {}
    for endpoint, operation_id, suffix, guide in OPERATIONS:
        operation = spec["paths"]["/cardPayments/" + endpoint]["post"]
        media = operation["responses"]["201"]["content"][MEDIA]
        result = media["schema"]
        mapping = {code: REF + name + suffix for code, name in OUTCOMES.items()}
        if (operation["operationId"] != operation_id
                or result["discriminator"] != {"propertyName": "outcome", "mapping": mapping}
                or {item["$ref"] for item in result["oneOf"]} != set(mapping.values())):
            raise ValueError(f"Unexpected Worldpay authorization outcomes for {endpoint}")
        for name in OUTCOMES.values():
            branch = schemas[name + suffix]
            if "outcome" not in branch["required"] or branch["properties"]["outcome"]["type"] != "string":
                raise ValueError(f"Unexpected outcome field for {name + suffix}")
        examples = media["examples"]
        for label, expected in (("Successful payment authorization", "authorized"),
                                ("Refused payment authorization", "refused")):
            if examples[label]["value"]["outcome"] != expected:
                raise ValueError(f"Unexpected Worldpay response example for {endpoint}: {label}")
        responses[guide] = examples
    cit = responses["authorize-a-payment"]
    auto = cit["Successful payment authorization (requestAutoSettlement enabled)"]["value"]
    partial = cit["Successful payment authorization for a partial amount"]["value"]
    if (auto["outcome"] != "Sent for Settlement" or partial["outcome"] != "authorized"
            or partial["amounts"]["partialAuthorization"] is not True
            or partial["amounts"]["totalAuthorized"] >= partial["amounts"]["requested"]):
        raise ValueError("Unexpected Worldpay auto-settlement or partial authorization example")
    return schemas, responses


def normalize_text(markup):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def risk_factor_rows(cache, schemas):
    guides = []
    for _, _, suffix, guide in OPERATIONS:
        for name in OUTCOMES.values():
            branch = schemas[name + suffix]
            if (branch["properties"]["riskFactors"] != {"$ref": REF + "riskFactors"}
                    or "riskFactors" in branch["required"]):
                raise ValueError(f"Unexpected riskFactors binding on {name + suffix}")
        url = DOCS + "products/card-payments/" + guide
        document = read_source(cache, guide + ".html", url).decode("utf-8")
        heading = document.index('<div id="riskfactors"')
        start = document.index("</h4>", heading) + len("</h4>")
        end = document.index("</table>", start) + len("</table>")
        section = normalize_text(document[start:end])
        if hashlib.sha256(section.encode()).hexdigest() != RISK_GUIDE_SHA:
            raise ValueError(f"The Worldpay risk factor table or scope changed for {guide}")
        guides.append(url + "#riskfactors")

    array = schemas["riskFactors"]
    item = array["items"]
    if (array["type"] != "array" or item["type"] != "object" or set(item["required"]) != {"type", "risk"}
            or set(item["properties"]) != set(RISK_FIELDS)):
        raise ValueError("Unexpected Worldpay risk factor structure")
    rows = {}
    for key, field in RISK_FIELDS.items():
        prop = item["properties"][key]
        if prop["type"] != "string" or not prop["enum"]:
            raise ValueError(f"Expected a Worldpay string enum for {field}")
        for code in prop["enum"]:
            rows[field, code] = [cite(url, code) for url in guides]
    return rows


def published_advice(cache):
    document = read_source(cache, "refusal-response.html", ADVICE_URL).decode("utf-8")
    heading = document.index(f'<div id="{ADVICE_HEADING}"')
    after_heading = document.index("</h3>", heading) + len("</h3>")
    section = document[after_heading:]
    table = re.search(r"<table\b.*?</table>", section, re.S)
    if not table:
        raise ValueError("Missing the Worldpay refusal advice table")
    cells = [
        [normalize_text(cell) for cell in re.findall(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", row, re.S)]
        for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", table[0], re.S)
    ]
    note = re.search(r"<p\b[^>]*>.*?</p>", section[table.end():], re.S)
    if not note:
        raise ValueError("Missing the Worldpay refusal advice scope note")
    normalized_table = json.dumps(cells, ensure_ascii=False, separators=(",", ":"))
    context = normalize_text(section[:table.start()]) + "\n" + normalize_text(note[0])
    if (hashlib.sha256(normalized_table.encode()).hexdigest() != ADVICE_TABLE_SHA
            or hashlib.sha256(context.encode()).hexdigest() != ADVICE_CONTEXT_SHA):
        raise ValueError("The reviewed Worldpay refusal advice table or its scope changed")
    codes = [row[0] for row in cells[1:]]
    if len(codes) != 13 or len(set(codes)) != 13 or any(not re.fullmatch(PATTERNS[ADVICE], code) for code in codes):
        raise ValueError("Unexpected Worldpay advice identifiers")
    return codes


def paypal_advice_lines(cache):
    remote = f"https://raw.githubusercontent.com/paypal/paypal-rest-api-specifications/{PAYPAL_REV}/{PAYPAL_PATH}"
    raw = read_source(cache, "checkout_orders_v2.json", remote)
    if hashlib.sha256(raw).hexdigest() != PAYPAL_SHA:
        raise ValueError("The corroborating PayPal advice source changed")
    response = json.loads(raw)["components"]["schemas"]["processor_response"]
    codes = response["properties"]["payment_advice_code"]["enum"]
    lines = raw.decode().splitlines()
    field_line = lines.index('                    "payment_advice_code": {')
    start = lines.index('                        "enum": [', field_line) + 1
    if [json.loads(line.strip().rstrip(",")) for line in lines[start:start + len(codes)]] != codes:
        raise ValueError("Unexpected PayPal advice assignments")
    return {code: line for line, code in enumerate(codes, start + 1)}


def source_rows(cache):
    schemas, responses = authorization_responses(cache)
    for _, _, suffix, guide in OPERATIONS:
        branch = schemas[OUTCOMES["refused"] + suffix]
        example = responses[guide]["Refused payment authorization"]["value"]
        if (branch["properties"]["advice"]["$ref"] != REF + "advice"
                or "advice" in branch["required"] or example["advice"]["code"] != "01"):
            raise ValueError(f"Unexpected advice field on the Worldpay refusal for {guide}")
    advice = schemas["advice"]
    if advice["properties"]["code"]["type"] != "string" or "code" not in advice["required"]:
        raise ValueError("Unexpected advice code type on Worldpay refusals")
    rows = {
        ("outcome", code): [cite(f"{DOCS}products/card-payments/{guide}#response", code) for guide in responses]
        for code in OUTCOMES
    }
    rows.update(risk_factor_rows(cache, schemas))
    paypal = paypal_advice_lines(cache)
    paypal_blob = f"https://github.com/paypal/paypal-rest-api-specifications/blob/{PAYPAL_REV}/{PAYPAL_PATH}"
    for code in published_advice(cache):
        if code not in paypal:
            raise ValueError(f"Worldpay advice code lacks licensed corroboration: {code}")
        rows[ADVICE, code] = [
            cite(f"{ADVICE_URL}#{ADVICE_HEADING}", code),
            cite(DOCS + "products/card-payments/openapi/other/authorize", ADVICE),
            cite(f"{paypal_blob}#L{paypal[code]}", code),
        ]
    return rows


def build(cache):
    evidence = source_rows(cache)
    counts = dict.fromkeys(PATTERNS, 0)
    entries = []
    with (ROOT / "scripts/worldpay.tsv").open(encoding="utf-8", newline="") as stream:
        for row in csv.DictReader(stream, delimiter="\t"):
            field, code = row["field"], row["code"]
            if (field, code) not in evidence:
                raise ValueError(f"Duplicate or unsupported Worldpay assignment: {field} {code}")
            entries.append({**NS, **row, "rules": [], "sources": evidence.pop((field, code))})
            counts[field] += 1
    if evidence:
        raise ValueError(f"Missing Worldpay explanations for {list(evidence)}")
    return {"processors": [{**NS, "fields": counts, "codePatterns": PATTERNS}], "entries": with_excerpts(entries)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Read the reviewed Worldpay and PayPal sources listed in docs/coverage.md from this directory")
    parser.add_argument("--check", action="store_true", help="Compare the generated profile with the catalog")
    args = parser.parse_args()
    expected = build(args.upstream)
    if not args.check:
        print(json.dumps(expected, ensure_ascii=False, indent=2))
        return
    catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
    for key, rows in expected.items():
        actual = [row for row in catalog_collection(catalog, key) if all(row[field] == value for field, value in NS.items())]
        if actual != rows:
            sys.exit(f"Worldpay {key} differ from the reviewed build")
    print(f"Verified {len(expected['entries'])} Worldpay v7 assignments.")


if __name__ == "__main__":
    main()
