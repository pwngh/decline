import hashlib
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from catalog_fixture import fixture_catalog


SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "diff_catalog.py"


def entry(code, field="status", **overrides):
    return {
        "processor": "fixture", "api": "v1", "field": field, "code": code,
        "processorText": "The payment is on hold.", "reason": "held_for_review",
        "baseAction": "check_status_first", "cardStatus": "unknown",
        "errorKind": "gateway_state", "audience": "merchant", "rules": [],
        "sources": [{"url": "https://example.org/fixture", "checkedAt": "2026-12-01",
                     "quote": "Payment held for review."}], **overrides,
    }


def snapshot(entries, fields, patterns=None):
    profile = {"processor": "fixture", "api": "v1", "fields": fields}
    if patterns is not None:
        profile["codePatterns"] = patterns
    return fixture_catalog(entries, [profile], "1.0.0")


class CatalogDiffTest(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.before = Path(directory.name) / "before.json"
        self.after = Path(directory.name) / "after.json"

    def run_diff(self, before, after, *, check=True):
        self.before.write_text(json.dumps(before), encoding="utf-8")
        self.after.write_text(json.dumps(after, indent=2), encoding="utf-8")
        return subprocess.run([sys.executable, "-B", str(SCRIPT), str(self.before), str(self.after)],
                              capture_output=True, check=check, timeout=5)

    def test_inconsistent_exact_identity_is_rejected(self):
        row = entry("04")
        invalid = snapshot([row], {"status": 1})
        scope = invalid["entriesByScope"]["fixture|v1|status"]
        scope["exact"]["other"] = scope["exact"]["04"]
        result = self.run_diff(snapshot([row], {"status": 1}), invalid, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertFalse(result.stdout)
        self.assertIn(b"invalid stored entry", result.stderr.lower())

    def test_same_version_and_semantics_can_have_different_bytes(self):
        rows = [entry("04"), entry("4")]
        before = snapshot(rows, {"status": 2})
        after = {key: value for key, value in reversed(before.items())}
        after["entriesByScope"] = snapshot(list(reversed(rows)), {"status": 2})["entriesByScope"]
        output = self.run_diff(before, after).stdout
        self.assertEqual(output, self.run_diff(before, after).stdout)
        report = json.loads(output)
        for path, side in [(self.before, "before"), (self.after, "after")]:
            self.assertEqual(report[side], {"dataVersion": "1.0.0",
                                            "sha256": hashlib.sha256(path.read_bytes()).hexdigest()})
        self.assertNotEqual(report["before"]["sha256"], report["after"]["sha256"])
        empty = {"added": [], "removed": [], "changed": []}
        self.assertEqual(report["entries"], empty)
        self.assertEqual(report["fields"], empty)

    def test_field_qualified_changes_keep_behavior_description_and_evidence(self):
        added = entry("04", "detail")
        removed = entry("04", "summary")
        first, second, third = entry("1"), entry("2"), entry("3")
        checked = {"sandbox": "fixture", "endpoint": "/fixture", "date": "2026-12-02"}
        sources = [{**first["sources"][0], "checkedAt": "2026-12-02"}]
        before = snapshot([first, second, third, removed], {"status": 3, "detail": 0, "summary": 1})
        after = snapshot([
            {**third, "baseAction": "stop", "sources": sources},
            {**second, "processorText": "Updated description.", "tested": checked},
            {**first, "sources": sources}, added,
        ], {"status": 3, "detail": 1, "summary": 0})
        report = json.loads(self.run_diff(before, after).stdout)["entries"]
        self.assertEqual(report["added"], [added])
        self.assertEqual(report["removed"], [removed])
        evidence, description, behavior = report["changed"]
        self.assertEqual([(change["code"], change["classification"]) for change in report["changed"]],
                         [("1", "evidence"), ("2", "description"), ("3", "behavior")])
        for change in report["changed"]:
            self.assertEqual((change["processor"], change["api"], change["field"], change["kind"]),
                             ("fixture", "v1", "status", "exact"))
        source_change = {"before": first["sources"], "after": sources}
        self.assertEqual(evidence["changes"], {"sources": source_change})
        self.assertEqual(description["changes"], {
            "processorText": {"before": second["processorText"], "after": "Updated description."},
            "tested": {"after": checked},
        })
        self.assertEqual(behavior["changes"], {
            "baseAction": {"before": third["baseAction"], "after": "stop"}, "sources": source_change,
        })

    def test_large_range_and_same_first_exact_override_remain_distinct(self):
        first, last, new_last = "0" * 128, "9" * 128, "8" * 128
        exact = entry(first)
        span = entry(first, codeRange={"first": first, "last": last})
        new_bounds = {"first": first, "last": new_last}
        pattern = {"status": "[0-9]{128}"}
        before = snapshot([span, exact], {"status": int(last) + 1}, pattern)
        after = snapshot([{**exact, "baseAction": "stop"}, {**span, "codeRange": new_bounds}],
                         {"status": int(new_last) + 1}, pattern)
        report = json.loads(self.run_diff(before, after).stdout)
        changes = report["entries"]["changed"]
        self.assertFalse(report["entries"]["added"])
        self.assertFalse(report["entries"]["removed"])
        self.assertEqual([(row["code"], row["kind"]) for row in changes], [(first, "exact"), (first, "range")])
        self.assertEqual(changes[0]["changes"], {"baseAction": {"before": "check_status_first", "after": "stop"}})
        self.assertEqual(changes[1]["changes"], {"codeRange": {"before": span["codeRange"], "after": new_bounds}})
        for catalog in [before, after]:
            scope = catalog["entriesByScope"]["fixture|v1|status"]
            catalog["entriesByScope"] = {**catalog["entriesByScope"], "fixture|v1|status": dict(reversed(scope.items()))}
        self.assertEqual(json.loads(self.run_diff(before, after).stdout)["entries"], report["entries"])

    def test_profile_pattern_changes_do_not_require_an_entry_change(self):
        rows = [entry("04")]
        before = snapshot(rows, {"status": 1, "obsolete": 0})
        after = snapshot(rows, {"status": 1, "new": 0}, {"status": "[0-9]{2}"})
        report = json.loads(self.run_diff(before, after).stdout)
        self.assertEqual(report["entries"], {"added": [], "removed": [], "changed": []})
        namespace = {"processor": "fixture", "api": "v1"}
        default = "[0-9]{1,2}"
        self.assertEqual(report["fields"], {
            "added": [{**namespace, "field": "new", "count": 0, "codePattern": default}],
            "removed": [{**namespace, "field": "obsolete", "count": 0, "codePattern": default}],
            "changed": [{**namespace, "field": "status", "changes": {
                "codePattern": {"before": default, "after": "[0-9]{2}"}}}],
        })


if __name__ == "__main__":
    unittest.main()
