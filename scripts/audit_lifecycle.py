"""Report catalog entries and rule references whose last effective day is near or past."""

import argparse
from catalog_format import catalog_entries
from datetime import date, datetime, timezone
import json
from pathlib import Path

CATALOG = Path(__file__).resolve().parents[1] / "data" / "catalog.json"
KEY = ("processor", "api", "field", "code")
WINDOW_DAYS = 30


def calendar_date(value):
    """Only accept canonical YYYY-MM-DD dates, including valid leap days."""
    if isinstance(value, str):
        try:
            parsed = date.fromisoformat(value)
        except ValueError:
            pass
        else:
            if parsed.isoformat() == value:
                return parsed
    raise ValueError(f"expected a valid YYYY-MM-DD date, got {value!r}")


def inspect_dates(item, identity, counts, as_of):
    counts["total"] += 1
    start = end = None
    try:
        if "effectiveFrom" in item:
            start = calendar_date(item["effectiveFrom"])
            counts["withEffectiveFrom"] += 1
        elif identity["scope"] == "rule":
            raise ValueError("rule reference requires effectiveFrom")
        if "effectiveTo" in item:
            end = calendar_date(item["effectiveTo"])
            counts["withEffectiveTo"] += 1
        if start and end and end < start:
            raise ValueError("effectiveTo precedes effectiveFrom")
    except ValueError as exc:
        raise ValueError(f"{identity}: {exc}") from exc

    if end is None:
        return None
    days = (end - as_of).days
    if days > WINDOW_DAYS:
        return None
    finding = dict(identity)
    if start:
        finding["effectiveFrom"] = start.isoformat()
    return {
        **finding, "effectiveTo": end.isoformat(), "daysUntilEnd": days,
        "status": "ended" if days < 0 else "ending_soon",
    }


def audit(catalog, as_of):
    coverage = {
        key: {"total": 0, "withEffectiveFrom": 0, "withEffectiveTo": 0}
        for key in ("entries", "ruleRefs")
    }
    findings = []
    for row in catalog_entries(catalog):
        key = {name: row[name] for name in KEY}
        if "codeRange" in row:
            key["codeRange"] = row["codeRange"]
        entry = inspect_dates(row, {**key, "scope": "entry"}, coverage["entries"], as_of)
        if entry:
            findings.append(entry)
        for rule in row["rules"]:
            identity = {**key, "scope": "rule", "ruleId": rule["id"]}
            result = inspect_dates(rule, identity, coverage["ruleRefs"], as_of)
            if result:
                findings.append(result)

    order = ("effectiveTo", *KEY, "scope", "ruleId", "effectiveFrom")
    findings.sort(key=lambda f: tuple(f.get(name, "") for name in order))
    return {
        "dataVersion": catalog["dataVersion"], "asOf": as_of.isoformat(),
        "windowDays": WINDOW_DAYS, "coverage": coverage, "findings": findings,
    }


def format_report(report):
    yield f"Catalog {report['dataVersion']} as of {report['asOf']} UTC (inclusive {WINDOW_DAYS}-day horizon)"
    for label, counts in report["coverage"].items():
        yield (f"{label}: {counts['total']} total, {counts['withEffectiveFrom']} with effectiveFrom, "
               f"{counts['withEffectiveTo']} with effectiveTo")
    yield f"Findings: {len(report['findings'])}"
    for item in report["findings"]:
        key = " / ".join(item[name] for name in KEY)
        if bounds := item.get("codeRange"):
            key += f"–{bounds['last']}"
        scope = f"rule {item['ruleId']}" if item["scope"] == "rule" else "entry"
        yield f"{item['status']}  {item['effectiveTo']}  {scope}  {key}"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--as-of", metavar="YYYY-MM-DD", default=datetime.now(timezone.utc).date(),
                        type=calendar_date, help="UTC calendar date to audit (default: today)")
    parser.add_argument("--json", action="store_true", help="print the structured audit report")
    args = parser.parse_args()
    try:
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        report = audit(catalog, args.as_of)
    except (ValueError, KeyError, OSError) as exc:
        parser.exit(1, f"Lifecycle audit failed: {exc}\n")
    print(json.dumps(report, indent=2) if args.json else "\n".join(format_report(report)))


if __name__ == "__main__":
    main()
