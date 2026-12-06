"""Verify Dwolla return-code citations at their HTML table and heading."""
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from catalog_fixture import fixture_catalog
from audit_citations import DWOLLA_GUIDE, audit

ADMIN = "administrative-returns"
GENERAL = "general-returns"
UNAUTHORIZED = "unauthorized-returns"
HEAD = "<thead><tr><th>Code</th><th>Reason &amp; Description</th><th>Return Time Frame</th><th>Triggered Action(s)</th></tr></thead>"


def section(anchor, *codes):
    rows = "".join(f"<tr><td>{code}</td><td>See R99</td><td>Varies</td><td>None</td></tr>" for code in codes)
    return f'<h4 id="{anchor}">Returns</h4><div><table>{HEAD}<tbody>{rows}</tbody></table></div>'


def source(anchor, code):
    return {"url": f"{DWOLLA_GUIDE}#{anchor}", "quote": code}


def audit_page(page, *citations):
    fetch = Mock(return_value=page.encode()) if isinstance(page, str) else page
    entries = {}
    for citation in citations:
        code = citation["quote"]
        row = entries.setdefault(code, {"processor": "dwolla", "api": "ach-transfers", "field": "code",
                                        "code": code, "sources": []})
        row["sources"].append(citation)
    rows = list(entries.values())
    rows.append({"processor": "dwolla", "api": "ach-failure-events", "field": "topic", "code": "transfer_failed",
                 "sources": [source("retrieving-the-reason-for-a-failed-bank-transfer", "transfer_failed")]})
    report = audit(fixture_catalog(rows, (), "fixture"), None, None, fetch)
    fetch.assert_called_once_with()
    return report


class DwollaCitations(unittest.TestCase):
    def test_looks_in_the_code_cell_under_the_cited_heading(self):
        page = section(ADMIN, "R01") + section(UNAUTHORIZED, "R05") + section(GENERAL, "R06")
        report = audit_page(page, source(ADMIN, "R01"), source(ADMIN, "R06"), source(ADMIN, "R99"),
                            source(GENERAL, "R06"), source(UNAUTHORIZED, "R05"))
        summary = report["summary"]
        self.assertEqual((summary["dwollaAnchorPairs"], summary["dwollaUnsupportedPairs"], summary["inScopePairs"]), (5, 0, 5))
        self.assertEqual(summary["statuses"]["matched"], 3)
        self.assertEqual(summary["statuses"]["unsupported"], 1)  # Separate webhook citation.
        findings = {f["quote"]: f for f in report["findings"]}
        self.assertEqual((findings["R06"]["status"], findings["R06"]["matchingAnchors"]), ("outside_anchor", [GENERAL]))
        self.assertEqual(findings["R99"]["status"], "missing_quote")

    def test_missing_fragment_and_ambiguous_ids_or_rows(self):
        page = section(ADMIN, "R01", "R05") + section(GENERAL, "R05")
        for changed, citation, expected in [
                (page, source(ADMIN, "R05"), "invalid_anchor"),
                (page, {"url": DWOLLA_GUIDE, "quote": "R01"}, "invalid_anchor"),
                (page, source(UNAUTHORIZED, "R11"), "invalid_anchor"),
                (page + f'<span id="{ADMIN}"></span>', source(ADMIN, "R01"), "invalid_anchor"),
                (page + section(ADMIN, "R01"), source(ADMIN, "R01"), "invalid_anchor")]:
            with self.subTest(citation=citation, changed=changed):
                self.assertEqual(audit_page(changed, citation)["findings"][0]["status"], expected)

    def test_unrelated_table_or_hidden_markup_cannot_supply_evidence(self):
        other = section(GENERAL, "R06")
        for page in [section(ADMIN, "R0<span hidden>1</span>"),
                     section(ADMIN, "R0<br>1"),
                     section(ADMIN, "R01").replace('<div><table>', '<h3>Next section</h3><div><table>'),
                     section(ADMIN, "R01").replace('<div><table>', '</section><div><table>').replace('<h4', '<section><h4')]:
            with self.subTest(page=page):
                report = audit_page(page + other, source(ADMIN, "R01"))
                self.assertEqual(report["summary"]["statuses"]["matched"], 0)
                self.assertIn(report["findings"][0]["status"], {"unsupported", "missing_quote"})

    def test_one_heading_can_change_level_without_losing_its_table(self):
        admin = section(ADMIN, "R01").replace("h4", "h5")
        page = admin + section(UNAUTHORIZED, "R05") + section(GENERAL, "R06")
        citations = (source(ADMIN, "R01"), source(UNAUTHORIZED, "R05"), source(GENERAL, "R06"))
        report = audit_page(page, *citations)
        self.assertEqual(report["summary"]["statuses"]["matched"], 3)
        changed = audit_page(page.replace("h5", "div"), *citations)
        self.assertEqual(changed["summary"]["statuses"]["matched"], 2)
        self.assertEqual(changed["summary"]["dwollaUnsupportedPairs"], 1)

    def test_unavailable_transport_and_unsupported_layouts_are_distinct(self):
        for page, status in [(Mock(side_effect=OSError("HTTP 503")), "unavailable"),
                             (section(ADMIN, "R01").replace("<th>Code</th>", "<th>Example</th>"), "unsupported"),
                             (section(ADMIN, "R01").replace("h4", "p"), "unsupported"),
                             ("<html>R01</html>", "unsupported")]:
            with self.subTest(status=status, page=page):
                report = audit_page(page, source(ADMIN, "R01"))
                self.assertEqual(report["findings"][0]["status"], status)
                self.assertEqual(report["summary"]["dwollaUnsupportedPairs"], int(status == "unsupported"))
