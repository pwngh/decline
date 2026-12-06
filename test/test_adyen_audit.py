"""Audit the two field-qualified Adyen Checkout v72 success responses."""
from copy import deepcopy
import hashlib
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import audit_adyen
import build_adyen


def specification():
    spec = {"openapi": "3.1.0", "info": {"version": "72"}, "paths": {}, "components": {"schemas": {}}}
    for path, name in (("/payments", "PaymentResponse"), ("/payments/details", "PaymentDetailsResponse")):
        reference = {"$ref": f"#/components/schemas/{name}"}
        spec["paths"][path] = {"post": {"responses": {"200": {"content": {"application/json": {"schema": reference}}}}}}
        spec["components"]["schemas"][name] = {"type": "object", "properties": {"resultCode": {
            "type": "string", "enum": ["Authorised", "Pending", "Success"],
            "description": "The payment outcome.\n\nPossible values:\n\n* **Authorised** – Accepted.\n"
                           "* **Pending** – Await the result.\nThis is an interim state.",
        }}}
    return spec


class AdyenFeed(unittest.TestCase):
    def setUp(self):
        self.baseline = json.dumps(specification()).encode()
        pin = patch.object(build_adyen, "SPEC_SHA", hashlib.sha256(self.baseline).hexdigest())
        pin.start()
        self.addCleanup(pin.stop)

    def compare(self, updated):
        with patch.object(build_adyen, "fetch_spec", side_effect=[self.baseline, json.dumps(updated).encode()]):
            return audit_adyen.audit("a" * 40)

    def test_shared_enumerations_and_only_documented_meanings(self):
        spec = specification()
        for schema in spec["components"]["schemas"].values():
            field = schema["properties"]["resultCode"]
            field["enum"] = ["Success", "New_2", "Authorised"]
            field["description"] = "Possible values:\n* **Authorised** – New wording."
            schema["properties"]["refusalReasonCode"] = {"type": "integer"}
        report = self.compare(spec)
        self.assertEqual((report["status"], report["processor"], report["api"]),
                         ("changed", "adyen", "checkout-v72-payments"))
        self.assertEqual(report["fields"], {"resultCode": {
            "reviewedCount": 3, "upstreamCount": 3, "catalogCount": 14, "mappedUpstreamCount": 2,
            "added": [{"code": "New_2", "description": None}],
            "removed": [{"code": "Pending", "description": "Await the result. This is an interim state."}],
            "changed": [{"code": "Authorised", "changes": {"description": {"before": "Accepted.", "after": "New wording."}}}],
        }})

    def test_removing_the_optional_description_reports_lost_definitions(self):
        spec = specification()
        for schema in spec["components"]["schemas"].values():
            del schema["properties"]["resultCode"]["description"]
        report = self.compare(spec)
        self.assertEqual(report["status"], "changed")
        changes = report["fields"]["resultCode"]["changed"]
        self.assertEqual([item["code"] for item in changes], ["Authorised", "Pending"])
        self.assertTrue(all(item["changes"]["description"]["after"] is None for item in changes))

    def test_detached_field_prose_is_outside_the_last_code_definition(self):
        spec = specification()
        field = spec["components"]["schemas"]["PaymentDetailsResponse"]["properties"]["resultCode"]
        field["description"] += "\n\nSee the payment flow guide for examples."
        self.assertEqual(self.compare(spec)["status"], "unchanged")

    def test_changed_details_response_cannot_be_reported_as_payment_coverage(self):
        for change in ("member", "description"):
            with self.subTest(change=change):
                spec = specification()
                field = spec["components"]["schemas"]["PaymentDetailsResponse"]["properties"]["resultCode"]
                if change == "member":
                    field["enum"].append("Unexpected")
                else:
                    field["description"] = field["description"].replace("Accepted.", "Different.")
                report = self.compare(spec)
                self.assertEqual(report["status"], "incomplete")
                self.assertNotIn("fields", report)
                self.assertIn("/payments and /payments/details disagree", report["error"])
                self.assertIn("Unexpected" if change == "member" else "Authorised", report["error"])

    def test_optional_nonnullable_wire_contract_and_binding_are_required(self):
        for target, edit in [
            ("route", {"$ref": "#/wrong"}),
            ("post", {"responses": {"422": {}}}),
            ("responses", {"201": {}}),
            ("body", {"$ref": "#/components/schemas/Other"}),
            ("object", {"required": ["resultCode"]}),
            ("object", {"allOf": [{"required": ["resultCode"]}]}),
            ("field", {"type": ["string", "null"]}),
            ("field", {"nullable": True}),
            ("field", {"description": None}),
            ("field", {"allOf": [{"const": "Success"}]}),
            ("field", {"enum": ["Authorised", 4]}),
            ("field", {"enum": ["Authorised", "Authorised"]}),
            ("field", {"description": "Possible values:\n- Authorised: different grammar"}),
        ]:
            with self.subTest(target=target, edit=edit):
                spec = specification()
                route = spec["paths"]["/payments/details"]
                responses = route["post"]["responses"]
                obj = spec["components"]["schemas"]["PaymentDetailsResponse"]
                targets = {"route": route, "post": route["post"], "responses": responses,
                           "body": responses["200"]["content"]["application/json"]["schema"],
                           "object": obj, "field": obj["properties"]["resultCode"]}
                targets[target].update(edit)
                report = self.compare(spec)
                self.assertEqual(report["status"], "incomplete")
                self.assertNotIn("fields", report)

    def test_shared_local_reference_or_single_allof_preserves_eligible_codes(self):
        spec = specification()
        schemas = spec["components"]["schemas"]
        target = deepcopy(schemas["PaymentResponse"]["properties"]["resultCode"])
        target["enum"].reverse()
        schemas["CheckoutResult"] = target
        ref = {"$ref": "#/components/schemas/CheckoutResult"}
        schemas["PaymentResponse"]["properties"]["resultCode"] = ref
        schemas["PaymentDetailsResponse"]["properties"]["resultCode"] = {"allOf": [ref]}
        self.assertEqual(self.compare(spec)["status"], "unchanged")
        schemas["CheckoutResult"] = ref
        self.assertEqual(self.compare(spec)["status"], "incomplete")

    def test_pinned_revision_reads_once_and_fails_closed_on_wrong_bytes(self):
        with patch.object(build_adyen, "fetch_spec", return_value=self.baseline) as fetch:
            report = audit_adyen.audit(build_adyen.REV)
        self.assertEqual(report["status"], "unchanged")
        fetch.assert_called_once_with(build_adyen.REPO, build_adyen.REV, build_adyen.SPEC_PATH)
        with patch.object(build_adyen, "fetch_spec", return_value=b"changed"):
            report = audit_adyen.audit(build_adyen.REV)
        self.assertEqual(report["status"], "incomplete")
        self.assertIn("digest", report["error"])
