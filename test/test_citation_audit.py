"""Offline fixtures for the weekly catalog citation audit."""
from datetime import datetime
from pathlib import Path
import sys
import unittest
from unittest.mock import MagicMock, Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from catalog_fixture import fixture_catalog
from audit_citations import DIRECTORY, DWOLLA_GUIDE, MAX_BYTES, audit, audit_status, fetch_stripe_directory


PIN = "a" * 40
BLOB = f"https://github.com/example/sdk/blob/{PIN}/codes.txt"
RAW = f"/example/sdk/{PIN}/codes.txt"
STRIPE_ROWS = b"""<table><thead><tr><th>Error code</th><th>Description</th></tr></thead>
<tbody><tr><td id="expired-card"><code>expired<!-- -->&#95;<wbr/>card</code> </td>
<td>See <code>missing_code</code></td></tr>
<tr><td id="new-name"><code>another_code</code></td><td>Example</td></tr></tbody></table>"""


def entry(code, *sources):
    return {"processor": "example", "api": "v1", "field": "status", "code": code,
            "sources": [{"url": url, "quote": quote} for url, quote in sources]}


def run(fetch, *entries):
    return audit(fixture_catalog(list(entries), (), "fixture"), fetch)


class CitationWorkflow(unittest.TestCase):
    def report(self, anchor="L1", quote="held"):
        rows = [
            entry("4", (BLOB + "#" + anchor, quote), ("https://gateway.example/guide.pdf", "held")),
            entry("expired_card", (DIRECTORY + "#expired-card", "expired_card")),
            {"processor": "dwolla", "api": "ach-transfers", "field": "code", "code": "R01",
             "sources": [{"url": DWOLLA_GUIDE + "#administrative-returns", "quote": "R01"}]},
        ]
        dwolla = b"""<h4 id="administrative-returns">Returns</h4><table>
        <thead><tr><th>Code</th><th>Reason &amp; Description</th><th>Return Time Frame</th><th>Triggered Action(s)</th></tr></thead>
        <tbody><tr><td>R01</td><td>Low funds</td><td>2 days</td><td>Review</td></tr></tbody></table>"""
        return audit(fixture_catalog(rows), lambda _: b"held\napproved\n", lambda: STRIPE_ROWS, lambda: dwolla)

    def test_each_contradiction_blocks_an_otherwise_complete_report(self):
        clean = self.report()
        self.assertEqual(clean["summary"]["statuses"]["unsupported"], 1)  # Out-of-scope PDF.
        self.assertEqual(clean["status"], "passed")
        for anchor, quote, issue in [("L1", "missing", "missing_quote"), ("L3", "held", "invalid_anchor"),
                                     ("L2", "held", "outside_anchor")]:
            with self.subTest(issue=issue):
                report = self.report(anchor, quote)
                self.assertEqual(report["status"], "contradicted")
                self.assertEqual([finding["status"] for finding in report["findings"]], [issue])

    def test_failed_checks_keep_distinct_results(self):
        summary = self.report()["summary"]
        for field in ("pinnedLinePairs", "stripeAnchorPairs", "dwollaAnchorPairs"):
            self.assertEqual(audit_status({**summary, field: 0}), "incomplete")
        for field in ("stripeUnsupportedPairs", "dwollaUnsupportedPairs"):
            self.assertEqual(audit_status({**summary, field: 1}), "unsupported")
        summary["statuses"]["unavailable"] = 1
        self.assertEqual(audit_status(summary), "unavailable")
        summary["statuses"]["missing_quote"] = 1
        self.assertEqual(audit_status(summary), "contradicted")

    def test_weekly_workflow_checks_the_verdict_after_saving_the_report(self):
        workflow = Path(__file__).resolve().parents[1] / ".github/workflows/citation-audit.yml"
        after_upload = workflow.read_text(encoding="utf-8").split("uses: actions/upload-artifact@", 1)[1]
        self.assertEqual(after_upload.rsplit("run:", 1)[-1].strip(),
                         """jq -e '.status == "passed"' citation-report.json > /dev/null""")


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
            "inScopePairs": 4, "stripeAnchorPairs": 0, "stripeUnsupportedPairs": 0,
            "dwollaAnchorPairs": 0, "dwollaUnsupportedPairs": 0,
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
        self.assertEqual(report["summary"]["stripeUnsupportedPairs"], 0)

    def test_stripe_identifiers_at_unique_anchors_and_grouped_findings(self):
        old = (DIRECTORY + "#old-name", "another_code")
        expired = DIRECTORY + "#expired-card"
        decoys = (b'<nav><code>missing_code</code></nav><script>missing_code</script>'
                  b'<table><tr><td id="not-directory"><code>missing_code</code></td></tr></table>')
        wrong_column = b'<tr><th>Note</th><td id="note"><code>missing_code</code></td><td>Other</td></tr>'
        get = Mock(return_value=decoys + STRIPE_ROWS.replace(b"</tbody>", wrong_column + b"</tbody>"))
        rows = [entry("a", (expired, "expired_card"), (expired, "expired"), (expired, "missing_code"),
                      old, (expired, "another_code"), (DIRECTORY + "#not-directory", "missing_code"),
                      (BLOB + "#L1", "pinned")), entry("b", old)]
        report = audit(fixture_catalog(rows, (), "test"), lambda _: b"pinned", get)
        get.assert_called_once_with()
        summary = report["summary"]
        self.assertEqual((summary["occurrences"], summary["pairs"], summary["inScopePairs"],
                          summary["pinnedLinePairs"], summary["stripeAnchorPairs"]), (8, 7, 7, 1, 6))
        self.assertEqual(summary["statuses"], {"matched": 2, "missing_quote": 2, "outside_anchor": 2,
                                               "invalid_anchor": 1, "unavailable": 0, "unsupported": 0})
        findings = {(r["url"], r["quote"]): r for r in report["findings"]}
        self.assertEqual(findings[old]["matchingAnchors"], ["new-name"])
        self.assertEqual([r["code"] for r in findings[old]["entries"]], ["a", "b"])
        self.assertEqual(findings[expired, "another_code"]["matchingAnchors"], ["new-name"])

    def test_stripe_missing_duplicate_and_changed_anchors(self):
        page = b'<nav id="expired-card"></nav>' + STRIPE_ROWS
        row = entry("a", (DIRECTORY + "#expired-card", "expired_card"), (DIRECTORY + "#lost", "lost"),
                    (DIRECTORY + "#new-name", "another_code"), (DIRECTORY + "#new-name", "expired_card"))
        report = audit(fixture_catalog([row], (), "test"), None, lambda: page)
        self.assertEqual(report["summary"]["statuses"], {"matched": 1, "missing_quote": 1, "outside_anchor": 0,
                                                         "invalid_anchor": 2, "unavailable": 0, "unsupported": 0})
        self.assertEqual(report["findings"][0]["detail"], "duplicate HTML id")

    def test_hidden_text_and_forced_breaks_cannot_confirm_or_relocate_an_identifier(self):
        code_cell = b'<td id="candidate"><code>hidden_code</code></td><td>Example</td>'
        quote = "hidden_code"
        row = entry("1", (DIRECTORY + "#candidate", quote), (DIRECTORY + "#old", quote),
                    (DIRECTORY + "#expired-card", "expired_card"))
        for candidate in [
                b'<tr hidden>' + code_cell + b'</tr>',
                b'<tr>' + code_cell.replace(b'<code>', b'<div hidden><em><code>').replace(
                    b'</code>', b'</code></em></div>') + b'</tr>',
                b'<tr>' + code_cell.replace(b'<code>', b'<code style="display: none !important">') + b'</tr>',
                b'<tr style="color: red; VISIBILITY : HIDDEN !important">' + code_cell + b'</tr>',
                b'<tr>' + code_cell.replace(b'_code', b'<span hidden>_code</span>') + b'</tr>',
                b'<tr>' + code_cell.replace(b'_code', b'<br/>_code') + b'</tr>']:
            with self.subTest(candidate=candidate):
                page = STRIPE_ROWS.replace(b'<tbody>', b'<tbody>' + candidate)
                report = audit(fixture_catalog([row], (), "test"), None, lambda: page)
                findings = {f["url"]: f["status"] for f in report["findings"]}
                self.assertEqual(set(findings), {DIRECTORY + "#candidate", DIRECTORY + "#old"})
                self.assertNotIn("outside_anchor", findings.values())
                self.assertEqual(report["summary"]["statuses"]["matched"], 1)

    def test_skipping_visually_present_text_cannot_manufacture_a_code(self):
        target = DIRECTORY + "#expired-card"
        for extra in (b'<span aria-hidden="true">extra</span>',
                      b'<span style="display:none; display:inline">extra</span>',
                      b'<span style="visibility:hidden"><i style="visibility:visible">extra</i></span>'):
            with self.subTest(extra=extra):
                page = STRIPE_ROWS.replace(b'expired<!-- -->', b'expired' + extra)
                row = entry("1", (target, "expired_card"), (DIRECTORY + "#old", "expired_card"),
                            (target, "expiredextra_card"))
                report = audit(fixture_catalog([row], (), "test"), None, lambda: page)
                findings = {(f["url"], f["quote"]): f["status"] for f in report["findings"]}
                self.assertIn((target, "expired_card"), findings)
                self.assertNotEqual(findings[DIRECTORY + "#old", "expired_card"], "outside_anchor")
                if b"aria-hidden" in extra:
                    self.assertNotIn((target, "expiredextra_card"), findings)

    def test_template_contents_do_not_duplicate_live_ids_or_supply_table_evidence(self):
        page = b'<template>' + STRIPE_ROWS.replace(b'another_code', b'template_only') + b'</template>' + STRIPE_ROWS
        row = entry("1", (DIRECTORY + "#expired-card", "expired_card"), (DIRECTORY + "#old", "template_only"))
        report = audit(fixture_catalog([row], (), "test"), None, lambda: page)
        self.assertEqual(report["summary"]["statuses"]["matched"], 1)
        finding, = report["findings"]
        self.assertEqual((finding["url"], finding["status"]), (DIRECTORY + "#old", "invalid_anchor"))

    def test_directory_requires_two_unspanned_header_cells(self):
        row = entry("1", (DIRECTORY + "#expired-card", "expired_card"))
        for header in [b'<th>Error code</th><td>Example</td><th>Description</th>',
                       b'<th colspan="2">Error code</th><th>Description</th>',
                       b'<th>Error code</th><th rowspan="2">Description</th>']:
            with self.subTest(header=header):
                page = STRIPE_ROWS.replace(b'<th>Error code</th><th>Description</th>', header)
                report = audit(fixture_catalog([row], (), "test"), None, lambda: page)
                self.assertEqual(report["summary"]["statuses"]["unsupported"], 1)

    def test_spans_cannot_shift_an_identifier_into_the_expected_column(self):
        candidate = b'<tr><td id="candidate"><code>span_code</code></td><td>Example</td></tr>'
        row = entry("1", (DIRECTORY + "#candidate", "span_code"), (DIRECTORY + "#old", "span_code"))
        for rows in [candidate.replace(b'id="candidate"', b'id="candidate" colspan="2"'),
                     candidate.replace(b'<td>Example', b'<td colspan="2">Example'),
                     candidate.replace(b'id="candidate"', b'id="candidate" rowspan="2"'),
                     b'<tr><td rowspan="2">Note</td><td>Example</td></tr>' + candidate]:
            with self.subTest(rows=rows):
                page = STRIPE_ROWS.replace(b'</tbody>', rows + b'</tbody>')
                report = audit(fixture_catalog([row], (), "test"), None, lambda: page)
                self.assertEqual(report["summary"]["statuses"]["matched"], 0)
                self.assertEqual(report["summary"]["statuses"]["outside_anchor"], 0)

    def test_unavailable_stripe_page_and_changed_directory_format(self):
        catalog = fixture_catalog([entry("1", (DIRECTORY + "#expired-card", "expired_card"))], (), "test")
        for fetch, status in [(Mock(side_effect=OSError("HTTP 503")), "unavailable"),
                              (Mock(side_effect=ValueError("expected text/html")), "unsupported"),
                              (lambda: b"\xff", "unsupported"),
                              (lambda: b"<html><p>expired_card</p></html>", "unsupported"),
                              (lambda: STRIPE_ROWS.replace(b"<code>", b"<i>").replace(b"</code>", b"</i>"), "unsupported"),
                              (lambda: STRIPE_ROWS + STRIPE_ROWS, "unsupported")]:
            with self.subTest(status=status, fetch=fetch):
                report = audit(catalog, None, fetch)
                self.assertEqual(report["summary"]["inScopePairs"], 1)
                self.assertEqual(report["summary"]["stripeUnsupportedPairs"], int(status == "unsupported"))
                finding, = report["findings"]
                self.assertEqual(finding["status"], status)
                self.assertTrue(finding["detail"])

    def test_only_canonical_stripe_directory_anchors_are_fetched(self):
        urls = [DIRECTORY, DIRECTORY + ".md#foo", DIRECTORY + "?page=2#foo", DIRECTORY + "/#foo",
                DIRECTORY.replace("docs.stripe.com", "docs.stripe.com.example") + "#foo",
                DIRECTORY.replace("https:", "http:") + "#foo"]
        get = Mock()
        report = audit(fixture_catalog([entry("1", *((u, "foo") for u in urls))], (), "test"), None, get)
        get.assert_not_called()
        self.assertEqual(report["summary"]["inScopePairs"], 0)
        self.assertEqual(report["summary"]["statuses"]["unsupported"], len(urls))

    @patch("audit_citations.HTTPSConnection")
    def test_stripe_transport_rejects_redirects_wrong_types_and_oversize(self, connect):
        response = MagicMock()
        connect.return_value.getresponse.return_value.__enter__.return_value = response
        for status, media, length, error in [(302, "text/html", 0, OSError), (200, "text/plain", 100, ValueError),
                                             (200, "text/html", MAX_BYTES + 1, OSError)]:
            with self.subTest(status=status, media=media, length=length):
                response.status = status
                response.length = length
                response.headers.get_content_type.return_value = media
                with self.assertRaises(error):
                    fetch_stripe_directory()
                connect.assert_called_with("docs.stripe.com", timeout=15)
                connect.return_value.request.assert_called_with("GET", "/error-codes", headers={
                    "User-Agent": "decline-citation-audit", "Accept": "text/html"})
        self.assertEqual(connect.call_count, 3)
        response.read.assert_not_called()
