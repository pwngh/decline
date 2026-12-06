"""Exercise the published Python examples using the installed Decline wheel and real SDKs."""

import json
import sys
import unittest
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

import dwollav2
import httpx
import requests
from decline import decline, inspect, lookup
from plaid import AuthGetResponse, Plaid, PlaidError
from plaid.core.api_error import ApiError


class GuideExamples(HTMLParser):
    labels = {"Plaid · Python", "Dwolla · Python"}

    def __init__(self):
        super().__init__()
        self.label = None
        self.parts = None
        self.examples = {}

    def handle_data(self, text):
        if self.parts is not None:
            self.parts.append(text)
        elif text in self.labels:
            self.label = text

    def handle_starttag(self, tag, attrs):
        if tag == "pre" and self.label:
            self.parts = []

    def handle_endtag(self, tag):
        if tag == "pre" and self.parts is not None:
            if self.label in self.examples:
                raise ValueError(f"Duplicate example: {self.label}")
            self.examples[self.label] = compile("".join(self.parts), f"usage.html · {self.label}", "exec")
            self.label = self.parts = None


TRANSFER = "https://api-sandbox.dwolla.com/transfers/11111111-2222-3333-4444-555555555555"
FAILURE = TRANSFER + "/failure"


def dwolla_lookup(field, code):
    return lookup({"processor": "dwolla", "api": "ach-transfers", "field": field, "code": code})


class AchExamples(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        guide = GuideExamples()
        guide.feed((Path(__file__).resolve().parents[1] / "docs" / "usage.html").read_text(encoding="utf-8"))
        guide.close()
        if guide.examples.keys() != guide.labels:
            raise ValueError(f"Missing published examples: {guide.labels - guide.examples.keys()}")
        cls.examples = guide.examples

    def plaid(self, reply, *, capture_error=False):
        calls = []

        def route(request):
            calls.append((request.method, str(request.url)))
            if isinstance(reply, Exception):
                raise reply
            status, body = reply
            if isinstance(body, str):
                return httpx.Response(status, text=body)
            return httpx.Response(status, json=body)

        with httpx.Client(transport=httpx.MockTransport(route)) as http:
            client = Plaid(base_url="https://plaid.invalid", client_id="fixture", secret="fixture",
                           httpx_client=http, max_retries=0)
            scope = {"client": client, "access_token": "fixture"}
            try:
                if capture_error:
                    with self.assertRaises(ApiError) as caught:
                        client.auth.get(access_token="fixture")
                    return caught.exception
                exec(self.examples["Plaid · Python"], scope)
            finally:
                self.assertEqual(calls, [("POST", "https://plaid.invalid/auth/get")])
            return scope

    def test_plaid_sdk_inputs_match_the_decoded_code(self):
        for status, kind, code in ((400, "ITEM_ERROR", "ITEM_LOGIN_REQUIRED"),
                                   (503, "INSTITUTION_ERROR", "INSTITUTION_DOWN"),
                                   (418, "FUTURE_TYPE", "FUTURE_CODE"),
                                   (401, "ITEM_ERROR", 4), (400, "ITEM_ERROR", "")):
            with self.subTest(status=status, code=code):
                error = self.plaid((status, {"error_type": kind, "error_code": code,
                                             "request_id": "private-id", "error_message": "private text"}),
                                   capture_error=True)
                self.assertIsInstance(error.body, PlaidError)
                decoded = {"error_code": code}
                expected = lookup({"processor": "plaid", "field": "error_code", "code": code})
                self.assertEqual(decline.plaid.auth_error(decoded), expected)
                for source in (error, error.body):
                    self.assertEqual(decline.plaid.auth_error(source), expected)
                    self.assertEqual(decline.plaid.auth_error(source, field="error_code"), expected)
                    for operation in ({}, {"operation": "authError"}):
                        scope = {"processor": "plaid", **operation}
                        self.assertEqual(inspect({**scope, "response": source}),
                                         inspect({**scope, "response": decoded}))

    def test_plaid_native_input_requires_a_typed_error_body_and_type(self):
        class UnrelatedError(Exception):
            @property
            def body(self):
                raise AssertionError("The helper accessed an unrelated exception")

        class UnavailableProxy:
            @property
            def __class__(self):
                raise ValueError("The proxy target is unavailable")

        code = {"error_code": "ITEM_LOGIN_REQUIRED"}
        error = self.plaid((502, code), capture_error=True)
        for raw in (error, error.body, UnrelatedError(), UnavailableProxy(),
                    ApiError(body={**code, "error_type": "ITEM_ERROR"})):
            self.assertEqual(decline.plaid.auth_error(raw), {"error": "invalid_input"})
            self.assertEqual(inspect({"processor": "plaid", "response": raw}), {"error": "invalid_input"})

    def test_plaid_success_leaves_the_sdk_response_available(self):
        item = {"item_id": "fixture", "available_products": [], "billed_products": [], "products": [],
                "update_type": "background"}
        numbers = {"ach": [], "eft": [], "international": [], "bacs": []}
        scope = self.plaid((200, {"accounts": [], "numbers": numbers, "item": item, "request_id": "fixture"}))
        self.assertIsInstance(scope["response"], AuthGetResponse)
        self.assertNotIn("failure", scope)

    def test_plaid_auth_errors(self):
        for code, reason in (("ITEM_LOGIN_REQUIRED", "authentication_required"), ("FUTURE_ERROR", "unknown")):
            with self.subTest(code=code):
                result = self.plaid((400, {"error_type": "ITEM_ERROR", "error_code": code}))["failure"]
                self.assertEqual(result["reason"], reason)
                self.assertEqual(result, lookup({"processor": "plaid", "api": "auth-get-2020-09-14",
                                                 "field": "error_code", "code": code}))

    def test_plaid_malformed_and_proxy_responses_propagate(self):
        for body in ("bad gateway", {"error_code": "ITEM_LOGIN_REQUIRED"},
                     {"error_type": " ", "error_code": "ITEM_LOGIN_REQUIRED"},
                     {"error_type": "ITEM_ERROR", "error_code": []}):
            with self.subTest(body=body):
                with self.assertRaises(ApiError) as caught:
                    self.plaid((502, body))
                self.assertEqual(caught.exception.status_code, 502)

    def test_plaid_connection_error_propagates(self):
        error = httpx.ConnectError("connection unavailable")
        with self.assertRaises(httpx.ConnectError) as caught:
            self.plaid(error)
        self.assertIs(caught.exception, error)

    def dwolla(self, replies):
        calls = []
        client = dwollav2.Client(key="fixture", secret="fixture", environment="sandbox")
        token = client.Token(access_token="fixture")

        def send(adapter, request, **kwargs):
            self.assertEqual(request.method, "GET")
            url, status, body = replies[len(calls)]
            self.assertEqual(request.url, url)
            calls.append(url)
            response = requests.Response()
            response.status_code = status
            response._content = json.dumps(body).encode()
            response.headers["Content-Type"] = "application/vnd.dwolla.v1.hal+json"
            response.url = url
            response.request = request
            return response

        scope = {"app_token": token, "transfer_url": TRANSFER}
        try:
            with patch.object(requests.adapters.HTTPAdapter, "send", send):
                exec(self.examples["Dwolla · Python"], scope)
        finally:
            self.assertEqual(calls, [url for url, _, _ in replies])
        return scope["state"], scope["failure"]

    def test_dwolla_linked_failure(self):
        transfer = {"status": "failed", "_links": {"failure": {"href": FAILURE}}}
        for code, reason in (("R01", "insufficient_funds"), ("R24", "unknown")):
            with self.subTest(code=code):
                state, failure = self.dwolla([(TRANSFER, 200, transfer), (FAILURE, 200, {"code": code})])
                self.assertEqual(state, dwolla_lookup("status", "failed"))
                self.assertEqual(failure["reason"], reason)
                self.assertEqual(failure, dwolla_lookup("code", code))

    def test_dwolla_transfer_without_a_failure_read(self):
        for status in ("pending", "processed", "cancelled", "failed"):
            with self.subTest(status=status):
                links = {} if status == "failed" else {"failure": {"href": FAILURE}}
                state, failure = self.dwolla([(TRANSFER, 200, {"status": status, "_links": links})])
                self.assertEqual(state, dwolla_lookup("status", status))
                self.assertIsNone(failure)

    def test_dwolla_sdk_error_propagates_at_either_read(self):
        transfer = {"status": "failed", "_links": {"failure": {"href": FAILURE}}}
        for url in (TRANSFER, FAILURE):
            for status, code, expected in ((403, "Forbidden", dwollav2.ForbiddenError),
                                           (404, "NotFound", dwollav2.NotFoundError)):
                with self.subTest(url=url, status=status):
                    replies = [(TRANSFER, 200, transfer)] if url == FAILURE else []
                    with self.assertRaises(expected) as caught:
                        self.dwolla(replies + [(url, status, {"code": code, "message": "fixture"})])
                    self.assertEqual((caught.exception.status, caught.exception.body["code"]), (status, code))


def forbid_network(event, args):
    if event in {"socket.connect", "socket.getaddrinfo"}:
        raise AssertionError(f"Unexpected network access: {event}")


if __name__ == "__main__":
    sys.addaudithook(forbid_network)
    unittest.main()
