"""Offline fixtures for the weekly pinned-source citation audit."""
from datetime import datetime
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from audit_citations import audit


PIN = "a" * 40
BLOB = f"https://github.com/example/sdk/blob/{PIN}/codes.txt"
RAW = f"/example/sdk/{PIN}/codes.txt"


def entry(code, *sources):
    return {"processor": "example", "api": "v1", "field": "status", "code": code,
            "sources": [{"url": url, "quote": quote} for url, quote in sources]}


def run(fetch, *entries):
    return audit({"dataVersion": "fixture", "entries": list(entries)}, fetch)


class CitationAudit(unittest.TestCase):
    def test_fetch_once_and_locate_exact_quotes(self):
        fetch = Mock(return_value=b"intro\r\nA = approved\r\nH = held\r\n")
        held = (BLOB + "#L2-L3", "H = held")
        moved = (BLOB + "#L2", "H = held")
        changed = (BLOB + "#L2-L3", "h = held")
        report = run(fetch, entry("04", held, moved), entry("4", held, moved, changed),
                     entry("2", (BLOB + "#L2-L3", "approved\nH = held")))
        fetch.assert_called_once_with(RAW)
        self.assertIsNotNone(datetime.fromisoformat(report["observedAt"]).utcoffset())
        self.assertEqual(report["dataVersion"], "fixture")
        self.assertEqual(report["summary"], {
            "occurrences": 6, "pairs": 4, "pinnedDocuments": 1, "pinnedLinePairs": 4,
            "statuses": {"matched": 2, "outside_anchor": 1, "missing_quote": 1, "invalid_anchor": 0,
                         "unavailable": 0, "unsupported": 0},
        })
        outside, missing = report["findings"]
        self.assertEqual((outside["url"], outside["quote"], outside["firstMatchLine"]), (*moved, 3))
        self.assertEqual(outside["entries"], [dict(processor="example", api="v1", field="status", code=code)
                                             for code in ("04", "4")])
        self.assertEqual(missing["status"], "missing_quote")

    def test_case_aliases_share_the_document_and_line_endings_stay_in_range(self):
        alias = BLOB.replace("example/sdk", "Example/SDK").replace(PIN, PIN.upper())
        fetch = Mock(return_value=b"declined\nnext\n")
        report = run(fetch, entry("4", (BLOB + "#L1", "declined\n"), (alias + "#L2", "next")))
        fetch.assert_called_once_with(RAW)
        self.assertEqual(report["summary"]["statuses"]["matched"], 2)

    def test_invalid_line_ranges_are_never_accepted_even_when_quote_exists(self):
        anchors = ("L0", "L2-L1", "L2-L3", "L3")
        report = run(lambda _: b"first\nsecond\n", entry("1", *((BLOB + "#" + a, "second") for a in anchors)))
        self.assertEqual(report["summary"]["statuses"]["invalid_anchor"], 4)
        self.assertTrue(all(r["lineCount"] == 2 for r in report["findings"]))

    def test_unavailable_and_unsupported_are_distinct(self):
        fetch = Mock(side_effect=OSError("HTTP 503"))
        report = run(fetch, entry("1", (BLOB + "#L1", "held"), (BLOB + "#L3", "declined"),
                                  (BLOB.replace(PIN, "main") + "#L1", "held"),
                                  ("https://gateway.example/status#hold", "held")))
        fetch.assert_called_once_with(RAW)
        self.assertEqual(report["summary"]["statuses"]["unavailable"], 2)
        self.assertEqual(report["summary"]["statuses"]["unsupported"], 2)
        self.assertEqual([r["detail"] for r in report["findings"]], ["HTTP 503"] * 2)

    def test_legacy_source_only_confirms_literal_ascii_and_binary_is_skipped(self):
        get = Mock(return_value=b"// fixture \x96\nH = held\n")
        row = entry("4", (BLOB + "#L2", "H = held"), (BLOB + "#L1", "fixture –"))
        report = run(get, row)
        self.assertEqual(report["summary"]["statuses"]["matched"], 1)
        self.assertEqual(report["summary"]["statuses"]["unsupported"], 1)
        report = run(lambda _: b"\x00H = held", row)
        self.assertEqual(report["summary"]["statuses"]["unsupported"], 2)
