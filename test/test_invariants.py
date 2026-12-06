"""Properties of the public Python client over catalog rows and generated fixtures."""

from copy import deepcopy
from itertools import product
import json
from pathlib import Path
import random
import sys
import unittest
from urllib.parse import urlencode

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "clients/python"))
from decline import decide, inspect, lookup

CATALOG = json.loads((ROOT / "data/catalog.json").read_bytes())
STRIPE = {"processor": "stripe", "operation": "error"}
STRIPE_LOOKUP = {"processor": "stripe", "api": "v1", "field": "error.decline_code", "code": "stolen_card"}


def wire(value):
    return json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def stripe(error):
    return {**STRIPE, "response": {"error": error}}


def privacy_values():
    rng = random.Random(0xDEC116)
    alphabet = "Aa1@%+/\\éβ漢😀\u2028\x00"
    for length in range(128):
        text = "".join(rng.choices(alphabet, k=length))
        yield {
            "customer_name": f"Test {text}",
            "pan": f"400000{rng.randrange(10**10):010d}",
            "email": f"{text}@example.invalid",
            "token": f"tok_{text}",
        }


class InvariantsTest(unittest.TestCase):
    def test_retirement_is_monotone_under_secondary_signals(self):
        cases = (
            (STRIPE, "v1", "error.decline_code", ("error.code", "error.type"), ("future_gateway_code", "future_gateway_type"),
             lambda code, extra: {"error": {"decline_code": code, **{
                 field.removeprefix("error."): value for field, value in extra.items()
             }}}),
            ({"processor": "braintree", "operation": "transaction"}, "node", "processorResponseCode",
             ("merchantAdviceCode", "cvvResponseCode"), ("99", "Z"),
             lambda code, extra: {"status": "processor_declined", "processorResponseCode": code, **extra}),
            ({"processor": "nmi", "operation": "payment"}, "direct-post", "response_code",
             ("avsresponse", "cvvresponse"), ("9", "Z"), lambda code, extra: urlencode({"response_code": code, **extra})),
        )
        for request, api, field, secondary_fields, unknown, payload in cases:
            scopes = CATALOG["entriesByScope"]
            prefix = f'{request["processor"]}|{api}|'
            rows = scopes[prefix + field]["exact"]
            groups = []
            for name, code in zip(secondary_fields, unknown):
                self.assertEqual(lookup({"processor": request["processor"], "api": api, "field": name,
                                         "code": code})["reason"], "unknown")
                groups.append((None, *scopes[prefix + name]["exact"], code))
            for code, row in rows.items():
                if row["cardStatus"] != "retire":
                    continue
                baseline = decide({**request, "response": payload(code, {})})["primaryDecision"]
                self.assertEqual(baseline["cardStatus"], "retire")
                for secondary in product(*groups):
                    with self.subTest(processor=request["processor"], code=code, secondary=secondary):
                        extra = {key: value for key, value in zip(secondary_fields, secondary) if value is not None}
                        result = decide({**request, "response": payload(code, extra)})
                        self.assertEqual(result["primaryDecision"], baseline)
                        self.assertNotIn(result["primaryDecision"]["action"], ("retry", "no_action"))

    def test_unmapped_repeated_errors_never_authorize_retry_or_no_action(self):
        request = {"processor": "square", "operation": "error"}
        retire = {"code": "CARD_EXPIRED"}
        baseline = decide({**request, "response": {"errors": [retire]}})["primaryDecision"]
        self.assertEqual(baseline["cardStatus"], "retire")
        for ordinal in range(64):
            missing = {"code": f"UNMAPPED_{ordinal}"}
            for errors in ([retire, missing], [missing, retire]):
                result = decide({**request, "response": {"errors": errors}})
                self.assertTrue(any(signal["result"].get("cardStatus") == "retire"
                                    for signal in result["report"]["signals"]))
                self.assertNotIn((result["primaryDecision"] or {}).get("action"), ("retry", "no_action"))

    def test_unbound_private_data_is_byte_invariant(self):
        baseline = stripe({"decline_code": "stolen_card", "code": "card_declined"})
        inspected, decision = wire(inspect(baseline)), wire(decide(baseline))
        looked_up = wire(lookup(STRIPE_LOOKUP))
        for private in privacy_values():
            noisy = stripe({**baseline["response"]["error"], **private, "metadata": private})
            noisy["response"]["customer"] = private
            for response in (noisy["response"], wire(noisy["response"]).decode("utf-8")):
                request = {**STRIPE, "response": response}
                result = inspect(request)
                self.assertEqual(wire(result), inspected)
                self.assertEqual(wire(decide(request)), decision)
                field = {key: result["primary"][key] for key in STRIPE_LOOKUP}
                self.assertEqual(wire(lookup(field)), looked_up)
            # The exact-field entry points reject unknown parameters uniformly.
            self.assertEqual(wire(lookup({**STRIPE_LOOKUP, **private})), b'{"error":"invalid_input"}')
            self.assertEqual(wire(decide({**STRIPE_LOOKUP, **private})),
                             b'{"error":"invalid_input","issue":"invalid_parameters"}')

    def test_referential_transparency_for_catalog_retire_rows_and_response_results(self):
        for scope in CATALOG["entriesByScope"].values():
            for entry in (*scope["exact"].values(), *scope["ranges"]):
                if entry["cardStatus"] != "retire":
                    continue
                field = {key: entry[key] for key in STRIPE_LOOKUP}
                self.assertEqual(lookup(field)["cardStatus"], "retire")
                for operation in (lookup, decide):
                    first = operation(field)
                    reference = wire(first)
                    first["sources"][0].clear()
                    self.assertEqual(wire(operation(deepcopy(field))), reference)
        request = stripe({"decline_code": "stolen_card"})
        original = wire(request)
        for operation in (inspect, decide):
            first = operation(request)
            reference = wire(first)
            report = first.get("report", first)
            report["primary"]["sources"][0].clear()
            report["signals"].clear()
            self.assertEqual(wire(operation(deepcopy(request))), reference)
            self.assertEqual(wire(request), original)

    def test_invalid_values_return_only_the_public_error_shape(self):
        for value in (None, 0, 1.2, True, [], [None], "Traceback: /private/input.py", {"path": "/tmp/x"}):
            self.assertEqual(wire(lookup({**STRIPE_LOOKUP, "code": value})), b'{"error":"invalid_input"}')
            issue = "invalid_lookup" if isinstance(value, str) else "invalid_parameters"
            self.assertEqual(wire(decide({**STRIPE_LOOKUP, "code": value})),
                             wire({"error": "invalid_input", "issue": issue}))
            request = {**STRIPE, "response": wire([value]).decode("utf-8")}
            self.assertEqual(wire(inspect(request)), b'{"error":"invalid_input"}')
            self.assertEqual(wire(decide(request)), b'{"error":"invalid_input"}')
