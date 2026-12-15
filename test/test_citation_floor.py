"""The PR evidence check grandfathers only unchanged hydrated entries."""

from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from catalog_format import build_catalog
from check_citation_floor import has_description, violations
from diff_catalog import parse_snapshot


def row(quote="21", **edits):
    return {"processor": "braintree", "api": "node", "field": "merchantAdviceCode", "code": "21",
            "sources": [{"quote": quote, "url": "https://example.com", "checkedAt": "2026-12-15"}],
            "baseAction": "stop_recurring", **edits}


def index(catalog):
    return parse_snapshot(json.dumps(catalog).encode(), "fixture")[1]


def compare(before, after):
    return list(violations(index(build_catalog("1.0.0", [], before)), index(build_catalog("1.1.0", [], after))))


class CitationFloor(unittest.TestCase):
    def test_identifiers_and_wrappers_cannot_stand_in_for_prose(self):
        for quote in ["21", "21.", "\u200b２１", "merchantAdviceCode", 'merchantAdviceCode: "21"',
                      "braintree node merchantAdviceCode 21", "code 21 means PAYMENT_STOPPED",
                      "Merchant advice code 21", "response code 21", "field value: 21", "DO_NOT_TRY_AGAIN",
                      "response.code", "Stopped", "441", " ", "status: OTHER_CONSTANT"]:
            with self.subTest(quote=quote):
                self.assertFalse(has_description(row(), quote))
        self.assertFalse(has_description(row(field="error.decline_code", code="lost_card"),
                                         "error.decline_code: lost_card"))

    def test_explicit_mapping_or_one_descriptive_quote_is_enough(self):
        entry = row()
        entry["sources"].extend(row("Stop recurring payment")["sources"])
        self.assertFalse(compare([], [entry, row("41 = Cancelled", code="41")]))
        self.assertTrue(has_description(row(field="error.advice_code", code="do_not_try_again"),
                                        "Do not retry this payment."))

    def test_unchanged_and_deleted_rows_are_exempt(self):
        self.assertFalse(compare([row(), row(code="22")], [row()]))
        self.assertEqual(compare([row()], [row(), row(api="v2")]),
                         [("braintree", "v2", "merchantAdviceCode", "21", "exact")])

    def test_edits_to_actions_scopes_and_sources_all_count(self):
        for altered in [row(baseAction="stop"), row(field="other"), row(api="v2"), row(code="22")]:
            self.assertEqual(len(compare([row()], [altered])), 1)
        self.assertEqual(len(compare([row("Stop recurring payment")], [row()])), 1)

    def test_hydration_distinguishes_source_renumbering_from_shared_edits(self):
        base = build_catalog("1.0.0", [], [row(), row(api="v2")])
        proposed = deepcopy(base)
        proposed["sources"].insert(0, row("unused")["sources"][0])
        for scope in proposed["entriesByScope"].values():
            scope["exact"]["21"]["sourceIds"] = [1]
        self.assertFalse(list(violations(index(base), index(proposed))))
        proposed["sources"][1]["checkedAt"] = "2026-12-16"
        self.assertEqual(len(list(violations(index(base), index(proposed)))), 2)

    def test_exact_and_range_identities_do_not_mask_changed_bounds(self):
        span = row(codeRange={"first": "21", "last": "29"})
        shorter = row(codeRange={"first": "21", "last": "28"})
        self.assertEqual(compare([row(), span], [row(), shorter]),
                         [("braintree", "node", "merchantAdviceCode", "21", "range")])
        self.assertEqual(len(compare([row()], [span])), 1)
        with self.assertRaisesRegex(ValueError, "Duplicate catalog identity"):
            compare([], [span, shorter])
