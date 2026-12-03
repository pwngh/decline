"""Reproduce the AffiniPay gateway fields from pinned integration constants and SDK tests."""
import argparse
import csv
import hashlib
import json
from pathlib import Path
import re
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
SCOPE = {"processor": "affinipay", "api": "chargeio-v1"}
SUMMIT = "OpenStackweb/summit-api/blob/b3c455dcd2aa0d3c1657b7e7f36395104be9c56a/app/Services/Apis/PaymentGateways/"
RUBY = "affinipay/chargeio-gem/blob/18d8828db1374d765ac2eb28de88fbfdb1d72ef6/spec/integration/account_spec.rb"
PHP = "affinipay/chargeio-php/blob/082b5f997dcb09dd92ce8b42ef5db7ad12bdde03/lib/ChargeIO/ApiError.php"
NET = "affinipay/chargeio-net/blob/46d1b526b95983426e72ee22ad3db3bebf6948b6/chargeio/models/Transaction.cs"
DOCS = "https://developers.8am.com/reference/api.html#"
MESSAGE = "messages[].code"
FILES = {
    "LawPayGeneralMessages.php": "2998813d40f2fc507789cdbd3a7721a46d5d7757daad38edbb100e36774b87ad",
    "LawPayCardValidationMessages.php": "c4db2a34ec853d124992d4eed7089ca20f56ac0e104e2791d25321af651413ba",
    "LawPayCardProcessingMessages.php": "e5fa6e1769356573c7ea64998e7fe22e7bb4ccd018108a74827b93001e57bc64",
    "ILawPayApiChargeStatus.php": "85da2555503e0c389aa1d51aacde77003359f5e6f26b5e5ca33d6a30eed1e7fc",
}
FORMATS = {MESSAGE: "[a-z]+(?:_[a-z]+)*", "failure_code": "[a-z]+(?:_[a-z]+)*",
           "status": "[A-Z]+(?:_[A-Z]+)*", "avs_result": "[A-Z]+(?:_[A-Z]+)*", "cvv_result": "[A-Z]+(?:_[A-Z]+)*"}


def citation(url, quote):
    return {"url": url, "checkedAt": "2026-12-03", "quote": quote}


def evidence(cache):
    keys = {}
    for filename, digest in FILES.items():
        blob = SUMMIT + filename
        if cache:
            source = (cache / filename).read_bytes()
        else:
            raw = "https://raw.githubusercontent.com/" + blob.replace("/blob/", "/", 1)
            with urlopen(raw, timeout=20) as response:
                source = response.read()
        if hashlib.sha256(source).hexdigest() != digest:
            raise ValueError(f"Source digest changed for {filename}")
        field = "status" if filename == "ILawPayApiChargeStatus.php" else MESSAGE
        for line, text in enumerate(source.decode().splitlines(), 1):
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
        keys[field, code] = [citation(f"https://github.com/{RUBY}#L{line}", code)]
    return keys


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
    return {"processors": [{**SCOPE, "fields": counts, "codePatterns": FORMATS}], "entries": entries}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--upstream", type=Path, help="Directory with the four pinned PHP declarations")
    parser.add_argument("--check", action="store_true", help="Compare with the bundled catalog")
    args = parser.parse_args()
    generated = build(args.upstream)
    if args.check:
        catalog = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
        for key, expected in generated.items():
            actual = [row for row in catalog[key] if all(row[k] == v for k, v in SCOPE.items())]
            if key == "entries":
                actual.sort(key=lambda row: (row["field"], row["code"]))
                expected.sort(key=lambda row: (row["field"], row["code"]))
            if actual != expected:
                raise SystemExit(f"AffiniPay {key} differ from the reviewed build")
        print(f"Verified {len(generated['entries'])} AffiniPay assignments.")
    else:
        print(json.dumps(generated, indent=2, ensure_ascii=False))
