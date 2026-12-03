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
FILES = {
    "simple-geo-responses.py": (*SIMPLEGEO, "authorize/responses.py", "d98cf26c42c64b8cd7119e0d88341ab249a7226f48a7d79703f5e455f84edc42"),
    "simple-geo-arb.py": (*SIMPLEGEO, "authorize/arb.py", "ac37dfec30a98d288498710494b8378e1d4dc7ec3c542058359465d99c331b0a"),
}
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
    return index


def generate(directory):
    sources = {name: read_source(name, directory) for name in FILES}
    fields = {"arb": ENVELOPE}
    evidence = {"arb": arb_index(sources)}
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
                      and (row["field"], row["code"]) in entries}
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
