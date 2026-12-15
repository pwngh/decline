"""Policy checks independent of the provider tables and generated client expectations."""

import json
import re
import subprocess
import unittest

from conformance import ROOT, client_commands, client_results
from catalog_format import catalog_entries


# Expectations reviewed against the publisher pages, not derived from the built rows.
# Each group gives processor, field, publisher and (code, reason, action, card status).
CASES = (
    ("braintree", "processorResponseCode",
     "https://developer.paypal.com/braintree/docs/reference/general/processor-responses/authorization-responses", (
         ("2007", "no_account", "contact_customer", "unknown"),
         ("2043", "call_issuer", "check_status_first", "unknown"),
     )),
    ("braintree", "merchantAdviceCode",
     "https://developer.paypal.com/braintree/docs/reference/general/merchant-responses/merchant-advice-codes", (
         ("03", "not_permitted", "stop", "unknown"),
         ("21", "payment_stopped", "stop_recurring", "unknown"),
     )),
    ("visa", "responseCode", "https://usa.visa.com/dam/VCOM/download/about-visa/visa-rules-public.pdf#page=548", (
        ("41", "lost_or_stolen", "stop", "retire"),
        ("43", "lost_or_stolen", "stop", "retire"),
        ("51", "insufficient_funds", "contact_customer", "unknown"),
    )),
    ("stripe", "error.decline_code", "https://docs.stripe.com/declines/codes", (
        ("lost_card", "lost_or_stolen", "ask_new_card", "retire"),
        ("stolen_card", "lost_or_stolen", "ask_new_card", "retire"),
    )),
    ("adyen", "refusalReasonCode", "https://docs.adyen.com/development-resources/refusal-reasons/", (
        ("26", "authorization_revoked", "stop_recurring", "unknown"),
        ("46", "gateway_rejected", "stop", "unknown"),
    )),
    ("authorize.net", "transactionResponse.responseCode",
     "https://developer.authorize.net/api/reference/features/credit-card-tutorial.html#Response_Code", (
         ("4", "held_for_review", "check_status_first", "unknown"),
     )),
    ("paypal", "status", "https://developer.paypal.com/api/orders/v2/definitions/order", (
        ("COMPLETED", "processing_complete", "check_status_first", "unknown"),
    )),
    ("nacha", "returnCode", "https://www.nacha.org/rules/differentiating-unauthorized-return-reasons", (
        ("R10", "unauthorized", "treat_as_dispute", "unknown"),
    )),
)


def words(quote):
    # Providers also publish identifiers such as do_not_try_again and FDSPendingReview.
    split = re.sub(r"([a-z])([A-Z])", r"\1 \2", quote)
    split = re.sub(r"([A-Z])([A-Z][a-z])", r"\1 \2", split)
    return re.sub("[^a-z0-9]+", " ", split.lower()).strip()


class PaymentSafety(unittest.TestCase):
    def test_publisher_cases(self):
        inputs, expected = [], []
        for processor, field, url, cases in CASES:
            for code, *result in cases:
                inputs.append(dict(processor=processor, field=field, code=code))
                expected.append((url, result))
        for language, command in client_commands("lookup").items():
            results = client_results(command, inputs, ROOT)
            self.assertEqual(len(results), len(inputs))
            for request, (url, want), result in zip(inputs, expected, results):
                with self.subTest(language=language, request=request, source=url):
                    self.assertEqual([result.get(k) for k in ("reason", "baseAction", "cardStatus")], want)
                    if request["processor"] == "braintree" and request["code"] == "2043":
                        # The publisher forbids a retry. The stored quote is just the code.
                        self.assertIn("prohibits another attempt on this transaction", result["processorText"])

    def test_secondary_stops_survive_an_unmapped_primary(self):
        stripe = {"processor": "stripe", "response": {"error": {
            "type": "card_error", "code": "card_declined", "decline_code": "private_future",
            "advice_code": "do_not_try_again",
        }}}
        checkout = {"processor": "checkout.com", "response": {
            "approved": False, "status": "Declined", "response_code": "99999",
            "processing": {"recommendation_code": "03", "partner_merchant_advice_code": "21"},
        }}
        for language, command in client_commands("decide").items():
            results = client_results(command, [stripe, checkout], ROOT)
            for decision, positions in zip(results, ([3], [2, 3]), strict=True):
                with self.subTest(language=language, positions=positions):
                    self.assertIsNone(decision["primaryDecision"])
                    self.assertEqual(decision["stops"],
                                     [{"signalIndex": i, "action": "stop"} for i in positions])

    def test_catalog_semantics(self):
        catalog = json.loads((ROOT / "data/catalog.json").read_bytes())
        for entry in catalog_entries(catalog):
            scope = tuple(entry[k] for k in ("processor", "api", "field", "code"))
            action, reason, card = (entry[k] for k in ("baseAction", "reason", "cardStatus"))
            with self.subTest(scope=scope):
                if entry.get("networkDeclineCategory") == 1:
                    self.assertIn(action, ("stop", "stop_recurring", "ask_new_card"))
                if entry.get("processorDeclineType") == "hard":
                    self.assertNotIn(action, ("no_action", "retry"))
                if reason in ("held_for_review", "timeout_or_unknown"):
                    self.assertEqual(action, "check_status_first")
                    self.assertEqual(card, "unknown")
                if reason == "authorization_revoked":
                    self.assertIn(action, ("stop", "stop_recurring"))
                if card == "retire":
                    self.assertIn(action, ("stop", "ask_new_card"))
                if reason == "lost_or_stolen":
                    self.assertIn(action, ("stop", "ask_new_card", "contact_customer"))
                    self.assertNotEqual(card, "reverify")
                if reason == "suspected_fraud":
                    self.assertIn(action, ("stop", "inspect_response", "check_status_first", "review_dispute"))
                    self.assertEqual(card, "unknown")
                if reason == "payment_stopped":
                    self.assertIn(action, ("stop", "stop_recurring", "contact_customer", "check_status_first"))
                for source in entry["sources"]:
                    text = words(source["quote"])
                    if re.search(r"\b(do not|must not|never|cannot) (retry|re attempt|reattempt|try again|resubmit)\b", text):
                        self.assertIn(action, ("stop", "stop_recurring"), text)
                    if re.search(r"\b(held for review|under review|pending review|on hold|in review)\b", text):
                        self.assertEqual(action, "check_status_first", text)
                        self.assertEqual(card, "unknown", text)
                    if re.search(r"\b(lost|stolen)\b", text):
                        self.assertIn(action, ("stop", "ask_new_card", "contact_customer"), text)
                        self.assertNotEqual(card, "reverify", text)
                    if re.search(r"\b(fraud|fraudulent)\b", text):
                        self.assertIn(action, ("stop", "inspect_response", "check_status_first", "review_dispute"), text)
                        self.assertEqual(card, "unknown", text)

    def test_unbound_payment_data_never_reaches_client_logs(self):
        private = "merchant-private-marker"
        request = {"processor": "stripe", "response": {
            "error": {"decline_code": "lost_card", "message": private}, "customer": private,
        }}
        for method in ("inspect", "decide"):
            for language, command in client_commands(method).items():
                with self.subTest(method=method, language=language):
                    run = subprocess.run(command, cwd=ROOT, input=json.dumps([request]), text=True,
                                         capture_output=True, timeout=15, check=True)
                    self.assertNotIn(private, run.stdout)
                    self.assertEqual(run.stderr, "")
