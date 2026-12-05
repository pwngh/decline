"""Exercise the Square publisher audit without a network request."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audit_square
import build_square


def example():
    def enum(elements):
        return {"type": "string", "enum": [e["name"] for e in elements], "x-enum-elements": elements}
    def ref(name):
        return {"$ref": "#/components/schemas/" + name}
    return {"info": {"version": "2.0"}, "components": {"schemas": {
        "CreatePaymentResponse": {"properties": {"errors": {"type": "array", "items": ref("Error")}}},
        "Error": {"required": ["code", "category"], "properties": {"code": ref("ErrorCode"), "category": ref("ErrorCategory")}},
        "ErrorCode": enum([{"name": "A", "description": "before", "error-category": "PAYMENT"},
                           {"name": "B", "description": "second", "error-category": "PAYMENT"}]),
        "ErrorCategory": enum([{"name": "PAYMENT", "description": "Payments"},
                               {"name": "REQUEST", "description": "Requests"}]),
    }}}


class SquareFeed(unittest.TestCase):
    def test_field_qualified_changes_ignore_unrelated_fields_and_enum_order(self):
        baseline = example()
        current = deepcopy(baseline)
        enums = current["components"]["schemas"]
        codes = enums["ErrorCode"]
        codes["enum"] = ["C", "A"]
        codes["x-enum-elements"] = [
            {"name": "A", "description": "after", "error-category": "REQUEST"},
            {"name": "C", "description": "new", "error-category": "REQUEST"},
        ]
        enums["ErrorCategory"]["enum"].reverse()
        enums["Other"] = {"enum": ["UNRELATED"]}
        catalog = {"entries": [{**build_square.NS, "code": "A", "field": "errors[].code"},
                               {**build_square.NS, "code": "C", "field": "other"},
                               {**build_square.NS, "code": "C", "field": "errors[].code", "api": "other"}]}
        result = audit_square.compare(build_square.error_enums(baseline), build_square.error_enums(current), catalog)
        self.assertEqual(result["errors[].code"], {
            "reviewedCount": 2, "upstreamCount": 2, "catalogCount": 1, "mappedUpstreamCount": 1,
            "added": [{"code": "C", "description": "new", "error-category": "REQUEST"}],
            "removed": [{"code": "B", "description": "second", "error-category": "PAYMENT"}],
            "changed": [{"code": "A", "changes": {
                "description": {"before": "before", "after": "after"},
                "error-category": {"before": "PAYMENT", "after": "REQUEST"},
            }}],
        })
        self.assertEqual(result["errors[].category"]["changed"], [])

    def test_invalid_upstream_is_incomplete_without_a_diff(self):
        for mode in ("wrong binding", "missing metadata", "duplicate", "unavailable"):
            with self.subTest(mode=mode):
                source = example()
                schemas = source["components"]["schemas"]
                if mode == "wrong binding":
                    schemas["Error"]["properties"]["code"]["$ref"] = "#/components/schemas/Other"
                if mode == "missing metadata":
                    schemas["ErrorCode"]["x-enum-elements"].pop()
                if mode == "duplicate":
                    schemas["ErrorCode"]["x-enum-elements"].append(schemas["ErrorCode"]["x-enum-elements"][0])
                error = OSError("publisher offline") if mode == "unavailable" else None
                with patch.object(audit_square, "read_source", return_value=json.dumps(example())), \
                     patch.object(audit_square, "fetch_source", return_value=json.dumps(source), side_effect=error):
                    report = audit_square.audit("a" * 40)
                self.assertEqual(report["status"], "incomplete")
                self.assertIn("error", report)
                self.assertIn("observedAt", report)
                self.assertNotIn("fields", report)

    def test_matching_head_uses_one_digest_checked_source(self):
        with patch.object(audit_square, "current_revision", return_value=build_square.REV), \
             patch.object(audit_square, "read_source", return_value=json.dumps(example())) as reviewed, \
             patch.object(audit_square, "fetch_source") as second_fetch:
            report = audit_square.audit()
        self.assertEqual(report["status"], "unchanged")
        self.assertEqual(report["reviewedRevision"], report["upstreamRevision"])
        reviewed.assert_called_once_with(None)
        second_fetch.assert_not_called()

        with patch.object(build_square, "fetch_source", return_value=b"unreviewed source"):
            self.assertEqual(audit_square.audit(build_square.REV)["status"], "incomplete")


if __name__ == "__main__":
    unittest.main()
