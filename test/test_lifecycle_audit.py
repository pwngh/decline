from datetime import date
import json
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from catalog_fixture import fixture_catalog
from audit_lifecycle import audit, calendar_date, format_report

AS_OF = date(2024, 2, 29)


def entry(code, **fields):
    return {"processor": "fixture", "api": "v1", "field": "status", "code": code,
            "rules": [], **fields}


def report(*entries):
    return audit(fixture_catalog(entries, (), "fixture"), AS_OF)


class LifecycleAuditTest(unittest.TestCase):
    def test_last_effective_day_and_inclusive_horizon(self):
        rows = [
            entry("04", effectiveTo="2024-02-28"),
            entry("4", effectiveFrom="2024-02-29", effectiveTo="2024-02-29"),
            entry("05", effectiveTo="2024-03-30"),
            entry("06", effectiveTo="2024-03-31"),
            entry("07", effectiveFrom="2024-02-01"),
            entry("08"),
        ]
        result = report(*rows)
        self.assertEqual(result, report(*reversed(rows)))
        self.assertEqual(result["asOf"], "2024-02-29")
        self.assertEqual(result["windowDays"], 30)
        self.assertEqual(result["coverage"]["entries"],
                         {"total": 6, "withEffectiveFrom": 2, "withEffectiveTo": 4})
        self.assertEqual([(r["code"], r["scope"], r["status"], r["daysUntilEnd"])
                          for r in result["findings"]], [
                              ("04", "entry", "ended", -1),
                              ("4", "entry", "ending_soon", 0),
                              ("05", "entry", "ending_soon", 30),
                          ])

    def test_rules_are_scoped_to_the_entry(self):
        rule = {"id": "network-advice", "effectiveFrom": "2024-01-01",
                "effectiveTo": "2024-02-28"}
        open_rule = {"id": "open-rule", "effectiveFrom": "2024-01-01"}
        first = entry("01", rules=[rule, open_rule])
        second = entry("02", effectiveTo="2024-03-02", rules=[rule],
                       codeRange={"first": "02", "last": "03"})
        result = report(first, second)
        self.assertEqual(result["coverage"], {
            "entries": {"total": 2, "withEffectiveFrom": 0, "withEffectiveTo": 1},
            "ruleRefs": {"total": 3, "withEffectiveFrom": 3, "withEffectiveTo": 2},
        })
        self.assertEqual([(r["scope"], r.get("ruleId"), r["code"])
                          for r in result["findings"]], [
                              ("rule", "network-advice", "01"), ("rule", "network-advice", "02"),
                              ("entry", None, "02"),
                          ])
        self.assertEqual(result["findings"][1]["codeRange"], second["codeRange"])
        self.assertIn("ended  2024-02-28  rule network-advice  fixture / v1 / status / 02–03",
                      list(format_report(result)))

    def test_empty_coverage_is_visible(self):
        result = report(entry("00"))
        self.assertEqual(result["findings"], [])
        self.assertEqual(list(format_report(result))[1:], [
            "entries: 1 total, 0 with effectiveFrom, 0 with effectiveTo",
            "ruleRefs: 0 total, 0 with effectiveFrom, 0 with effectiveTo",
            "Findings: 0",
        ])

    def test_dates_must_be_valid_and_in_contract_format(self):
        for value in (None, 20240229, "", "2023-02-29", "20240229", "2024-W09-4",
                      "2024-02-29T00:00:00Z", " 2024-02-29"):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, "YYYY-MM-DD"):
                calendar_date(value)
        for fields in ({"effectiveFrom": None}, {"effectiveTo": ""},
                       {"effectiveFrom": "2024-03-01", "effectiveTo": "2024-02-29"},
                       {"rules": [{"id": "missing-start", "effectiveTo": "2024-02-29"}]}):
            with self.subTest(fields=fields), self.assertRaisesRegex(ValueError, "fixture"):
                report(entry("01", **fields))

    def test_cli_reads_the_catalog_at_an_explicit_date(self):
        command = [sys.executable, "-B", str(ROOT / "scripts/audit_lifecycle.py"), "--json", "--as-of"]
        raw = subprocess.check_output([*command, "2024-02-29"])
        self.assertEqual(json.loads(raw)["asOf"], "2024-02-29")
        self.assertEqual(raw, subprocess.check_output([*command, "2024-02-29"]))
        invalid = subprocess.run([*command, "2024-02-30"], capture_output=True)
        self.assertNotEqual(invalid.returncode, 0)
        self.assertEqual(invalid.stdout, b"")
        self.assertIn(b"--as-of", invalid.stderr)


if __name__ == "__main__":
    unittest.main()
