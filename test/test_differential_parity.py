"""Compare JSON results from the three offline clients and the HTTP API."""

from contextlib import closing
from http.client import HTTPConnection
import json
import random
import subprocess
import unittest

from conformance import ROOT, client_commands, local_api
from http_fixture import http_expected

SEED = 0xDEC11E
SAFE_INTEGER = 2**53 - 1
CODES = (
    "0", "03", "004", "4", "00000", "R01", "51", "CARD_DECLINED",
    "insufficient_funds", "expired_card", "UNKNOWN_CODE", "", "\x00", "4\x00",
    "4\n", "4\t", "\x1f", "４", "α", "x" * 129, None, True, False,
    0, 4, -1, SAFE_INTEGER - 1, SAFE_INTEGER, SAFE_INTEGER + 1,
    SAFE_INTEGER + 2, 2**64, 4.5, [], [[]], {"extra": "4"},
)
METHOD_PATHS = {
    "decide": "/v1/decide",
    "inspect": "/v1/inspect",
    "detectAndInspect": "/v1/inspect/detect",
    "inspectBatch": "/v1/inspect/batch",
}


def canonical(value):
    """Use identical JSON key order, escaping and separators across serializers."""
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False,
                      allow_nan=False).encode("utf-8")


def request(processor, operation, response):
    return {"processor": processor, "operation": operation, "response": response}


def cases():
    rng = random.Random(SEED)
    auth = lambda value: {"transactionResponse": {"responseCode": value}}
    stripe = lambda value: {"error": {"decline_code": value, "code": "card_declined"}}
    malformed = [None, [], [[]], True, "text", {"processor": {}}, {"response": {}}]
    grouped = {method: [] for method in METHOD_PATHS if method != "decide"}

    for value in CODES:
        held = auth(value)
        error = stripe(value)
        grouped["inspect"].extend((
            request("authorize.net", "transaction", held),
            request("iso8583", "response1987", {"fields": {"39": value}}),
            request("square", "error", {"errors": [{"code": value}, {"code": "CARD_EXPIRED"}]}),
        ))
        grouped["detectAndInspect"].extend((held, error, {**held, **error}))
        grouped["inspectBatch"].append([
            request("authorize.net", "transaction", held),
            rng.choice(malformed),
            request("stripe", "error", error),
        ])

    error = {"last_payment_error": {"decline_code": "lost_card"}}
    intent = {"object": "payment_intent", **error}
    event = {"type": "payment_intent.payment_failed", "data": {"object": intent}}
    hook = {"webhook_type": "AUTH", "webhook_code": "AUTOMATICALLY_VERIFIED"}
    grouped["detectAndInspect"].extend((error, intent, event, {"object": "event", **event}, hook,
                                       {**intent, **hook}, {**error, **hook}))
    grouped["detectAndInspect"].extend((
        {"object": "payment_intent", "last_payment_error": {}},
        {**intent, "item": {"error": {"message": "metadata"}}},
        {**intent, "item": {"error": {"error_code": "FUTURE_CODE"}}},
        {"item": {"error": {"error_code": "FUTURE_CODE"}}},
        {"object": "payment_intent", "last_payment_error": {"decline_code": 4}},
    ))
    default = {"processor": "plaid", "response": hook}
    plaid = [default, {**default, "response": json.dumps(hook)}, request("plaid", "authWebhook", hook)]
    grouped["inspect"].extend(plaid)
    grouped["inspectBatch"].append(plaid)

    card = {"type": "card", "card": {"brand": "visa"}}
    failure = "https://api.dwolla.com/transfers/synthetic-id/failure"
    for value in CODES:
        charges = [{"object": "charge", "status": "failed", "failure_code": code, "payment_method_details": card,
                    "outcome": {"type": "issuer_declined", "reason": reason, "advice_code": "do_not_try_again"}}
                   for reason, code in ((value, "card_declined"), ("insufficient_funds", value))]
        resources = [
            *(request("stripe", "error", charge) for charge in charges),
            *(request("stripe", "error", {"object": "event", "type": "charge.failed", "data": {"object": charge}})
              for charge in charges),
            request("dwolla", "failure", {"_links": {"self": {"href": failure}}, "code": value,
                                          "description": "Insufficient Funds"}),
            request("nacha", "returnEntry", {"id": "", "typeCode": "99", "returnCode": value,
                                             "originalTrace": "091000010000001", "traceNumber": "091000019999999"}),
        ]
        grouped["inspect"].extend(resources)
        grouped["detectAndInspect"].extend(item["response"] for item in resources)
        grouped["inspectBatch"].append(resources)

    for _ in range(450):
        first, second = rng.choices(CODES, k=2)
        held = auth(first)
        error = stripe(second)
        structures = (
            request("authorize.net", "transaction", {"transactionResponse": {
                "responseCode": first, "errors": [{"errorCode": second}, {"errorCode": "27"}],
                "avsResultCode": rng.choice(("A", "Y", "N", None)),
            }}),
            request("square", "error", {"errors": [
                {"category": "PAYMENT_METHOD_ERROR", "code": first},
                {"code": second}, *rng.choice(([], [[]], [{"code": "CARD_DECLINED"}])),
            ]}),
            request("paypal", "order", {"status": first, "purchase_units": [
                {"payments": {"captures": [{"status": second, "processor_response": {"response_code": "0500"}}]}},
            ]}),
            request("stripe", "error", error),
            request("authorize.net", "getTransactionDetails", {"transaction": {"transactionStatus": first}}),
            request("nmi", "payment", "response=" + rng.choice(("1", "2", "3", "03")) + "&response_code=200"),
        )
        selected = rng.choice(structures)
        operation = rng.choice(tuple(grouped))
        if operation == "inspect":
            grouped[operation].append(selected)
        elif operation == "detectAndInspect":
            grouped[operation].append(rng.choice((held, error, {**held, **error}, selected["response"], second)))
        else:
            grouped[operation].append([selected, rng.choice(malformed), rng.choice(structures)])
    grouped["inspectBatch"].extend(([], [None] * 1000, [None] * 1001, *malformed))
    for key in ("__proto__", "constructor", "prototype"):
        polluted = {**auth("4"), "metadata": {key: {"responseCode": "2"}}}
        grouped["detectAndInspect"].append(polluted)
        grouped["inspectBatch"].append([request("authorize.net", "transaction", polluted)])
    grouped["decide"] = grouped["inspect"]
    return grouped


def native_js_result(operation, payloads):
    # Return each result as a JSON string so the HTTP response can be checked verbatim.
    script = (
        f"import {{{operation}}} from '@pwngh/decline';"
        "import {readFileSync} from 'node:fs';"
        "const inputs = JSON.parse(readFileSync(0, 'utf8'));"
        f"console.log(JSON.stringify(inputs.map(input => JSON.stringify({operation}(input)))));"
    )
    return offline_result(["node", "--input-type=module", "-e", script], payloads)


def offline_result(command, payloads):
    completed = subprocess.run(command, cwd=ROOT, input=canonical(payloads), capture_output=True,
                               check=True, timeout=30)
    return json.loads(completed.stdout)


class DifferentialParity(unittest.TestCase):
    def test_offline_parity_and_http_privacy(self):
        inputs = cases()
        self.assertGreaterEqual(sum(map(len, inputs.values())), 500)
        with local_api() as port, closing(HTTPConnection("127.0.0.1", port, timeout=5)) as http:
            for operation, payloads in inputs.items():
                commands = client_commands(operation)
                engines = ("Python", "PHP objects")
                native = native_js_result(operation, payloads)
                self.assertEqual(len(native), len(payloads), "JavaScript")
                results = {engine: offline_result(commands[engine], payloads) for engine in engines}
                for engine, output in results.items():
                    self.assertEqual(len(output), len(payloads), engine)
                for index, payload in enumerate(payloads):
                    with self.subTest(seed=SEED, operation=operation, index=index, payload=payload):
                        http.request("POST", METHOD_PATHS[operation], canonical(payload),
                                     {"Content-Type": "application/json"})
                        response = http.getresponse()
                        raw = response.read()
                        js = json.loads(native[index])
                        expected_body = json.dumps(http_expected(js), ensure_ascii=False, separators=(",", ":"))
                        self.assertEqual(raw, expected_body.encode("utf-8"), "HTTP")
                        self.assertEqual(response.status, 413 if operation == "inspectBatch" and
                                         isinstance(payload, list) and len(payload) > 1000 else
                                         400 if isinstance(js, dict) and "error" in js else 200)
                        expected = canonical(js)
                        for engine in engines:
                            self.assertEqual(canonical(results[engine][index]), expected, engine)
