"""Observe the mutable Authorize.net response-code directory without retaining its prose."""
import argparse
from catalog_format import catalog_entries
from datetime import datetime, timezone
from hashlib import sha256
from http.client import HTTPException
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from audit_authorizenet import DETAIL_FIELDS, IDENTIFIER, PROFILE_FIELDS, ROOT, audit, audit_profiles
from audit_citations import MAX_BYTES, fetch_bytes

HOST = "developer.authorize.net"
FEED_PATH = "/api/reference/dist/json/responseCodes.json"
SOURCE = f"https://{HOST}{FEED_PATH}"
PROPERTIES = ("text", "description", "integration_suggestions", "other_suggestions")
DIGEST = re.compile(r"[0-9a-f]{64}")
JSON_FIELDS = DETAIL_FIELDS | {"transaction.responseReasonCode"}


def unique_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("duplicate property in JSON document")
        result[key] = value
    return result


def digest(codes):
    wire = json.dumps(codes, sort_keys=True, separators=(",", ":")).encode()
    return sha256(wire).hexdigest()


def code_hashes(feed):
    codes = {}
    for row in feed:
        hashes = {}
        for name in PROPERTIES:
            if name == "description" and name not in row:
                continue
            value = row.get(name)
            if not isinstance(value, str) or (name == "text" and not value.strip()):
                raise ValueError(f"invalid {name} for code {row['code']}")
            hashes[name] = sha256(value.encode()).hexdigest()
        codes[row["code"]] = hashes
    return codes


def read_bytes(path):
    with path.open("rb") as data:
        raw = data.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError(f"{path.name} exceeds the audit size limit")
    return raw


def read_observation(path):
    previous = json.loads(read_bytes(path), object_pairs_hook=unique_keys)
    if (not isinstance(previous, dict) or set(previous) != {"format", "source", "observedAt", "codes", "digest"}
            or type(previous["format"]) is not int or previous["format"] != 1 or previous["source"] != SOURCE
            or not isinstance(previous["codes"], dict) or not previous["codes"]):
        raise ValueError("unsupported previous observation format or source")
    if not isinstance(previous["observedAt"], str) or datetime.fromisoformat(previous["observedAt"]).tzinfo is None:
        raise ValueError("previous observation requires a date, time and timezone")
    codes = previous["codes"]
    for code, hashes in codes.items():
        if (not IDENTIFIER.fullmatch(code) or not isinstance(hashes, dict)
                or set(hashes) not in (set(PROPERTIES), set(PROPERTIES) - {"description"})
                or not all(isinstance(h, str) and DIGEST.fullmatch(h) for h in hashes.values())):
            raise ValueError("invalid identifier or field fingerprints in previous observation")
    if previous.get("digest") != digest(codes):
        raise ValueError("previous observation digest does not match its field fingerprints")
    return previous


def compare(before, after, catalog):
    fields = {}
    for row in catalog_entries(catalog):
        if row["processor"] != "authorize.net":
            continue
        api, field = row["api"], row["field"]
        if ((api == "json" and field in JSON_FIELDS) or PROFILE_FIELDS.get(api) == field):
            fields.setdefault(row["code"], set()).add((api, field))

    def item(code):
        return {"code": code, "catalogFields": [
            {"api": api, "field": field} for api, field in sorted(fields.get(code, ()))
        ]}

    changed = []
    for code in sorted(before.keys() & after.keys()):
        changes = [name for name in PROPERTIES if before[code].get(name) != after[code].get(name)]
        if changes:
            changed.append({**item(code), "properties": changes})
    return {"added": [item(code) for code in sorted(after.keys() - before.keys())],
            "removed": [item(code) for code in sorted(before.keys() - after.keys())],
            "changed": changed}


def observe(raw, catalog, previous, reset, observed_at):
    feed = json.loads(raw.decode("utf-8-sig"), object_pairs_hook=unique_keys)
    _, json_gaps = audit(feed, catalog)
    profiles, covered, missing = audit_profiles(feed, catalog, json_gaps)
    codes = code_hashes(feed)
    snapshot = {"format": 1, "source": SOURCE, "observedAt": observed_at, "codes": codes, "digest": digest(codes)}
    report = {
        "processor": "authorize.net", "source": SOURCE, "observedAt": observed_at,
        "dataVersion": catalog["dataVersion"], "status": "reset" if reset else "initial",
        "currentDigest": snapshot["digest"], "previousDigest": None,
        "coverage": {"feed": len(feed), "production": len(codes.keys() - {"I99999"}),
                     "json": len(profiles["json"]), "allProfiles": len(covered), "unmapped": len(missing)},
    }
    if previous is not None:
        report["previousDigest"] = previous["digest"]
        report["previousObservedAt"] = previous["observedAt"]
        report["changes"] = compare(previous["codes"], codes, catalog)
        report["status"] = "changed" if any(report["changes"].values()) else "unchanged"
    return report, snapshot


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--observation", required=True, type=Path, help="Write the next hash-only observation")
    parser.add_argument("--feed", type=Path, help="Read a local copy of responseCodes.json instead of fetching it")
    baseline = parser.add_mutually_exclusive_group()
    baseline.add_argument("--previous", type=Path, help="Compare with a successful observation of this feed")
    baseline.add_argument("--reset", action="store_true", help="Explicitly start a new baseline")
    args = parser.parse_args()
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    try:
        previous = read_observation(args.previous) if args.previous is not None else None
        raw = read_bytes(args.feed) if args.feed else fetch_bytes(HOST, FEED_PATH, "application/json")
        catalog = json.loads((ROOT / "data/catalog.json").read_bytes())
        report, snapshot = observe(raw, catalog, previous, args.reset, now)
        with TemporaryDirectory(dir=args.observation.parent) as directory:
            next_file = Path(directory, "observation.json")
            next_file.write_text(json.dumps(snapshot, sort_keys=True, separators=(",", ":")) + "\n", encoding="utf-8")
            next_file.replace(args.observation)
    except (ValueError, TypeError, OSError, HTTPException, RecursionError) as error:
        report = {"source": SOURCE, "observedAt": now, "status": "incomplete", "error": str(error)}
    print(json.dumps(report, indent=2))
    return int(report["status"] == "incomplete")


if __name__ == "__main__":
    raise SystemExit(main())
