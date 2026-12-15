"""Keep the Worldpay source check focused on the two v7 authorization responses."""
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_worldpay as worldpay


def specification():
    schemas = {
        "advice": {"properties": {"code": {"description": "Mastercard or Maestro"}}},
        "riskFactors": {"items": {"properties": {"risk": {"enum": ["notChecked"]}}}},
        "request": {"type": "object"},
    }
    examples = {
        "Successful payment authorization": {"value": {"outcome": "authorized"}},
        "Refused payment authorization": {"value": {"outcome": "refused"}},
        "Successful payment authorization (requestAutoSettlement enabled)": {"value": {"outcome": "Sent for Settlement"}},
        "Successful payment authorization for a partial amount": {"value": {
            "outcome": "authorized", "amounts": {"partialAuthorization": True, "totalAuthorized": 1, "requested": 2}}},
    }
    paths = {}
    for endpoint, operation, suffix, _ in worldpay.OPERATIONS:
        mapping = {key: worldpay.REF + name + suffix for key, name in worldpay.OUTCOMES.items()}
        for name in worldpay.OUTCOMES.values():
            schemas[name + suffix] = {"required": ["outcome"], "properties": {
                "outcome": {"type": "string"}, "riskFactors": {"$ref": worldpay.REF + "riskFactors"}}}
        schemas[worldpay.OUTCOMES["refused"] + suffix]["properties"]["advice"] = {"$ref": worldpay.REF + "advice"}
        schema = {"discriminator": {"propertyName": "outcome", "mapping": mapping},
                  "oneOf": [{"$ref": ref} for ref in mapping.values()]}
        response = {"content": {worldpay.MEDIA: {"schema": schema, "examples": examples}}}
        paths["/cardPayments/" + endpoint] = {"post": {
            "operationId": operation, "requestBody": {"$ref": worldpay.REF + "request"}, "responses": {"201": response}}}
    return {"openapi": "3.0.1", "info": {"title": "Card Payments", "version": "7"},
            "paths": paths, "components": {"schemas": schemas}}


class WorldpaySource(unittest.TestCase):
    def check(self, spec):
        with patch.object(worldpay, "RESPONSE_SHA", worldpay.response_digest(specification())), \
                patch.object(worldpay, "read_source", return_value=json.dumps(spec, sort_keys=True).encode()):
            worldpay.authorization_responses(None)

    def test_description_request_and_other_responses_can_change(self):
        spec = specification()
        spec["info"]["description"] = "New introduction"
        spec["components"]["schemas"]["request"]["type"] = "string"
        for path in spec["paths"].values():
            path["post"]["responses"]["400"] = {"description": "Invalid request"}
        self.check(spec)

    def test_both_201_definitions_are_pinned(self):
        for endpoint, *_ in worldpay.OPERATIONS:
            with self.subTest(endpoint=endpoint), self.assertRaisesRegex(ValueError, "RESPONSE_SHA"):
                spec = specification()
                spec["paths"]["/cardPayments/" + endpoint]["post"]["responses"]["201"]["description"] = "Changed"
                self.check(spec)

    def test_mapping_only_reference_is_pinned(self):
        spec = specification()
        schemas = spec["components"]["schemas"]
        schemas["advice"]["discriminator"] = {
            "propertyName": "scheme", "mapping": {"mastercard": worldpay.REF + "cardAdvice"}}
        schemas["cardAdvice"] = {"required": ["code"]}
        reviewed = worldpay.response_digest(spec)
        schemas["cardAdvice"]["required"].append("scheme")
        self.assertNotEqual(reviewed, worldpay.response_digest(spec))

    def test_transitive_schemas_are_pinned(self):
        spec = specification()
        spec["components"]["schemas"]["advice"]["properties"]["code"]["description"] = "Different card schemes"
        with self.assertRaisesRegex(ValueError, "RESPONSE_SHA"):
            self.check(spec)
        spec = specification()
        spec["components"]["schemas"]["riskFactors"]["items"]["properties"]["risk"]["enum"].append("newRisk")
        with self.assertRaisesRegex(ValueError, "RESPONSE_SHA"):
            self.check(spec)


if __name__ == "__main__":
    unittest.main()
