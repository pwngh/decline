"""Reproduce Clover Ecommerce Create Charge error codes and types."""
import argparse
from catalog_format import catalog_collection
import csv
from hashlib import sha256
from html import unescape
import json
from pathlib import Path
import re
import sys
from urllib.request import Request, urlopen

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {"processor": "clover", "api": "ecommerce-v1"}
CODE = "error.code"
TYPE = "error.type"
PATTERN = "[a-z]+(?:_[a-z]+)*"
DOCS = "https://docs.clover.com/dev/"
ERRORS = DOCS + "docs/ecommerce-error-codes"
CHARGE = DOCS + "reference/createcharge"
RESPONSE = DOCS + "docs/create-a-charge#possible-responses"
PLUGIN = ("https://plugins.svn.wordpress.org/!svn/rvr/3843486/"
          "clover-payments-for-woocommerce/tags/2.3.2/")
MAPPER = "class-woo-clv-errormapper.php"
API = "class-woo-clv-api.php"
BLOCKS = "class-woo-clv-blocks-support.php"
SOURCES = {
    "errors.html": (ERRORS, None),
    "createcharge.html": (CHARGE, None),
    MAPPER: (PLUGIN + "includes/" + MAPPER, "48c1111341f761f3743777ec7a66dfe921f3aa5f1fef65cec0f9db9e930d1843"),
    API: (PLUGIN + "includes/" + API, "dae884e0639cb35527f03faa503f1f895405458087af1298ebc036617ab4b3bc"),
    BLOCKS: (PLUGIN + "includes/" + BLOCKS, "466d453123e99e5fb2b879d8b8f1786a7f9e3ae86f8b4f701e9d77027f627c63"),
}
TABLE_SHA = "923ffa26c2a88a1bbc54c1bf43251630c47e2179bb385a65b057fc1b05ca9ec7"
SCHEMA_SHA = "3c9efb60ea63e4f0a7123659bc82893add9c6c467da8bac7af16edbbff2b0ef3"
REF = "#/components/schemas/"


def read_source(name, directory):
    url, digest = SOURCES[name]
    if directory:
        raw = (directory / name).read_bytes()
    else:
        with urlopen(Request(url, headers={"User-Agent": "Decline catalog source verification"}), timeout=25) as response:
            raw = response.read()
    if digest and sha256(raw).hexdigest() != digest:
        raise ValueError(f"The reviewed source changed: {name}")
    return raw.decode("utf-8")


def canonical_sha(value):
    return sha256(json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode("utf-8")).hexdigest()


def charge_error_schema(directory):
    page = read_source("createcharge.html", directory)
    embedded = re.search(r'<script\b(?=[^>]*\bid="ssr-props")(?=[^>]*\btype="application/x-ssr-props")[^>]*>(.*?)</script>',
                         page, re.S)
    if embedded is None:
        raise ValueError("Missing the embedded Clover Create Charge OpenAPI schema")
    props = json.loads(embedded[1])
    spec = props.get("props", props)["document"]["api"]["schema"]
    post = spec["paths"]["/v1/charges"]["post"]
    response = post["responses"]["400"]["content"]["application/json"]["schema"]
    schemas = spec["components"]["schemas"]
    outer, inner = schemas["error"], schemas["api_errors"]
    evidence = {"openapi": spec["openapi"], "info": spec["info"], "operation_id": post["operationId"],
                "responses": post["responses"], "schemas": {"api_errors": inner, "error": outer}}
    if (canonical_sha(evidence) != SCHEMA_SHA or post["operationId"] != "CreateCharge"
            or response["$ref"] != REF + "error" or outer["required"] != ["error"]
            or outer["properties"]["error"]["$ref"] != REF + "api_errors"
            or inner["properties"]["code"]["type"] != "string"):
        raise ValueError("The reviewed Create Charge error schema changed")
    return inner


def cell_text(markup):
    return " ".join(unescape(re.sub(r"<[^>]+>", " ", markup)).split())


def published_charge_codes(directory):
    page = read_source("errors.html", directory)
    tables = [
        [[cell_text(cell) for cell in re.findall(r"<t[hd]\b[^>]*>(.*?)</t[hd]>", row, re.S)]
         for row in re.findall(r"<tr\b[^>]*>(.*?)</tr>", table, re.S)]
        for table in re.findall(r"<table\b[^>]*>(.*?)</table>", page, re.S)
    ]
    if canonical_sha(tables) != TABLE_SHA:
        raise ValueError("The reviewed Clover Ecommerce error tables changed")
    records = {}
    for table, section in zip(tables, ("api-only-errors", "api-and-iframe-errors")):
        for code, _, scope, _ in table[1:]:
            scope = scope.casefold()
            if scope in {"charge", "any"} or re.search(r"\bcreate charge\b", scope):
                records.setdefault(code, []).append(f"{ERRORS}#{section}:~:text={code}")
    if len(records) != 11 or sum(map(len, records.values())) != 12:
        raise ValueError("Unexpected number of Clover Create Charge error codes")
    return records


def licensed_mapper(directory):
    endpoint = read_source(API, directory)
    parser = read_source(BLOCKS, directory)
    mapper = read_source(MAPPER, directory)
    if ("https://scl.clover.com/" not in endpoint
            or "self::get_ecomm_api_url() . 'v1/charges'" not in endpoint
            or "self::fetch( self::HTTP_METHOD_POST, $endpoint" not in endpoint
            or "WC_Clover_API::create_charge(" not in parser
            or "isset( $data->error->code )" not in parser):
        raise ValueError("Unexpected Clover WooCommerce Create Charge field binding")
    return set(re.findall(r"^\s*'([a-z_]+)'\s*=>", mapper, re.M))


def cite(url, quote):
    return {"url": url, "checkedAt": "2026-12-03", "quote": quote}


def generate(directory):
    schema = charge_error_schema(directory)
    type_field = schema["properties"]["type"]
    types = type_field["enum"]
    if type_field["type"] != "string" or "type" not in schema["required"] or len(set(types)) != 7:
        raise ValueError("Unexpected Clover Create Charge error.type enum")
    codes = published_charge_codes(directory)
    if not codes.keys() <= licensed_mapper(directory):
        raise ValueError("Clover Create Charge code missing from the pinned WooCommerce mapper")
    evidence = {
        (CODE, code): [*(cite(url, code) for url in urls), cite(CHARGE + "#response-schemas", "code"),
                       cite(SOURCES[MAPPER][0], code)]
        for code, urls in codes.items()
    }
    for code in types:
        evidence[TYPE, code] = [cite(f"{RESPONSE}:~:text={code}", code), cite(CHARGE + "#response-schemas", "type")]
    with (ROOT / "scripts/clover.tsv").open(encoding="utf-8", newline="") as stream:
        copy_rows = list(csv.DictReader(stream, delimiter="\t"))
    if sorted((row["field"], row["code"]) for row in copy_rows) != sorted(evidence):
        raise ValueError("The authored Clover rows differ from the reviewed Create Charge assignments")
    entries = [{**SCOPE, **row, "cardStatus": "unknown", "rules": [],
                "sources": evidence[row["field"], row["code"]]} for row in copy_rows]
    profile = {**SCOPE, "fields": {CODE: len(codes), TYPE: len(types)}, "codePatterns": {CODE: PATTERN, TYPE: PATTERN}}
    return {"processors": [profile], "entries": entries}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream-dir", type=Path, help="Read the named source files from this directory")
    parser.add_argument("--check", action="store_true", help="Compare with the bundled profile")
    args = parser.parse_args()
    try:
        result = generate(args.upstream_dir)
        if args.check:
            catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
            actual = {
                key: [row for row in catalog_collection(catalog, key) if all(row[field] == value for field, value in SCOPE.items())]
                for key in result
            }
            if actual != result:
                raise ValueError("The published Clover profile differs from the reviewed build")
            print(f"Verified {len(result['entries'])} Clover Ecommerce Create Charge assignments.")
        else:
            print(json.dumps(result, ensure_ascii=False, indent=2))
    except (KeyError, OSError, ValueError) as error:
        parser.exit(1, f"Cannot rebuild Clover Ecommerce Create Charge: {error}\n")


if __name__ == "__main__":
    main()
