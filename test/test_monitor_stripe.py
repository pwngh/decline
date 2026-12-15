"""Exercise Stripe's live source monitors with small, offline publisher-shaped inputs."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from advice_sources import digest
import monitor_stripe as stripe


def spec():
    def ref(name):
        return {"$ref": "#/components/schemas/" + name}

    def schema(**fields):
        return {"type": "object", "properties": fields}

    responses = {status: {"content": {"application/json": {"schema": ref(name)}}}
                 for status, name in (("200", "payment_intent"), ("default", "error"))}
    schemas = {
        "error": {**schema(error=ref("api_errors")), "required": ["error"]},
        "api_errors": {**schema(advice_code={"type": "string"}, decline_code={"type": "string"}), "required": ["type"]},
        "payment_intent": {
            **schema(object={"type": "string", "enum": ["payment_intent"]},
                     last_payment_error={"anyOf": [ref("api_errors")], "nullable": True}),
            "required": ["object"],
        },
        "charge": schema(outcome={"anyOf": [ref("charge_outcome")], "nullable": True}),
        "charge_outcome": schema(advice_code={"enum": sorted(stripe.CODES)}),
    }
    paths = {
        "/v1/payment_intents": {"post": {"responses": responses}},
        "/v1/payment_intents/{intent}": {"get": {"responses": deepcopy(responses)}},
        "/v1/payment_intents/{intent}/confirm": {"post": {"responses": deepcopy(responses)}},
    }
    return {"openapi": "3.0.0", "paths": paths, "components": {"schemas": schemas}}


class StripeMonitor(unittest.TestCase):
    def test_fields_follow_both_response_paths_and_the_outcome_enum(self):
        expected = [{"$ref": "#/components/schemas/api_errors"}, {"type": "string"},
                    {"enum": sorted(stripe.CODES)}, {"type": "string"}]
        with patch.object(stripe, "FIELDS", digest(expected)):
            stripe.check_fields(json.dumps({**spec(), "info": {"description": "Unrelated"}}))
            for path, change in [
                ("paths./v1/payment_intents.post", {"$ref": "#/other"}),
                ("paths./v1/payment_intents.post.responses.200.content.application/json.schema", {"$ref": "#/other"}),
                ("paths./v1/payment_intents.post.responses.default", {"$ref": "#/other"}),
                ("paths./v1/payment_intents/{intent}.get.responses.200.content.application/json.schema", {"$ref": "#/other"}),
                ("paths./v1/payment_intents/{intent}/confirm.post.responses.default.content.application/json.schema",
                 {"$ref": "#/other"}),
                ("components.schemas.payment_intent", {"required": []}),
                ("components.schemas.payment_intent.properties.object", {"enum": ["other"]}),
                ("components.schemas.error.properties.error", {"$ref": "#/other"}),
                ("components.schemas.payment_intent.properties.last_payment_error", {"anyOf": []}),
                ("components.schemas.charge.properties.outcome", {"nullable": False}),
                ("components.schemas.charge_outcome.properties.advice_code", {"enum": ["other"]}),
                ("components.schemas.api_errors.properties.advice_code", {"type": "integer"}),
                ("components.schemas.api_errors.properties.decline_code", {"description": "Changed"}),
            ]:
                candidate = spec()
                target = candidate
                for part in path.split("."):
                    target = target[part]
                target.update(change)
                with self.subTest(path=path), self.assertRaises(ValueError):
                    stripe.check_fields(json.dumps(candidate))

    def test_advice_checks_the_extra_cell_and_rejects_displaced_rows(self):
        heading = "## Declined card retries"
        rows = sorted([[f"`{row['code']}`", "Meaning " + row["sources"][0]["quote"], "Instruction"]
                       for row in stripe.advice_entries()])
        body = "\n".join("| " + " | ".join(row) + " |" for row in reversed(rows))
        text = f"{heading} \n\n| Advice code | Next steps |\n| --- | --- |\n{body}\n## Other"
        with patch.object(stripe, "ADVICE", digest(rows)):
            stripe.check_advice(text)
            for old, new in (("Instruction", "Reverse"), ("Meaning", "Other"), ("Next steps", "History"),
                             ("try_again_later", "retry"), ("Instruction |", "Instruction"),
                             ("Instruction |", "Instruction |\nInterruption"), ("## Other", heading)):
                with self.subTest(new=new), self.assertRaises(ValueError):
                    stripe.check_advice(text.replace(old, new, 1))

    def test_declines_keep_deprecation_markers_and_repeated_local_codes(self):
        text = """## Card decline codes
| Decline code | Description | Next steps |
| --- | --- | --- |
| (Deprecated)`a` | Reason | Action |
## Local payment method decline codes
| Decline code | Charge outcome reason | Seller message | API error message |
| --- | --- | --- | --- |
| `b` | first | seller | message |
| `b` | second | seller | message |
"""
        card = [["(Deprecated)`a`", "Reason", "Action"]]
        local = [["`b`", reason, "seller", "message"] for reason in ("first", "second")]
        scope = {"exact": {"a": {}, "b": {}}}
        catalog = {"entriesByScope": {"stripe|v1|error.decline_code": scope}}
        with patch.object(stripe, "CARD", digest(card)), patch.object(stripe, "LOCAL", digest(local)), \
                patch.object(Path, "read_bytes") as source:
            source.return_value = json.dumps(catalog).encode()
            stripe.check_declines(text)
            for old in ("(Deprecated)", "Reason", "Action", "first", "second", "seller", "message"):
                with self.subTest(removed=old), self.assertRaises(ValueError):
                    stripe.check_declines(text.replace(old, "", 1))
            del scope["exact"]["b"]
            source.return_value = json.dumps(catalog).encode()
            with self.assertRaisesRegex(ValueError, "inventory"):
                stripe.check_declines(text)
