"""Verify the Fiserv EMEA IPG REST v2 primary payment and inquiry response fields."""
import argparse
from catalog_format import catalog_collection
from citation_excerpts import with_excerpts
import csv
import hashlib
import json
from pathlib import Path
import re
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {"processor": "fiserv", "api": "ipg-rest-v2"}
PORTAL = "https://docs.fiserv.dev/public/"
RESULT = "transactionResult"
STATE = "transactionState"
DATE = "2026-12-03"
PATTERN = "[A-Z]+(?:_[A-Z]+)*"
OPERATIONS = (
    ("primary", "submitprimarytransaction", "post", "/payments", "submitPrimaryTransaction",
     "a654276cff6ecab52e79759576fb5a4eee0b964ab3c3ea5b8f4fcc4e41f5604d"),
    ("inquiry", "transactioninquiry", "get", "/payments/{transaction-id}", "transactionInquiry",
     "36ed5bdd88c845f3b6c708573065fd9486db8d630c36f39648d5e98d52a50326"),
)
# Document, section, field, table locator, and SHA-256 of the original Markdown table.
TABLES = (
    ("moto-restapi", "transaction-result-values", RESULT, "### Transaction result values",
     "ed2b39cf65f7294c93f81d7484c668558f5205dc5e1fe8590617621fdd692217"),
    ("response-handling-restapi", "overall-result", RESULT, "`transactionResult`indicates",
     "54928317b5b29ae025897180014e62e188bb67d60b06f6b41c88582b76b3742f"),
    ("response-handling-restapi", "overall-result", STATE, "`transactionState` can",
     "f0637b55b2e39ed4b6ff71a620649a65402110be68e547bc1e7c03ffe6bbcc04"),
)


def read_source(cache, filename, url):
    if cache:
        return (cache / filename).read_bytes()
    request = Request(url, headers={"User-Agent": "Decline catalog source verification", "Accept": "text/markdown"})
    with urlopen(request, timeout=30) as response:
        return response.read()


def get_schema(cache, name, slug, method, path, operation_id, digest):
    document = read_source(cache, name + ".md", PORTAL + "reference/" + slug + ".md")
    blocks = re.findall(rb"^`{3}json\r?\n(.*?)^`{3}\s*$", document, re.M | re.S)
    if len(blocks) != 1:
        raise ValueError(f"Expected one OpenAPI JSON block at {slug}")
    raw = blocks[0]
    if hashlib.sha256(raw).hexdigest() != digest:
        raise ValueError(f"Reviewed Fiserv OpenAPI bytes changed for {slug}")
    spec = json.loads(raw)
    info = spec["info"]
    op = spec["paths"][path][method]
    response = op["responses"]["200"]["content"]["application/json"]["schema"]
    if (spec["openapi"] != "3.0.2" or info["version"] != "23.2.0"
            or info["license"]["name"] != "License under Apache 2.0"
            or op["operationId"] != operation_id or response != {"$ref": "#/components/schemas/TransactionResponse"}):
        raise ValueError(f"Unexpected Fiserv 23.2.0 operation or response binding at {slug}")
    components = spec["components"]
    error_schema = {"$ref": "#/components/schemas/TransactionErrorResponse"}
    for status, name in (("409", "TransactionGatewayDeclined"), ("422", "TransactionEndpointDeclined")):
        if (op["responses"][status] != {"$ref": f"#/components/responses/{name}"}
                or components["responses"][name]["content"]["application/json"]["schema"] != error_schema):
            raise ValueError(f"Unexpected Fiserv {status} response binding at {slug}")
    if response not in components["schemas"]["TransactionErrorResponse"]["allOf"]:
        raise ValueError(f"Fiserv error response no longer includes transaction fields at {slug}")
    schema = components["schemas"]["TransactionResponse"]
    properties, = [part["properties"] for part in schema["allOf"] if "properties" in part]
    if (any(properties[key]["type"] != "string" for key in (RESULT, STATE))
            or "Deprecated" not in properties["transactionStatus"]["description"]
            or properties["approvedAmount"]["$ref"] != "#/components/schemas/TransactionAmount"):
        raise ValueError(f"Unexpected Fiserv response fields at {slug}")
    return {key: properties[key]["enum"] for key in (RESULT, STATE)}


def cite(url, quote):
    return {"url": url, "checkedAt": DATE, "quote": quote}


def build(cache):
    primary, inquiry = [get_schema(cache, *operation) for operation in OPERATIONS]
    if primary != inquiry or any(len(set(primary[key])) != size or len(primary[key]) != size
                                 for key, size in ((RESULT, 7), (STATE, 12))):
        raise ValueError("Unexpected Fiserv primary or inquiry enum")
    evidence = {(field, code): [] for field, codes in primary.items() for code in codes}
    guides = {
        slug: read_source(cache, name, PORTAL + "docs/" + slug + ".md").decode("utf-8")
        for slug, name in (("moto-restapi", "moto.md"), ("response-handling-restapi", "response-handling.md"))
    }
    for slug, anchor, field, locator, digest in TABLES:
        url = PORTAL + f"docs/{slug}#{anchor}"
        document = guides[slug]
        if document.count(locator) != 1:
            raise ValueError(f"Cannot identify the reviewed {field} section at {url}")
        section = document.split(locator)[1]
        match = re.search(r"^\|[^\n]*(?:\n\|[^\n]*)+", section, re.M)
        if not match or hashlib.sha256(match[0].encode()).hexdigest() != digest:
            raise ValueError(f"Reviewed Fiserv {field} table changed at {url}")
        codes = [line.split("|")[1].strip().strip("`").replace("\\_", "_") for line in match[0].splitlines()[2:]]
        expected = set(primary[field])
        if slug == "response-handling-restapi" and field == RESULT:
            expected.remove("CREATED")  # The MOTO guide supplies this result.
        if len(codes) != len(expected) or set(codes) != expected:
            raise ValueError(f"Guide and OpenAPI assignments differ for {field} at {url}")
        for code in codes:
            evidence[field, code].append(cite(url, code))

    entries = []
    with (ROOT / "scripts/fiserv.tsv").open(encoding="utf-8", newline="") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            field, code = row["field"], row["code"]
            sources = evidence.pop((field, code))
            reference = OPERATIONS[0 if field == RESULT else 1][1]
            sources.append(cite(PORTAL + f"reference/{reference}.md", field))
            entries.append({**SCOPE, **row, "audience": "merchant", "cardStatus": "unknown", "rules": [], "sources": sources})
    if evidence:
        raise ValueError(f"Missing Fiserv explanations for {list(evidence)}")
    return {"processors": [{**SCOPE, "fields": {key: len(codes) for key, codes in primary.items()},
                            "codePatterns": {key: PATTERN for key in primary}}], "entries": with_excerpts(entries)}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Read primary.md, inquiry.md, moto.md, and response-handling.md from this directory")
    parser.add_argument("--check", action="store_true", help="Compare the generated profile with the catalog")
    args = parser.parse_args()
    try:
        group = build(args.upstream)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
            for key, rows in group.items():
                actual = [r for r in catalog_collection(catalog, key) if all(r[k] == v for k, v in SCOPE.items())]
                if actual != rows:
                    raise ValueError(f"Published Fiserv {key} differ from the reviewed build")
            print(f"Verified {len(group['entries'])} Fiserv IPG REST v2 assignments.")
        else:
            print(json.dumps(group, ensure_ascii=False, indent=2))
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"Cannot rebuild Fiserv IPG REST v2: {error}\n")


if __name__ == "__main__":
    main()
