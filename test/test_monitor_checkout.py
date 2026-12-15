"""Verify that Checkout.com processing advice stays bound to the payments-201 profile."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from advice_sources import digest
import monitor_checkout as checkout


def spec():
    fields = {"recommendation_code": {"type": "string", "example": "02"},
              "partner_merchant_advice_code": {"type": "string"}}
    processing = {"type": "object", "properties": fields}
    payment = {"type": "object", "properties": {"processing": processing}}
    response = {"content": {"application/json": {"schema": {"$ref": "#/components/schemas/PaymentResponse"}}}}
    value = {"approved": True, "status": "Authorized", "processing": {"recommendation_code": 2}}
    response["content"]["application/json"]["examples"] = {"PaymentResponse": {"value": value}}
    return {"components": {"schemas": {"PaymentResponse": payment}},
            "paths": {"/payments": {"post": {"responses": {"201": response, "202": {}}}}}}


class CheckoutMonitor(unittest.TestCase):
    def test_only_the_two_201_response_fields_are_pinned(self):
        expected = [{"type": "string", "example": "02"}, {"type": "string"}]
        with patch.object(checkout, "FIELDS", digest(expected)):
            candidate = spec()
            candidate["paths"]["/payments"]["post"]["responses"]["202"]["description"] = "New"
            candidate["components"]["schemas"]["PaymentResponse"]["properties"]["id"] = {"type": "string"}
            checkout.check_fields(json.dumps(candidate))
            processing = "components.schemas.PaymentResponse.properties.processing"
            example = "paths./payments.post.responses.201.content.application/json.examples.PaymentResponse.value"
            for path, change in [
                (example, {"approved": False}),
                (example + ".processing", {"recommendation_code": "02"}),
                (example + ".processing", {"partner_merchant_advice_code": 21}),
                ("paths./payments.post.responses.201", {"$ref": "#/other"}),
                ("paths./payments.post.responses.201.content.application/json.schema", {"$ref": "#/other"}),
                (processing, {"type": "string"}),
                (processing, {"$ref": "#/another/processing"}),
                (processing + ".properties.partner_merchant_advice_code", {"type": "integer"}),
                (processing + ".properties.recommendation_code", {"example": 2}),
            ]:
                candidate = spec()
                target = candidate
                for part in path.split("."):
                    target = target[part]
                target.update(change)
                with self.subTest(path=path), self.assertRaises(ValueError):
                    checkout.check_fields(json.dumps(candidate))

    def test_field_names_and_both_tables_are_independent(self):
        text = """# Recommendation codes
Applies to Mastercard and Visa.
| Recommendation code | Recommendation summary | Possible decline reasons |
| --- | --- | --- |
| `03` | Do not try again | Closed |
## Partner merchant advice codes
The field is `processing.partner_merchant_advice_code`.
```json
{"processing":{"recommendation_code":"02","partner_merchant_advice_code":"24"}}
```
### Mastercard merchant advice codes
| Merchant advice code | Recommendation summary | Possible decline reasons |
| --- | --- | --- |
| `03` | Do not try again | Closed |
| `21` | Do not try again | Cancellation |
"""
        rows = [["`03`", "Do not try again", "Closed"], ["`21`", "Do not try again", "Cancellation"]]
        prose = ["Applies to Mastercard and Visa.", "The field is `processing.partner_merchant_advice_code`."]
        with patch.object(checkout, "SCOPE", digest(prose)), \
                patch.object(checkout, "RECOMMENDATIONS", digest(rows[:1])), \
                patch.object(checkout, "MASTERCARD", digest(rows)):
            checkout.check_advice(text)
            for before, after in [("and Visa", "only"), ("field is", "field was"),
                                  ("processing.", "other."), ('"02"', "2"), ("03", "3"),
                                  ("recommendation_code", "advice_code"), ("Closed", "Complete"),
                                  ("Mastercard merchant", "Visa merchant"), ("Cancellation", "Hold"),
                                  ("`21` | Do not try again", "`21` | Retry")]:
                with self.subTest(before=before), self.assertRaises((ValueError, KeyError)):
                    checkout.check_advice(text.replace(before, after, 1))
