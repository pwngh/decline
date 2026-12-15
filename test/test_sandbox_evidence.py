import io
import json
import sys

import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from catalog_format import catalog_entries
from unittest.mock import patch
from urllib.error import URLError

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import check_authorizenet_sandbox as sandbox


def response(case):
    return {
        case.response_field: None,
        "messages": {
            "resultCode": "Error",
            "message": [{"code": case.code, "text": "private gateway text"}],
        },
    }


def wire(payload):
    return io.BytesIO(json.dumps(payload).encode("utf-8-sig"))


class SandboxEvidenceTest(unittest.TestCase):
    def run_replay(self, args, replies):
        output = io.StringIO()
        with patch.object(sandbox, "urlopen", side_effect=replies) as post, redirect_stdout(output):
            status = sandbox.main(args)
        return status, output.getvalue(), post.call_args_list

    def test_replays_only_the_four_existing_read_only_cases(self):
        cases = sandbox.ALL_CASES
        operations = [case.operation for case in cases]
        self.assertEqual(operations, ["authenticateTestRequest", "getAUJobDetailsRequest",
                                      "ARBGetSubscriptionStatusRequest", "getMerchantDetailsRequest"])
        status, text, calls = self.run_replay(["--all", "--json"], [wire(response(case)) for case in cases])
        self.assertEqual(status, 0)
        self.assertNotIn("private gateway text", text)
        report = json.loads(text)
        self.assertEqual(len(calls), 4)
        self.assertEqual(len(report["cases"]), 4)
        entries = list(catalog_entries(json.loads(sandbox.CATALOG.read_text())))
        for case, result, call in zip(cases, report["cases"], calls):
            with self.subTest(operation=case.operation):
                req = call.args[0]
                self.assertEqual(req.full_url, sandbox.ENDPOINT)
                self.assertEqual(req.get_method(), "POST")
                self.assertEqual(json.loads(req.data), {case.operation: case.arguments})
                self.assertEqual(result["requestFixture"], json.loads(req.data))
                self.assertEqual(result["sandbox"], sandbox.SANDBOX)
                self.assertEqual(result["endpoint"], req.full_url)
                self.assertEqual(result["operation"], case.operation)
                self.assertEqual(result["expected"], {"field": sandbox.FIELD, "code": case.code,
                                 "resultCode": "Error", "responseField": case.response_field})
                self.assertEqual(result["status"], "verified")
                observed = datetime.fromisoformat(result["observedAt"])
                self.assertEqual(observed.utcoffset(), timezone.utc.utcoffset(None))
                self.assertLess(abs((datetime.now(timezone.utc) - observed).total_seconds()), 60)
                entry, = (r for r in entries if (r["processor"], r["api"], r["field"], r["code"]) ==
                          ("authorize.net", "json", sandbox.FIELD, case.code))
                self.assertEqual(result["historicalObservedOn"], entry.get("tested", {}).get("date"))

    def test_failed_checks_emit_only_scoped_evidence_and_keep_testing(self):
        third, fourth = sandbox.MERCHANT_AUTH
        conflict = response(third)
        conflict["messages"]["message"].append({"code": "leaked-response-code"})
        status, text, calls = self.run_replay(["--all", "--json"], [
            URLError("leaked-network-diagnostics"), io.BytesIO(b"leaked-invalid-json"),
            wire(conflict), wire(response(fourth)),
        ])
        self.assertEqual(len(calls), 4)
        self.assertEqual(status, 1)
        self.assertNotIn("leaked", text)
        cases = json.loads(text)["cases"]
        self.assertEqual([c["status"] for c in cases], ["unavailable", "changed", "changed", "verified"])
        self.assertEqual(["observedAt" in c for c in cases], [False, False, False, True])

    def test_matching_requires_the_operation_marker_and_exact_error_envelope(self):
        case = sandbox.ACCOUNT_UPDATER
        changed = response(case)
        del changed[case.response_field]
        for value in (changed, None, [], {"messages": []},
                      {case.response_field: 0, "messages": {"resultCode": "Ok", "message": [{"code": case.code}]}},
                      {case.response_field: 0, "messages": {"resultCode": "Error", "message": [None]}}):
            with self.subTest(value=value):
                self.assertFalse(sandbox.matches_response(case, value))

    def test_default_and_legacy_switches_keep_their_operations_and_success_text(self):
        for args, cases in (([], [sandbox.AUTHENTICATE]), (["--account-updater"], [sandbox.ACCOUNT_UPDATER]),
                            (["--merchant-auth"], sandbox.MERCHANT_AUTH)):
            with self.subTest(args=args):
                status, text, calls = self.run_replay(args, [wire(response(case)) for case in cases])
                self.assertEqual(status, 0)
                self.assertEqual(len(calls), len(cases))
                self.assertEqual(text.splitlines(), [
                    f"Verified {case.operation} returned messages.resultCode=Error and {sandbox.FIELD}={case.code}"
                    for case in cases
                ])

    def test_payments_send_the_merchant_credentials_and_report_none_of_them(self):
        secret = {"AUTHORIZENET_API_LOGIN_ID": "login-not-for-reports", "AUTHORIZENET_TRANSACTION_KEY": "key-not-for-reports"}
        replies = [wire({"transactionResponse": {"responseCode": case.code}, "messages": {"resultCode": "Ok"}})
                   for case in sandbox.PAYMENTS]
        with patch.dict(sandbox.os.environ, secret):
            status, text, calls = self.run_replay(["--payments", "--json"], replies)
        self.assertEqual(status, 0)
        self.assertNotIn("not-for-reports", text)
        approved, declined = json.loads(text)["cases"]
        self.assertEqual([approved["expected"], declined["expected"]], [
            {"field": "transactionResponse.responseCode", "code": "1"},
            {"field": "transactionResponse.responseCode", "code": "2"}])
        self.assertEqual([approved["status"], declined["status"]], ["verified", "verified"])
        for call, report in zip(calls, (approved, declined)):
            sent = json.loads(call.args[0].data)["createTransactionRequest"]
            self.assertEqual(list(sent), ["merchantAuthentication", "transactionRequest"])
            self.assertEqual(sent["merchantAuthentication"],
                             {"name": "login-not-for-reports", "transactionKey": "key-not-for-reports"})
            self.assertEqual(report["requestFixture"], {"createTransactionRequest": {"transactionRequest": sent["transactionRequest"]}})
        self.assertNotIn("billTo", json.loads(calls[0].args[0].data)["createTransactionRequest"]["transactionRequest"])
        self.assertEqual(json.loads(calls[1].args[0].data)["createTransactionRequest"]["transactionRequest"]["billTo"],
                         {"zip": "46282"})

    def test_payments_need_both_credentials_and_a_matching_response_code(self):
        with patch.dict(sandbox.os.environ, {"AUTHORIZENET_API_LOGIN_ID": "login"}, clear=True), \
                patch.object(sandbox, "urlopen") as post, self.assertRaises(SystemExit) as stopped:
            sandbox.main(["--payments"])
        self.assertEqual(stopped.exception.code, 2)
        post.assert_not_called()
        declined = sandbox.PAYMENTS[1]
        for value in ({"transactionResponse": {"responseCode": "1"}}, {"transactionResponse": None},
                      {"messages": {"resultCode": "Error"}}):
            with self.subTest(value=value):
                self.assertFalse(sandbox.matches_response(declined, value))

    def test_catalog_lookup_requires_one_full_tuple_and_compatible_sandbox_evidence(self):
        case = sandbox.AUTHENTICATE
        row = {"processor": "authorize.net", "api": "json", "field": sandbox.FIELD, "code": case.code}
        for rows in ([], [dict(row, field="other")], [row, row],
                     [dict(row, tested={"endpoint": "https://example.com", "sandbox": sandbox.SANDBOX})]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                sandbox.evidence(case, rows)
        self.assertIsNone(sandbox.evidence(case, [row])["historicalObservedOn"])


if __name__ == "__main__":
    unittest.main()
