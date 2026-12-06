from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from catalog_fixture import fixture_catalog
from audit_coverage import decision_rows, field_rows


def entry(field, code, *, api="json", **changes):
    return {"processor": "authorize.net", "api": api, "field": field, "code": code,
            "reason": "example", "baseAction": "stop", "cardStatus": "unknown",
            "errorKind": "issuer_decline", "audience": "merchant", **changes}


class CoverageAuditTest(unittest.TestCase):
    def test_fields_count_ranges_and_show_each_kind_of_binding(self):
        rows = [entry("status", "04", codeRange={"first": "04", "last": "06"}), entry("status", "04"),
                entry("message", "01"), entry("status", "04", api="legacy")]
        profiles = [{"processor": "authorize.net", "api": api, "fields": fields}
                    for api, fields in [("json", {"status": 3, "message": 1}), ("legacy", {"status": 1})]]
        binding = {"processor": "authorize.net", "api": "json", "primary": ["status"]}
        ops = {"authorizeNet.status": binding, "authorizeNet.transaction": {
            **binding, "extra": ["status"], "requestEnvelope": {"fields": ["message"]}}}
        result = list(field_rows(fixture_catalog(rows, profiles, 'fixture'), ops))
        self.assertEqual(result, [
            ("authorize.net", "json", "message", 1, 1, "authorizeNet.transaction", ""),
            ("authorize.net", "json", "status", 2, 3, "authorizeNet.transaction", "authorizeNet.status"),
            ("authorize.net", "legacy", "status", 1, 1, "", ""),
        ])
        ops["authorizeNet.transaction"]["extra"].append("unpublished")
        with self.assertRaisesRegex(ValueError, "unpublished"):
            list(field_rows(fixture_catalog(rows, profiles, 'fixture'), ops))

    def test_decision_differences_keep_scope_leading_zeros_and_range_bounds(self):
        first = entry("code", "04", codeRange={"first": "04", "last": "06"})
        exact = entry("code", "04", baseAction="check_status_first")
        other = entry("code", "4", api="report")
        rows = [other, first, exact, {**exact, "processor": "other"}, entry("code", "8", reason="unique")]
        result = list(decision_rows(fixture_catalog(rows, (), 'fixture')))
        self.assertEqual([(r[0], r[2], r[4], r[5], r[6]) for r in result], [
            ("authorize.net", "json", "04", "", "check_status_first"),
            ("authorize.net", "json", "04", "06", "stop"),
            ("authorize.net", "report", "4", "", "stop"),
        ])
        self.assertEqual(result, list(decision_rows(fixture_catalog(list(reversed(rows)), (), 'fixture'))))
