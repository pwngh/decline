"""Descriptions are evidence only for the specific table row named by each citation."""

from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from audit_citations import DIRECTORY, DWOLLA_GUIDE, audit
from catalog_fixture import fixture_catalog

STRIPE = """<table>
<thead><tr><th>Error code</th><th>Description</th></tr></thead>
<tbody><tr><td id="first"><code>first</code></td><td>Account <b>was</b> closed.</td></tr>
<tr><td id="second"><code>second</code></td><td>Payment cancelled.</td></tr></tbody></table>"""
DWOLLA = """<h3 id="general-returns">General returns</h3><table>
<thead><tr><th>Code</th><th>Reason &amp; Description</th><th>Return Time Frame</th>
<th>Triggered Action(s)</th></tr></thead>
<tbody><tr><td>R01</td><td>Account closed.</td><td>Two days</td><td>Raise flag</td></tr>
<tr><td>R02</td><td>Account frozen.</td><td>Two days</td><td>Raise flag</td></tr></tbody></table>"""


def stripe(code, quote, anchor="first"):
    return {"processor": "stripe", "api": "v1", "field": "error.code", "code": code,
            "sources": [{"url": f"{DIRECTORY}#{anchor}", "quote": quote}]}


def dwolla(code, quote):
    return {"processor": "dwolla", "api": "ach-transfers", "field": "code", "code": code,
            "sources": [{"url": f"{DWOLLA_GUIDE}#general-returns", "quote": quote}]}


def check(*entries, directory=STRIPE, guide=DWOLLA):
    return audit(fixture_catalog(entries), None, lambda: directory.encode(), lambda: guide.encode())


class CitationDescriptions(unittest.TestCase):
    def test_identifier_and_description_both_match(self):
        entry = stripe("first", "first")
        entry["sources"].extend(stripe("first", "Account   was closed.")["sources"])
        result = check(entry, dwolla("R02", "Account frozen."))
        self.assertEqual(result["summary"]["statuses"]["matched"], 3)

    def test_displaced_excerpt_in_a_different_or_same_section(self):
        result = check(stripe("first", "Payment cancelled."), dwolla("R01", "Account frozen."))
        self.assertEqual(result["summary"]["statuses"]["outside_anchor"], 2)
        self.assertEqual({item["matchingRows"][0]["code"] for item in result["findings"]}, {"second", "R02"})

    def test_shared_excerpt_must_match_each_code(self):
        result = check(dwolla("R01", "Account closed."), dwolla("R02", "Account closed."))
        self.assertEqual(result["summary"]["statuses"]["outside_anchor"], 1)
        self.assertEqual(result["findings"][0]["code"], "R02")

    def test_citing_another_code_or_column_never_proves_the_quote(self):
        result = check(stripe("second", "Account was closed."), dwolla("R01", "Raise flag"))
        self.assertEqual(result["summary"]["statuses"]["outside_anchor"], 1)
        self.assertEqual(result["summary"]["statuses"]["missing_quote"], 1)
        for bad in ["count was closed", "Account was close", "Account WAS closed.", " "]:
            self.assertEqual(check(stripe("first", bad))["findings"][0]["status"], "missing_quote")

    def test_ambiguous_anchors_and_repeated_rows(self):
        result = check(stripe("first", "Account was closed."), dwolla("R01", "Account closed."),
                       directory='<span id="first"></span>' + STRIPE, guide=DWOLLA.replace("R02", "R01"))
        self.assertEqual(result["summary"]["statuses"]["invalid_anchor"], 2)

    def test_hidden_and_nested_content_cannot_be_joined(self):
        for markup in ['<span hidden>not</span>', '<table><tr><td>not</td></tr></table>']:
            result = check(stripe("first", "Account was closed."), directory=STRIPE.replace(" closed", markup + " closed"))
            self.assertEqual(result["summary"]["stripeUnsupportedPairs"], 1)
