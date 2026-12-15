"""Rebuild the Braintree Node transaction profile from its SDK and public reference."""
import argparse
from catalog_format import catalog_entries
from citation_excerpts import with_excerpts
import csv
import hashlib
import html
import json
import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.request import Request, urlopen

import build_nacha
from catalog_ranges import field_count

ROOT = Path(__file__).resolve().parents[1]
NS = {"processor": "braintree", "api": "node"}
REPO = "braintree/braintree_node"
REV = "5a28ddb21445e36e4b5dc5bae8d6115a23553d37"
SDK_PATH = "lib/braintree/transaction.js"
SDK = f"https://raw.githubusercontent.com/{REPO}/{REV}/{SDK_PATH}"
BLOB = f"https://github.com/{REPO}/blob/{REV}/{SDK_PATH}"
FIXTURE = "test/integration/braintree/transaction_gateway_spec.js"
ADVICE = "merchantAdviceCode"
DOCS = "https://developer.paypal.com/braintree/docs/reference"
TX = DOCS + "/response/transaction/node"
CODES = DOCS + "/general/processor-responses/"
ACH = "https://developer.paypal.com/braintree/articles/guides/payment-methods/ach"
ACH_FIELD = "achReturnCode"
# Braintree lists these common returns and refers to Nacha for the remainder.
ACH_RETURNS = ("R01", "R02", "R03", "R07", "R08", "R10", "R29")
ACH_REVIEWED = "2026-12-14"
# The REST SDKs other than Node name this rejection reason. The Node SDK returns the gateway's string unchanged.
PHP_REPO = "braintree/braintree_php"
PHP_REV = "5b201c452ece50dc96c2125f76843a5a76ef6022"
PHP_PATH = "lib/Braintree/Transaction.php"
GRAPHQL = "https://developer.paypal.com/braintree/graphql/reference/types/gateway-rejection-reason"
OTHER_SDK_REASONS = {"excessive_retry": (185, "EXCESSIVE_RETRY")}
URLS = {"transaction.js": SDK, "tx.html": TX, "auth.html": CODES + "authorization-responses",
        "settlement.html": CODES + "settlement-responses", "statuses.html": DOCS + "/general/statuses",
        "advice.html": DOCS + "/general/merchant-responses/merchant-advice-codes",
        "transaction_gateway_spec.js": f"https://raw.githubusercontent.com/braintree/braintree_node/{REV}/{FIXTURE}",
        "ach.html": ACH, "addenda99.go": build_nacha.RAW, "gateway-rejection-reason.html": GRAPHQL,
        "Transaction.php": f"https://raw.githubusercontent.com/{PHP_REPO}/{PHP_REV}/{PHP_PATH}"}
PATTERNS = {"status": "[a-z]+(?:_[a-z]+)*", "gatewayRejectionReason": "[a-z]+(?:_[a-z]+)*",
            "processorResponseType": "[a-z]+(?:_[a-z]+)*", "processorResponseCode": "[0-9]{4}",
            "processorSettlementResponseCode": "[0-9]{4}", "avsPostalCodeResponseCode": "[A-Z]",
            "avsStreetAddressResponseCode": "[A-Z]", "avsErrorResponseCode": "[A-Z]", "cvvResponseCode": "[A-Z]",
            ADVICE: "[0-9]{2}", ACH_FIELD: "R[0-9]{2}|RJCT"}
NUMERIC = {"processorResponseCode": "auth.html", "processorSettlementResponseCode": "settlement.html", ADVICE: "advice.html"}
SDK_ENUMS = {"status": "Status", "gatewayRejectionReason": "GatewayRejectionReason"}
DIGESTS = {"advice.html": "43fa74fdd77d0eadefe95cb7b8c40726475577ef2431b77fd6ce2c2d18fd875c",
           "transaction_gateway_spec.js": "41e529df3223999e03394e1a448f170fe4b2ef2325c41579214e53c688abaf3a",
           "transaction.js": "a46b84421e63ef01f87420de52cc222ce369183eb16510b370226a0bde222f46",
           "Transaction.php": "a57928cb8c410147b62d5ef52318ff7bd3e4139b57471d86e4e0bfcfa14b3e2d",
           "auth.html": "cfe9a902136c2314ae14ed12d5cce44a2a72a2e7d0b414b63c26dd2e12b4b26b", "settlement.html": "b775648066212de422de7aa19a66f3a92978a2059e9e2ae812e1ae3a906a06d6"}


def read(name, cache):
    if cache:
        return (cache / name).read_bytes()
    request = Request(URLS[name], headers={"User-Agent": "Decline-Catalog-Source-Check/1.0"})
    with urlopen(request, timeout=30) as source:
        return source.read()


def check_digest(data, name):
    if hashlib.sha256(data).hexdigest() != DIGESTS[name]:
        raise ValueError(f"The reviewed source changed: {name}")


class Tables(HTMLParser):
    """Read text and semantic cell boundaries while ignoring presentation markup."""
    def __init__(self):
        super().__init__()
        self.rows = []
        self.row = None
        self.cell = None

    def handle_starttag(self, tag, attrs):
        if tag == "tr":
            self.row = []
        elif self.row is not None and tag in {"th", "td"}:
            self.cell = []

    def handle_data(self, data):
        if self.cell is not None:
            self.cell.append(data)

    def handle_endtag(self, tag):
        if tag in {"td", "th"} and self.cell is not None:
            self.row.append(" ".join("".join(self.cell).split()))
            self.cell = None
        elif tag == "tr" and self.row:
            self.rows.append(self.row)
            self.row = None


def numeric_table(page, name):
    parser = Tables()
    parser.feed(page)
    # Pin the published meanings and the range label too, without bundling the table text.
    if name == "advice.html":
        header, *rows = parser.rows
        if header != ["Merchant Advice Code", "Merchant Advice Code Text"] or any(
                len(row) != 2 or not re.fullmatch(r"[0-9]{2}", row[0]) for row in rows):
            raise ValueError("Unexpected Mastercard merchant advice table")
    else:
        rows = [r for r in parser.rows if re.fullmatch(r"[0-9]{4}(?:-[0-9]{4})?", r[0])]
    check_digest(json.dumps(rows, ensure_ascii=False, separators=(",", ":")).encode(), name)
    return rows


def cite(url, quote, checked="2026-12-03"):
    return {"url": url, "quote": quote, "checkedAt": checked}


def anchor(field):
    return re.sub(r"(?<!^)([A-Z])", r"_\1", field).lower()


def transaction_list(page, field):
    section = page.split(f'id="{anchor(field)}"', 1)[1].split('api-table-row grand-master-parent', 1)[0]
    return [html.unescape(value).strip('"') for value in re.findall(r'<li><code>([^<]+)</code>', section)]


# Transaction.Status.All() collects the literal properties of Status. A different helper needs review.
ALL_HELPER_DIGESTS = {
    "917413add0de2ebd1639a41804144ae960e0153bb3283ce4d61eb65f9c1d7015",  # reviewed SDK revision
    "13e8ad64d4945214b6571be0e71c5df3efc17f02fac7e47f0a664fcd956fe321",  # ca97e6b, before Prettier
}


# Mask JS strings and comments when locating declarations. Keep all character and line offsets for the citations.
_JS_NONCODE = re.compile(r"""//[^\n]*|/\*[\s\S]*?(?:\*/|\Z)|"(?:\\[\s\S]|[^"\\])*(?:"|\Z)|'(?:\\[\s\S]|[^'\\])*(?:'|\Z)|`(?:\\[\s\S]|[^`\\])*(?:`|\Z)""")


def sdk_enums(lines):
    """Read static objects assigned by Transaction.initClass and retain the two catalog fields' source lines."""
    source = "\n".join(lines)
    def spaces(match):
        return re.sub(r"[^\n]", " ", match[0])

    masked = _JS_NONCODE.sub(spaces, source)
    code = [line.rstrip() for line in masked.split("\n")]
    without_comments = _JS_NONCODE.sub(lambda m: spaces(m) if m[0].startswith("/") else m[0], source)
    members = [line.rstrip() for line in without_comments.split("\n")]
    class_line = "class Transaction extends AttributeSetter {"
    init = "  static initClass() {"
    if code.count(class_line) != 1 or code.count(init) != 1 or code.count("Transaction.initClass();") != 1:
        raise ValueError("Expected one Braintree Transaction.initClass definition and call")
    start = code.index(init)
    if start != code.index(class_line) + 1:
        raise ValueError("Braintree's enum initializer changed class")
    end = code.index("  }", start)
    if code.index("Transaction.initClass();") <= end:
        raise ValueError("Expected the Braintree enum initializer to run after its definition")
    fields = {}
    for field, name in SDK_ENUMS.items():
        binding = f"    this.{name} = {{"
        target = rf"""(?:this|Transaction)\s*(?:\.\s*{name}\b|\[\s*["']{name}["']\s*\])"""
        # Count the declaration and recognizable writes. Other code may read the SDK constants.
        property_access = r"(?:\s*(?:\.\s*[\w$]+|\[[^\]\n]+\]))"
        write = re.compile(rf"\b{target}{property_access}*\s*=(?!=|>)"
                           rf"|\bdelete\s+{target}{property_access}"
                           rf"|\bObject\.(?:assign|defineProperty|defineProperties)\s*\(\s*{target}\s*,")
        count = sum(1 for match in write.finditer(without_comments) if masked[match.start()] != " ")
        if count != 1 or binding not in code[start + 1:end]:
            raise ValueError(f"Expected a single static assignment for Braintree Transaction.{name}")
        opening = code.index(binding, start + 1, end)
        preceding = "\n".join(code[start + 1:opening]).strip()
        if preceding and (not preceding.endswith(";") or preceding.count("{") != preceding.count("}")):
            raise ValueError(f"Expected a direct Braintree Transaction.{name} declaration")
        close = code.index("    };", opening + 1, end)
        fields[field] = sdk_members(members, name, opening, close)
    return fields


def sdk_members(lines, name, opening, close):
    values = {}
    members = set()
    end = close
    while end > opening + 1 and not lines[end - 1]:
        end -= 1
    i = opening + 1
    while i < end:
        if not lines[i]:
            i += 1
            continue
        if lines[i] == "      All() {":
            helper_end = end if lines[end - 1] == "      }" else lines.index("      },", i + 1, end) + 1
            helper = "\n".join(lines[i:helper_end]) + "\n"
            if name != "Status" or "All" in members or hashlib.sha256(helper.encode()).hexdigest() not in ALL_HELPER_DIGESTS:
                raise ValueError(f"Unrecognized Braintree Transaction.{name}.All helper")
            members.add("All")
            i = helper_end
            continue
        member = re.fullmatch(r"""      ([A-Za-z][A-Za-z0-9]*): (?:"([^"\\]+)"|'([^'\\]+)')(,?)""", lines[i])
        if not member or (not member[4] and i != end - 1):
            raise ValueError(f"Unexpected Braintree Transaction.{name} member at line {i + 1}")
        key, double_quoted, single_quoted, _ = member.groups()
        value = double_quoted or single_quoted
        if key == "All" or key in members or value in values:
            raise ValueError(f"Unexpected or duplicate Braintree Transaction.{name} member at line {i + 1}")
        members.add(key)
        values[value] = i + 1
        i += 1
    if not values or (name == "Status" and "All" not in members):
        raise ValueError(f"Incomplete Braintree Transaction.{name} declaration")
    return values


def build(cache):
    sdk = read("transaction.js", cache)
    check_digest(sdk, "transaction.js")
    enums = sdk_enums(sdk.decode().splitlines())
    page = read("tx.html", cache).decode()
    statuses = read("statuses.html", cache).decode()
    headings = dict(re.findall(r'<h3\b[^>]*\bid="([^"]+)"[^>]*>\s*<span>([^<]+)</span>', statuses))
    refs = {}
    ranges = {}
    decline_types = {}
    for field in PATTERNS:
        if f'id="{anchor(field)}"' not in page:
            raise ValueError(f"Missing Node transaction field binding for {field}")
        field_url = TX + "#" + anchor(field)
        if field in NUMERIC:
            name = NUMERIC[field]
            for cells in numeric_table(read(name, cache).decode(), name):
                label = cells[0]
                code, separator, last = label.partition("-")
                if field == "processorResponseCode" and len(cells) == 4:
                    classification = cells[3].lower()
                    if classification not in {"hard", "soft"}:
                        raise ValueError(f"Unknown Braintree decline type for {label}: {classification}")
                    decline_types[code] = classification
                if separator:
                    ranges[field, code] = {"first": code, "last": last}
                refs[field, code] = [cite(URLS[name], label), cite(field_url, field)]
        elif field in SDK_ENUMS:
            values = enums[field]
            if field == "gatewayRejectionReason" and values.keys() != set(transaction_list(page, field)):
                raise ValueError("Braintree's gateway-rejection constants and public Node reference disagree")
            for code, line in values.items():
                source = cite(f"{BLOB}#L{line}", code)
                if field == "status":
                    refs[field, code] = [source]
                    if code != "authorizing":
                        section = code.replace("_", "-")
                        refs[field, code].append(cite(URLS["statuses.html"] + "#" + section, headings[section]))
                else:
                    refs[field, code] = [source, cite(field_url, field)]
            if field == "gatewayRejectionReason":
                refs.update(other_sdk_reasons(cache, values, field_url))
        else:
            for code in transaction_list(page, field):
                refs[field, code] = [cite(field_url, code)]
    fixture = read("transaction_gateway_spec.js", cache)
    check_digest(fixture, "transaction_gateway_spec.js")
    assertion = 'assert.equal(response.transaction.merchantAdviceCode, "01");'
    line = [s.strip() for s in fixture.decode().splitlines()].index(assertion) + 1
    refs[ADVICE, "01"].append(cite(f"https://github.com/braintree/braintree_node/blob/{REV}/{FIXTURE}#L{line}", "01"))
    refs[ADVICE, "41"].append(cite("https://www.mastercard.com/content/dam/mccom/shared/business/support/rules-pdfs/mastercard-rules.pdf#page=145", "41"))
    returns, reject = ach_returns(cache, fixture, TX + "#" + anchor(ACH_FIELD))
    refs[ACH_FIELD, "RJCT"] = reject
    with (ROOT / "scripts/braintree.tsv").open(encoding="utf-8", newline="") as file:
        rows = list(csv.DictReader(file, delimiter="\t"))
    if len(refs) != len(rows) or refs.keys() != {(r["field"], r["code"]) for r in rows}:
        raise ValueError("The reviewed Braintree assignments differ from the published source")
    entries = [{**NS, **r, "rules": [], "sources": refs[r["field"], r["code"]]} for r in rows]
    entries.extend(returns)
    for row in entries:
        if row["field"] == "processorResponseCode" and row["code"] in decline_types:
            row["processorDeclineType"] = decline_types[row["code"]]
        bounds = ranges.get(identity(row))
        if bounds:
            row["codeRange"] = bounds
    counts = {field: field_count((row for row in entries if row["field"] == field), pattern)
              for field, pattern in PATTERNS.items()}
    return {"processors": [{**NS, "fields": counts, "codePatterns": PATTERNS}], "entries": with_excerpts(entries)}


def other_sdk_reasons(cache, node_values, field_url):
    """Cite a gateway rejection reason that Braintree's other REST SDKs and GraphQL schema name."""
    source = read("Transaction.php", cache)
    check_digest(source, "Transaction.php")
    lines = source.decode().splitlines()
    schema = read("gateway-rejection-reason.html", cache).decode()
    refs = {}
    for code, (line, member) in OTHER_SDK_REASONS.items():
        if code in node_values:
            raise ValueError(f"The Node SDK now names {code}. Cite its constant instead")
        if lines[line - 1].split() != ["const", member, "=", f"'{code}';"] or not re.search(rf"\b{member}\b", schema):
            raise ValueError(f"Review Braintree's evidence for gateway rejection reason {code}")
        refs["gatewayRejectionReason", code] = [
            cite(f"https://github.com/{PHP_REPO}/blob/{PHP_REV}/{PHP_PATH}#L{line}", code, ACH_REVIEWED),
            cite(GRAPHQL, member, ACH_REVIEWED), cite(field_url, "gatewayRejectionReason", ACH_REVIEWED)]
    return refs


def ach_returns(cache, fixture, field_url):
    """Inherit Nacha's guidance for every return, citing Braintree's own line where it lists the code.

    Keep the processor reject code separate."""
    page = read("ach.html", cache).decode()
    returns = page.split('id="returns"', 1)[1].split('id="rejects"', 1)[0]
    rejects = page.split('id="rejects"', 1)[1].split('id="blocked-bank-accounts"', 1)[0]
    labels = dict(re.findall(r"<li[^>]*>(?:<[^>/]+>)*\s*(R[0-9]{2}):\s*([^<]+)", returns))
    if tuple(labels) != ACH_RETURNS or not re.search(r"return code\s*(?:<[^>]+>)*RJCT(?:<[^>]+>)*,", rejects):
        raise ValueError("Braintree's documented ACH returns or reject code changed")
    binding = cite(field_url, ACH_FIELD, ACH_REVIEWED)
    standard = {row["code"]: row for row in build_nacha.generate(read("addenda99.go", cache))}
    referral = "for a more comprehensive list"
    if referral not in " ".join(re.sub(r"<[^>]+>", " ", returns).split()):
        raise ValueError("Braintree no longer refers to Nacha for the returns it does not list")
    entries = [{**row, **NS, "field": ACH_FIELD,
                "sources": [cite(ACH + "#returns", f"{code}: {html.unescape(labels[code]).strip()}" if code in labels
                                 else referral, ACH_REVIEWED), binding, *row["sources"]]}
               for code, row in standard.items()]
    assertion = 'assert.equal(transaction.achReturnCode, "RJCT");'
    line = [text.strip() for text in fixture.decode().splitlines()].index(assertion) + 1
    reject = [cite(ACH + "#rejects", "RJCT", ACH_REVIEWED), binding,
              cite(f"https://github.com/{REPO}/blob/{REV}/{FIXTURE}#L{line}", "RJCT", ACH_REVIEWED)]
    return entries, reject


def identity(row):
    return row["field"], row["code"]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Directory with the SDK sources and reference pages listed in docs/coverage.md")
    parser.add_argument("--check", action="store_true", help="Verify these fields in the combined catalog")
    args = parser.parse_args()
    generated = build(args.upstream)
    if not args.check:
        print(json.dumps(generated, ensure_ascii=False, indent=2))
        return
    catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
    profiles = [p for p in catalog["processors"] if all(p[k] == v for k,v in NS.items())]
    scope = generated["processors"][0]
    if len(profiles) != 1 or any(profiles[0].get(k, {}).get(f) != scope[k][f]
                                 for k in ("fields", "codePatterns") for f in PATTERNS):
        raise SystemExit("Braintree field metadata differs from the reviewed build")
    published = [r for r in catalog_entries(catalog) if all(r[k] == v for k,v in NS.items()) and r["field"] in PATTERNS]
    if sorted(published, key=identity) != sorted(generated["entries"], key=identity):
        raise SystemExit("Braintree transaction entries differ from the reviewed build")
    print(f"Verified {sum(scope['fields'].values())} Braintree transaction codes in {len(published)} records.")


if __name__ == "__main__":
    main()
