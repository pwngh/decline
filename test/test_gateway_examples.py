"""Run the example entry points locally, including the PHP transport fixtures."""
from datetime import date, timedelta
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "examples/python"), str(ROOT / "clients/python")]
import dwolla_gateway
import nacha_ach
import plaid_auth


class GatewayExamples(unittest.TestCase):
    def test_php(self):
        subprocess.run(["php", str(ROOT / "test/gateway-php.php")], check=True)

    def test_plaid(self):
        def auth(status, raw):
            return plaid_auth.auth_get("demo", "secret", "token", transport=lambda request: (status, raw))
        self.assertTrue(auth(200, b'{"accounts":[],"numbers":{}}').ok)
        self.assertFalse(auth(400, b'{"accounts":[],"numbers":{}}').ok)
        self.assertEqual(auth(400, b'{"error_code":"ITEM_LOGIN_REQUIRED"}').reason, "authentication_required")
        self.assertEqual(auth(200, b'{"accounts":[],"accounts":[],"numbers":{}}').outcome, "malformed")
        self.assertFalse(auth(200, b'[]').ok)
        self.assertEqual(plaid_auth.webhook({"webhook_type":"ITEM","webhook_code":"ERROR",
            "error":{"error_code":"INVALID_ACCESS_TOKEN"}}).reason, "invalid_request")

    def test_dwolla(self):
        txn = "00000000-0000-0000-0000-000000000001"
        def transfer(status, raw, **params):
            return dwolla_gateway.transfer("test", transport=lambda request: (status, raw), **params)
        self.assertTrue(transfer(201, b"", payload={}).ok)
        self.assertEqual(transfer(200, b'{"status":"cancelled"}', transfer_id=txn).reason, "payment_canceled")
        self.assertEqual(transfer(200, b'{"code":"R01"}', transfer_id=txn, failure=True).reason, "insufficient_funds")
        self.assertIsNone(transfer(200, b'{"code":"R24"}', transfer_id=txn, failure=True).reason)
        self.assertFalse(transfer(502, b"<html>", transfer_id=txn).ok)

    def test_plaid_item_error_matches_across_http_and_webhook(self):
        body = {"error_type": "ITEM_ERROR", "error_code": "ITEM_LOGIN_REQUIRED"}
        response = plaid_auth.auth_get("demo", "secret", "token", transport=lambda _: (
            400, b'{"error_type":"ITEM_ERROR","error_code":"ITEM_LOGIN_REQUIRED"}'))
        event = {"webhook_type": "ITEM", "webhook_code": "ERROR"}
        self.assertEqual(response, plaid_auth.webhook({**event, "error": body}))
        self.assertEqual(response.outcome, "matched")
        self.assertTrue(response.reconnect_required)
        self.assertFalse(response.ok)
        for malformed in [None, [], '{"error_code":"ITEM_LOGIN_REQUIRED"}']:
            self.assertEqual(plaid_auth.webhook({**event, "error": malformed}), plaid_auth.GatewayResult())
        self.assertEqual(plaid_auth.normalized({"error_code": "FUTURE"}, "authError", 400).outcome, "http_error")

    def test_plaid_auth_webhooks_use_the_catalog(self):
        def auth(code, **members):
            return plaid_auth.webhook({"webhook_type": "AUTH", "webhook_code": code, **members})
        verified = auth("AUTOMATICALLY_VERIFIED")
        self.assertEqual((verified.reason, verified.outcome, verified.ok), ("processing_complete", "matched", False))
        failed = auth("SMS_MICRODEPOSITS_VERIFICATION", status="VERIFICATION_FAILED")
        self.assertEqual((failed.reason, failed.next_step), ("verification_failed", "contact_customer"))
        self.assertEqual(auth("FUTURE_CODE").outcome, "unresolved")
        # Another product's webhook with the same code is not an Auth update.
        other = plaid_auth.webhook({"webhook_type": "TRANSACTIONS", "webhook_code": "DEFAULT_UPDATE"})
        self.assertEqual(other, plaid_auth.GatewayResult())

    def test_dwolla_transfer_state_and_request_errors_are_distinct(self):
        txn = "00000000-0000-0000-0000-000000000001"
        def read(status, body, **kwargs):
            return dwolla_gateway.transfer("demo", transport=lambda _: (status, body), **kwargs)
        for state in ("processed", "pending", "failed", "cancelled"):
            result = read(200, ('{"status":"%s"}' % state).encode(), transfer_id=txn)
            self.assertEqual(result.outcome, "matched")
            self.assertIs(result.ok, state == "processed")
        self.assertFalse(read(400, b'{"status":"processed"}', transfer_id=txn).ok)
        self.assertFalse(read(400, b'{"status":"processed"}', payload={}).ok)
        for params in ({"payload": {}}, {"transfer_id": txn, "failure": True}):
            result = read(400, b'{"code":"ValidationError","_embedded":{"errors":[{"code":"InsufficientFunds"}]}}', **params)
            self.assertFalse(result.ok)
            self.assertEqual(result.outcome, "http_error")
            self.assertEqual(result.api_error_codes, ("ValidationError", "InsufficientFunds"))
            self.assertIsNone(result.reason)

    def test_nacha(self):
        start = date(2026, 1, 1)
        for code, sec, days, attempts, valid in [
            ("R01","WEB",180,1,True), ("R09","PPD",0,0,True), ("R24","WEB",1,0,False),
            ("R01","WEB",181,0,False), ("R01","WEB",-1,0,False), ("R01","WEB",1,2,False),
            ("R01","INVALID",1,0,False),
        ]:
            context = nacha_ach.ReviewContext(sec, start, start + timedelta(days=days), attempts, True)
            result = nacha_ach.return_entry(("799"+code).ljust(94), context)
            self.assertEqual(result["result"]["code"], code)
            self.assertIs(result["review_reinitiation"], valid)
