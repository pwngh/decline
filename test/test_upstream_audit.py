"""Exercise the publisher audits without a network request."""
import json
import sys
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from hashlib import sha256
from io import StringIO
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from catalog_fixture import fixture_catalog
import audit_braintree
import audit_square
import audit_stripe
import build_braintree
import build_square
import upstream_audit
from upstream_audit import report_cli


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
        catalog = fixture_catalog([{**build_square.NS, "code": "A", "field": "errors[].code"},
                               {**build_square.NS, "code": "C", "field": "other"},
                               {**build_square.NS, "code": "C", "field": "errors[].code", "api": "other"}], (), 'fixture')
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


def stripe_spec(values):
    properties = {"type": {"type": "string", "enum": values}}
    envelope = {"type": "object", "required": ["error"], "properties": {"error": {"$ref": "#/components/schemas/api_errors"}}}
    schemas = {"error": envelope, "api_errors": {"type": "object", "required": ["type"], "properties": properties}}
    response = {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/error"}}}}
    return {"openapi": "3.0.0", "components": {"schemas": schemas}, "paths": {"/v1/payment_intents": {
        "post": {"responses": {"default": response}}}}}


class StripeFeed(unittest.TestCase):
    def setUp(self):
        self.reviewed = json.dumps(stripe_spec(["api_error", "card_error"])).encode()
        digest = patch.object(audit_stripe, "SHA256", sha256(self.reviewed).hexdigest())
        digest.start()
        self.addCleanup(digest.stop)

    def compare(self, spec):
        with patch.object(audit_stripe, "fetch_spec", side_effect=[self.reviewed, json.dumps(spec).encode()]):
            return audit_stripe.audit("a" * 40)

    def test_added_and_removed_types_are_qualified(self):
        spec = stripe_spec(["new_error", "card_error"])
        spec["components"]["schemas"]["api_errors"]["properties"]["code"] = {"enum": ["unrelated"]}
        report = self.compare(spec)
        self.assertEqual((report["processor"], report["api"], report["status"]), ("stripe", "v1", "changed"))
        self.assertEqual(report["fields"], {"error.type": {
            "reviewedCount": 2, "upstreamCount": 2, "catalogCount": 4, "mappedUpstreamCount": 1,
            "added": [{"code": "new_error"}], "removed": [{"code": "api_error"}], "changed": [],
        }})
        self.assertEqual(self.compare(stripe_spec(["card_error", "api_error"]))["status"], "unchanged")

    def test_missing_binding_or_malformed_enum_does_not_report_removals(self):
        wrong_binding = stripe_spec(["api_error"])
        wrong_binding["components"]["schemas"]["error"]["properties"]["error"]["$ref"] = "#/components/schemas/other"
        for spec in [{}, wrong_binding, *(stripe_spec(x) for x in ([], ["x", "x"], [1], "bad"))]:
            with self.subTest(spec=spec):
                report = self.compare(spec)
                self.assertEqual(report["status"], "incomplete")
                self.assertNotIn("fields", report)

    def test_unsupported_binding_changes_are_incomplete(self):
        for target, change in [
            ("root", {"openapi": "3.1.0"}),
            ("response", {"$ref": "#/components/responses/Other"}),
            ("error", {"type": "string"}),
            ("error", {"allOf": [{"$ref": "#/components/schemas/Other"}]}),
            ("api_errors", {"type": "array"}),
            ("api_errors", {"oneOf": [{"type": "null"}]}),
            ("type", {"not": {"enum": ["card_error"]}}),
            ("type", {"$ref": "#/components/schemas/Other"}),
            ("type", {"enum": ["api_error", "card_error"], "const": "api_error"}),
            ("type", {"pattern": "^card_error$"}),
        ]:
            with self.subTest(target=target, change=change):
                spec = stripe_spec(["api_error", "card_error"])
                schemas = spec["components"]["schemas"]
                targets = {**schemas, "root": spec, "type": schemas["api_errors"]["properties"]["type"],
                           "response": spec["paths"]["/v1/payment_intents"]["post"]["responses"]["default"]}
                targets[target].update(change)
                report = self.compare(spec)
                self.assertEqual(report["status"], "incomplete")
                self.assertNotIn("fields", report)

        spec = stripe_spec(["api_error", "card_error"])
        spec["openapi"] = "3.0.3"
        leaf = spec["components"]["schemas"]["api_errors"]["properties"]["type"]
        leaf.update({"title": "An updated label", "description": "New wording", "example": "card_error",
                     "deprecated": False, "x-publisher-note": "Updated reference"})
        self.assertEqual(self.compare(spec)["status"], "unchanged")

    def test_deeply_nested_source_exits_with_an_incomplete_json_report(self):
        nested = b"[" * 5000 + b"0" + b"]" * 5000
        # Decoder recursion limits vary with the Python build and process stack.
        for upstream in (nested, RecursionError("decoder recursion limit")):
            with patch.object(audit_stripe, "fetch_spec", side_effect=[self.reviewed, upstream]), \
                 patch.object(sys, "argv", ["audit_stripe.py", "--revision", "a" * 40, "--json"]), \
                 redirect_stdout(StringIO()) as output:
                status = report_cli(audit_stripe.audit, "Stripe v1 error.type", "")
            report = json.loads(output.getvalue())
            self.assertEqual((status, report["status"]), (1, "incomplete"))
            self.assertNotIn("fields", report)
            self.assertIn("error", report)

    def test_pinned_revision_checks_digest_and_fetches_once(self):
        with patch.object(audit_stripe, "publisher_revision", return_value=audit_stripe.REV), \
             patch.object(audit_stripe, "fetch_spec", return_value=self.reviewed) as fetch:
            report = audit_stripe.audit()
            self.assertEqual(report["status"], "unchanged")
            self.assertEqual(report["upstreamRevision"], report["reviewedRevision"])
            fetch.assert_called_once_with(audit_stripe.REPO, audit_stripe.REV, audit_stripe.PATH)
        for side_effect in ([b"unreviewed"], [self.reviewed, OSError("offline")]):
            with self.subTest(side_effect=side_effect), patch.object(audit_stripe, "fetch_spec", side_effect=side_effect):
                report = audit_stripe.audit("a" * 40)
                self.assertEqual(report["status"], "incomplete")
                self.assertNotIn("fields", report)


# Status.All() from braintree/braintree_node's reviewed Transaction (MIT, see licenses/braintree-node).
BRAINTREE_SOURCE = """class Transaction extends AttributeSetter {
  static initClass() {
    this.Type = {
      Sale: "sale",
    };
    this.Status = {
      Authorized: "authorized",
      Failed: "failed",
      All() {
        let all = [];

        for (let key in this) {
          if (!this.hasOwnProperty(key)) {
            continue;
          }
          let value = this[key];

          if (key !== "All") {
            all.push(value);
          }
        }

        return all;
      },
    };
    this.GatewayRejectionReason = {
      Duplicate: "duplicate",
      Fraud: "fraud",
    };
  }
}
Transaction.initClass();
"""


class BraintreeFeed(unittest.TestCase):
    def setUp(self):
        self.reviewed = BRAINTREE_SOURCE.encode()
        digest = patch.dict(build_braintree.DIGESTS, {"transaction.js": sha256(self.reviewed).hexdigest()})
        digest.start()
        self.addCleanup(digest.stop)

    def compare(self, source):
        with patch.object(audit_braintree, "fetch_spec", side_effect=[self.reviewed, source.encode()]):
            return audit_braintree.audit("a" * 40)

    def test_membership_changes_remain_field_qualified(self):
        current = BRAINTREE_SOURCE.replace('      Failed: "failed",', '      Extra: "duplicate",')
        current = current.replace('      Duplicate: "duplicate",', '      Extra: "failed",')
        report = self.compare(current)
        self.assertEqual((report["processor"], report["api"], report["status"]), ("braintree", "node", "changed"))
        self.assertIn("static", report["sourceScope"].lower())
        for field, count, added, removed in [("status", 13, "duplicate", "failed"),
                                              # The catalog also maps excessive_retry, which the Node SDK does not name.
                                              ("gatewayRejectionReason", 10, "failed", "duplicate")]:
            self.assertEqual(report["fields"][field], {
                "reviewedCount": 2, "upstreamCount": 2, "catalogCount": count, "mappedUpstreamCount": 1,
                "added": [{"code": added}], "removed": [{"code": removed}], "changed": [],
            })
        reordered = BRAINTREE_SOURCE.replace('      Authorized: "authorized",\n      Failed: "failed",',
                                              '      Failed: "failed",\n      Authorized: "authorized",')
        unrelated = reordered.replace('      Sale: "sale",', '      ...otherValues,\n      Count() { return 2; },')
        unrelated = unrelated.replace("    this.Type = {", "    /* Transaction.Status is documented elsewhere. */\n    this.Type = {")
        self.assertEqual(self.compare(unrelated)["status"], "unchanged")

    def test_comments_and_blank_lines_preserve_member_citation_lines(self):
        row = '      RiskCheck: "risk_check", // new reason'
        block = f"\n      // Applies to risk checks\n      /* reviewed\n         reason */\n{row}\n"
        source = BRAINTREE_SOURCE.replace('      Fraud: "fraud",', '      Fraud: "fraud",\n' + block)
        report = self.compare(source)
        self.assertEqual(report["status"], "changed")
        self.assertEqual(report["fields"]["gatewayRejectionReason"]["added"], [{"code": "risk_check"}])
        lines = source.splitlines()
        self.assertEqual(build_braintree.sdk_enums(lines)["gatewayRejectionReason"]["risk_check"], lines.index(row) + 1)

    def test_reading_a_status_does_not_hide_a_gateway_reason_change(self):
        source = BRAINTREE_SOURCE + 'const knownFailure = Transaction.Status.Failed;\n'
        source = source.replace('      Fraud: "fraud",', '      RiskCheck: "risk_check",')
        report = self.compare(source)
        self.assertEqual(report["status"], "changed")
        self.assertEqual(report["fields"]["gatewayRejectionReason"]["added"], [{"code": "risk_check"}])
        self.assertEqual(report["fields"]["status"]["added"], [])

    def test_reports_sdk_string_literals_outside_catalog_pattern(self):
        source = BRAINTREE_SOURCE.replace('      Fraud: "fraud",', '      Fraud: "fraud",\n      Cvv2: "cvv2",')
        report = self.compare(source)
        self.assertEqual(report["status"], "changed")
        field = report["fields"]["gatewayRejectionReason"]
        self.assertEqual((field["upstreamCount"], field["mappedUpstreamCount"], field["added"]),
                         (3, 2, [{"code": "cvv2"}]))

    def test_incomplete_or_unrecognized_source_does_not_publish_a_diff(self):
        member = '      Failed: "failed",'
        for original, replacement in [
            (member, '      ...StatusValues,'),
            (member, '      Failed: getValue(),'),
            (member, '      Failed: "failed"'),
            (member, '      Failed: "authorized",'),
            (member, '      Authorized: "other",'),
            (member, '      All: "all",'),
            ('      Fraud: "fraud",\n    };', '      Fraud: "fraud",'),
            ('      Duplicate: "duplicate",\n      Fraud: "fraud",\n', ''),
            ("        return all;", "        return [];"),
            ("      All() {", "      Values() {"),
            ("    this.Status = {", "    this.OldStatus = {"),
            ("    this.Type = {", "    this.Status = {"),
            ("class Transaction extends", "class Verification extends"),
            ("    this.Status = {", "    /*\n    this.Status = {"),
            ("    this.Status = {", "    if (false) {\n    this.Status = {"),
            ("    this.Status = {", "    if (false)\n    this.Status = {"),
            ("Transaction.initClass();", "Transaction.initialize();"),
            ("    this.Type = {", "    this.Status = unknown;\n    this.Type = {"),
            ("Transaction.initClass();", 'Transaction.initClass();\nTransaction.Status.Failed = "other";'),
            ("Transaction.initClass();", 'Transaction.initClass();\nObject.assign(Transaction\n  ["Status"], extra);'),
        ]:
            with self.subTest(original=original, replacement=replacement):
                report = self.compare(BRAINTREE_SOURCE.replace(original, replacement))
                self.assertEqual(report["status"], "incomplete")
                self.assertNotIn("fields", report)
                self.assertIn("error", report)

    def test_pinned_revision_fetches_once_and_checks_source_digest(self):
        with patch.object(audit_braintree, "publisher_revision", return_value=audit_braintree.REV), \
             patch.object(audit_braintree, "fetch_spec", return_value=self.reviewed) as fetch:
            report = audit_braintree.audit()
        self.assertEqual(report["status"], "unchanged")
        fetch.assert_called_once_with(audit_braintree.REPO, audit_braintree.REV, audit_braintree.SDK_PATH)
        for side_effect in ([b"unreviewed source"], [self.reviewed, OSError("offline")]):
            with self.subTest(side_effect=side_effect), patch.object(audit_braintree, "fetch_spec", side_effect=side_effect):
                report = audit_braintree.audit("a" * 40)
                self.assertEqual(report["status"], "incomplete")
                self.assertNotIn("fields", report)


class PublisherRevision(unittest.TestCase):
    def resolve(self, environment):
        sent = []

        class Response:
            def __enter__(self):
                return self

            def __exit__(self, *error):
                return False

            def read(self, limit):
                return b"a" * 40 + b"\n"

        class Opener:
            def open(self, request, timeout):
                sent.append(request)
                return Response()

        with patch.dict(upstream_audit.os.environ, environment, clear=True), \
             patch.object(upstream_audit, "build_opener", return_value=Opener()) as opener:
            self.assertEqual(upstream_audit.publisher_revision("publisher/specification"), "a" * 40)
        opener.assert_called_once_with(upstream_audit.GitHubApiRedirects)
        self.assertEqual(sent[0].full_url, "https://api.github.com/repos/publisher/specification/commits/HEAD")
        return sent[0].get_header("Authorization")

    def test_workflow_token_authenticates_the_revision_request(self):
        self.assertEqual(self.resolve({"GH_TOKEN": "workflow-token"}), "Bearer workflow-token")
        self.assertEqual(self.resolve({"GITHUB_TOKEN": "runner-token"}), "Bearer runner-token")
        self.assertIsNone(self.resolve({}))
        self.assertIsNone(self.resolve({"GH_TOKEN": ""}))

    def test_token_follows_a_rename_on_the_api_host_only(self):
        request = upstream_audit.Request("https://api.github.com/repos/publisher/specification/commits/HEAD",
                                         headers={"Authorization": "Bearer workflow-token"})
        handler = upstream_audit.GitHubApiRedirects()
        renamed = handler.redirect_request(request, None, 301, "Moved Permanently", {},
                                           "https://api.github.com/repositories/1/commits/HEAD")
        self.assertEqual(renamed.get_header("Authorization"), "Bearer workflow-token")
        for target in ("https://example.com/repositories/1/commits/HEAD",
                       "http://api.github.com/repositories/1/commits/HEAD",
                       "https://api.github.com.example.com/repositories/1/commits/HEAD"):
            with self.subTest(target=target), self.assertRaises(upstream_audit.HTTPError):
                handler.redirect_request(request, None, 302, "Found", {}, target)


if __name__ == "__main__":
    unittest.main()
