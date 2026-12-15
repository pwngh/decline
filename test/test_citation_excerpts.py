"""Check the reviewed publisher excerpts and their independent catalog bindings."""

from pathlib import Path
import json
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from catalog_format import catalog_entries
from check_citation_floor import has_description
from citation_excerpts import KEY, reviewed_excerpts, with_excerpts


class CitationExcerpts(unittest.TestCase):
    def test_reviewed_excerpts_are_scoped_and_present(self):
        catalog = json.loads((ROOT / "data/catalog.json").read_bytes())
        exact = {tuple(row[name] for name in KEY): row for row in catalog_entries(catalog) if "codeRange" not in row}
        for key, excerpts in reviewed_excerpts().items():
            with self.subTest(key=key):
                entry = exact[key]
                self.assertTrue(any(source not in excerpts for source in entry["sources"]))
                for source in excerpts:
                    self.assertEqual(entry["sources"].count(source), 1)
                    self.assertTrue(has_description(entry, source["quote"]))

    def test_supplement_keeps_the_provider_binding_and_never_crosses_scopes(self):
        binding = {"quote": "21", "url": "https://example.com", "checkedAt": "2026-12-03"}
        row = {"processor": "braintree", "api": "node", "field": "merchantAdviceCode", "code": "21",
               "sources": [binding]}
        others = [dict(row, api="v2"), dict(row, field="other"), dict(row, processor="paypal"),
                  dict(row, codeRange={"first": "21", "last": "29"})]
        updated, *unchanged = with_excerpts([row, *others])
        self.assertEqual(row["sources"], [binding])
        self.assertEqual(unchanged, others)
        self.assertEqual(updated["sources"][0], binding)
        self.assertEqual(updated["sources"][1]["quote"], "Stop recurring payment")
