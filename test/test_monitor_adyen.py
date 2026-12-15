"""Offline mutations for the Adyen v72 field path and Mastercard advice table."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from advice_sources import digest
import monitor_adyen as adyen


def spec():
    data = {"type": "object", "additionalProperties": {"type": "string"}, "description": "Optional data",
            "x-anyOf": [{"$ref": "#/components/schemas/ResponseAdditionalDataCommon"}]}
    schemas = {
        "PaymentResponse": {"type": "object", "properties": {"additionalData": data}},
        "ResponseAdditionalDataCommon": {"type": "object", "properties": {"merchantAdviceCode": {"type": "string"}}},
    }
    schemas["PaymentDetailsResponse"] = deepcopy(schemas["PaymentResponse"])
    paths = {}
    for path, name in (("/payments", "PaymentResponse"), ("/payments/details", "PaymentDetailsResponse")):
        media = {"schema": {"$ref": "#/components/schemas/" + name}}
        paths[path] = {"post": {"responses": {"200": {"content": {"application/json": media}}}}}
    return {"info": {"version": "72"}, "components": {"schemas": schemas}, "paths": paths}


class AdyenMonitor(unittest.TestCase):
    def test_v72_payments_response_and_common_data_reference(self):
        with patch.object(adyen, "FIELD", digest([{"type": "string"}])):
            adyen.check_fields(json.dumps(spec()))
            for path, change in [
                ("info", {"version": "73"}),
                ("paths./payments.post.responses", {"201": {}}),
                ("paths./payments.post.responses.200.content.application/json.schema", {"$ref": "#/other"}),
                ("paths./payments.post.responses.200.content.application/json",
                 {"example": {"additionalData": {"merchantAdviceCode": "03"}}}),
                ("paths./payments/details.post.responses.200.content.application/json",
                 {"examples": {"sample": {"value": {"additionalData": {"merchantAdviceCode": "21"}}}}}),
                ("components.schemas.PaymentDetailsResponse.properties.additionalData", {"x-anyOf": []}),
                ("components.schemas.PaymentResponse", {"allOf": []}),
                ("components.schemas.PaymentResponse.properties.additionalData", {"x-anyOf": []}),
                ("components.schemas.PaymentResponse.properties.additionalData", {"additionalProperties": False}),
                ("components.schemas.ResponseAdditionalDataCommon", {"$ref": "#/other"}),
                ("components.schemas.ResponseAdditionalDataCommon.properties.merchantAdviceCode", {"type": "integer"}),
                ("components.schemas.ResponseAdditionalDataCommon.properties.merchantAdviceCode", {"example": "21"}),
            ]:
                candidate = spec()
                target = candidate
                for part in path.split("."):
                    target = target[part]
                target.update(change)
                with self.subTest(change=change), self.assertRaises(ValueError):
                    adyen.check_fields(json.dumps(candidate))

    def test_labels_instruction_binding_and_scope_are_all_reviewed(self):
        text = """<h2>Mastercard Merchant Advice Codes</h2>
<p>Field <code>additionalData.merchantAdviceCode</code></p>
<table><thead><tr><th><strong>merchantAdviceCode</strong></th>
<th>Description</th><th>Recommended action</th></tr></thead>
<tbody>
<tr><td>03 : Stop</td><td>Issue</td><td>Do not<br>retry</td></tr>
<tr><td>21 : Cancel</td><td>Agreement</td><td>Do not retry</td></tr>
</tbody></table><h2>Another topic</h2><table></table>"""
        rows = [["03 : Stop", "Issue", "Do not retry"], ["21 : Cancel", "Agreement", "Do not retry"]]
        with patch.object(adyen, "ADVICE", digest(rows)), \
                patch.object(adyen, "BINDING", digest("Field additionalData.merchantAdviceCode")):
            adyen.check_advice(text)
            for before, after in [("Mastercard", "Other"), ("additionalData.", ""), ("03 :", "3 :"),
                                  ("21 :", "22 :"), ("Agreement", "Attempt"), ("Do not retry", "Retry"),
                                  ("Recommended action", "Comment"), ("</table>", "</table><pre>21</pre>"),
                                  ("</td>", ""), ("</tbody>", "<tr/></tbody>")]:
                with self.subTest(before=before), self.assertRaises(ValueError):
                    adyen.check_advice(text.replace(before, after, 1))
