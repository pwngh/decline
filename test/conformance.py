from collections import Counter, defaultdict
from contextlib import closing, contextmanager
from http.client import HTTPConnection
from hashlib import sha256, sha384
import json
import os
import re
import shutil
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Timer
import unittest
from urllib.error import HTTPError
from urllib.parse import quote, urlencode, urlsplit
from urllib.request import urlopen
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
from catalog_fixture import fixture_catalog
from http_fixture import http_expected
from catalog_ranges import field_count
from catalog_format import catalog_entries

VECTORS = json.loads((ROOT / "test/lookup.json").read_text(encoding="utf-8"))
CATALOG = json.loads((ROOT / "data/catalog.json").read_text(encoding="utf-8"))
VERSION = CATALOG["dataVersion"]
ROWS = list(catalog_entries(CATALOG))


def identity(row):
    return tuple(row[k] for k in ("processor", "api", "field", "code"))


INDEX = {identity(row): row for row in ROWS if "codeRange" not in row}
RANGES = [row for row in ROWS if "codeRange" in row]
PUBLISHED = INDEX.copy()
for row in RANGES:
    scope = identity(row)[:3]
    bounds = row["codeRange"]
    for number in range(int(bounds["first"]), int(bounds["last"]) + 1):
        key = (*scope, str(number).zfill(len(bounds["first"])))
        PUBLISHED.setdefault(key, row)

CASES = VECTORS + [
    {"name": "/".join(key), "input": dict(zip(("processor", "api", "field", "code"), key)), "status": 200}
    for key in PUBLISHED
]

HELD = next(entry for entry in ROWS if
            (entry["processor"], entry["api"], entry["field"], entry["code"]) ==
            ("authorize.net", "json", "transactionResponse.responseCode", "4"))


def expected(case):
    if case["status"] == 200:
        args = case["input"]
        api = args.get("api")
        if api is None:
            api, = (p["api"] for p in CATALOG["processors"]
                    if p["processor"] == args["processor"] and args["field"] in p["fields"])
        code = args["code"]
        key = (args["processor"], api, args["field"], code)
        return {**PUBLISHED[key], "code": code, "dataVersion": VERSION}
    if case["status"] == 404:
        return {"reason": "unknown", "code": case["input"]["code"], "dataVersion": VERSION}
    return {"error": "invalid_input"}


def client_commands(method):
    python_method = {"inspectBatch": "inspect_many", "detectAndInspect": "detect_and_inspect"}.get(method, method)
    javascript = (f"import {{{method}}} from '@pwngh/decline'; import {{readFileSync}} from 'node:fs';"
                  f"console.log(JSON.stringify(JSON.parse(readFileSync(0, 'utf8')).map({method})));")
    python = ("import json,sys; sys.path.insert(0,'clients/python');"
              f"from decline import {python_method}; print(json.dumps(list(map({python_method},json.load(sys.stdin)))))")
    php = (r"require 'clients/php/decline.php';"
           r"$inputs = json_decode(stream_get_contents(STDIN), $argv[1] === 'assoc', 512, JSON_THROW_ON_ERROR);"
           rf"echo json_encode(array_map('Decline\{method}', $inputs), JSON_THROW_ON_ERROR);")
    commands = {
        "JavaScript": ["node", "--input-type=module", "-e", javascript],
        "Python": [sys.executable, "-B", "-c", python],
        "PHP": ["php", "-r", php, "assoc"],
    }
    if method in ("inspect", "decide", "inspectBatch", "detectAndInspect"):
        commands["PHP objects"] = ["php", "-r", php, "object"]
    return commands


CLIENTS = client_commands("lookup")


def client_results(command, inputs, root):
    result = subprocess.run(command, cwd=root, input=json.dumps(inputs),
                            text=True, capture_output=True, timeout=30)
    if result.returncode:
        raise RuntimeError(result.stderr)
    return json.loads(result.stdout)


@contextmanager
def local_api():
    with subprocess.Popen(["node", "api/server.mjs"], cwd=ROOT, env={**os.environ, "PORT": "0"},
                          stdout=subprocess.PIPE, text=True) as server:
        timeout = Timer(10, server.kill)
        timeout.start()
        try:
            prefix = "Local API at http://127.0.0.1:"
            startup = server.stdout.readline().strip()
            timeout.cancel()
            if not startup.startswith(prefix):
                raise RuntimeError(f"API did not report a loopback address: {startup!r}")
            yield int(startup[len(prefix):])
        finally:
            timeout.cancel()
            server.kill()


def published(field, code):
    row = PUBLISHED[("authorize.net", "json", field, code)]
    return {**row, "code": code, "dataVersion": VERSION}


def signal(field, result, index=None):
    item = {"field": field, "result": result}
    if index is not None:
        item["index"] = index
    return item


class DecisionExpectations:
    scope = ("authorize.net", "json")
    leaf = "transactionResponse.errors[].errorCode"
    avs_field = "transactionResponse.avsResultCode"
    eligible = {("transactionResponse.responseCode", code) for code in ("2", "3", "4")} | {(leaf, "27")}

    def matched(self, key, avs=None):
        processor, api, field, code = key
        row = PUBLISHED[key]
        result = {name: row[name] for name in ("processor", "api", "field", "reason", "errorKind", "audience", "cardStatus")}
        result.update(code=code, action=row["baseAction"], staffText=row["processorText"],
                      usedContext=[], wouldChangeWith=[], sources=list(row["sources"]), dataVersion=VERSION)
        for name in ("tested", "processorDeclineType", "networkDeclineCategory"):
            if name in row:
                result[name] = row[name]
        if (processor, api) == self.scope and (field, code) in self.eligible:
            if avs is None:
                result["wouldChangeWith"] = [{"field": "avs", "changes": ["staffText", "sources"]}]
            else:
                detail = PUBLISHED[(*self.scope, self.avs_field, avs)]
                text = row["processorText"]
                if field == self.leaf:
                    text = "The gateway returned error 27. " + text
                text += f" AVS returned {avs}. " + detail["processorText"]
                if field == self.leaf and avs in ("X", "Y", "P"):
                    text += " The two fields disagree about address verification. Review the original transaction response."
                result.update(usedContext=["avs"], staffText=text)
                for source in detail["sources"]:
                    if source not in result["sources"]:
                        result["sources"].append(source)
        return result

    def raw_decision(self, report):
        if "error" in report:
            return report
        primary = report["primary"]
        decision = None
        if primary is not None:
            key = identity(primary)
            avs = None
            if key[:2] == self.scope and key[2:] in self.eligible:
                observed = [s["result"] for s in report["signals"] if s["field"] == self.avs_field]
                if len(observed) == 1 and "sources" in observed[0]:
                    avs = observed[0]["code"]
            decision = self.matched(key, avs)
        stops = [{"signalIndex": i, "action": s["result"]["baseAction"]}
                 for i, s in enumerate(report["signals"])
                 if s["result"].get("baseAction") in {"stop", "stop_recurring"}]
        return {"primaryDecision": decision, "stops": stops, "report": report}


class Decisions(DecisionExpectations, unittest.TestCase):
    def assert_clients(self, cases, root=ROOT):
        inputs = [payload for payload, _ in cases]
        for client, command in client_commands("decide").items():
            results = client_results(command, inputs, root)
            self.assertEqual(len(results), len(cases), client)
            for (payload, want), result in zip(cases, results):
                with self.subTest(client=client, payload=payload):
                    self.assertEqual(result, want)

    def test_field_decisions(self):
        names = ("processor", "api", "field", "code")
        fields = {}
        for key in PUBLISHED:
            fields.setdefault(key[:3], key)
        keys = set(fields.values())
        keys.update(key for key, row in INDEX.items()
                    if {"tested", "processorDeclineType", "networkDeclineCategory"} & row.keys())
        keys.update(("braintree", "node", "processorResponseCode", code)
                    for code in ("2108", "2109", "2500", "2999", "3000"))
        cases = [(dict(zip(names, key)), self.matched(key)) for key in sorted(keys)]
        for processor, code in (("nacha", "R01"), ("iso8583", "00"), ("quickbooks", "PMT-1000")):
            key, = (k for k in INDEX if k[0] == processor and k[3] == code)
            cases.append(({"processor": processor, "code": code}, self.matched(key)))
        avs_codes = [k[3] for k in INDEX if k[:3] == (*self.scope, self.avs_field)]
        for field, code in sorted(self.eligible):
            key = (*self.scope, field, code)
            args = {"processor": key[0], "field": field, "code": code}
            cases.append((args, self.matched(key)))
            cases.extend(({**args, "avs": avs}, self.matched(key, avs)) for avs in avs_codes)

        status = {"processor": "authorize.net", "field": "transactionResponse.responseCode", "code": "4"}
        unknown = {"reason": "unknown", "dataVersion": VERSION}
        cases.extend([({**status, "code": "04"}, unknown), ({"processor": "plaid", "field": "error_code", "code": "PRIVATE_TOKEN"}, unknown)])
        for issue, invalid in (
            ("invalid_parameters", [None, [], {"code": "4"}, {**status, "code": 4}, {**status, "code": None},
                                    {**status, "email": "PRIVATE_TOKEN"}, {**status, "code": "😀" * 65}]),
            ("invalid_lookup", [{**status, "code": "😀" * 64}, {**status, "code": "é" * 128}]),
            ("field_required", [{"processor": "stripe", "code": "card_declined"},
                                {"processor": "plaid", "code": "ITEM_LOGIN_REQUIRED"}]),
            ("api_required", [{**status, "field": "payload.responseCode"}]),
            ("invalid_avs", [{**status, "avs": value} for value in ("Q", "a", "123")]),
            ("unsupported_context", [{**status, "code": "1", "avs": "A"}, {"processor": "nacha", "code": "R01", "avs": "A"}]),
        ):
            cases.extend((payload, {"error": "invalid_input", "issue": issue}) for payload in invalid)
        self.assert_clients(cases)
        with local_api() as port, closing(HTTPConnection("127.0.0.1", port, timeout=5)) as api:
            for payload, want in cases:
                if not isinstance(payload, dict) or not all(isinstance(v, str) for v in payload.values()):
                    continue  # A URL cannot convey the native type of an input value.
                with self.subTest(client="HTTP", payload=payload):
                    api.request("GET", "/v1/decide?" + urlencode(payload))
                    with api.getresponse() as response:
                        self.assertEqual(response.status, 400 if "error" in want else 200 if "sources" in want else 404)
                        self.assertEqual(json.load(response), want)

    def test_merchant_response_decisions(self):
        vectors = json.loads((ROOT / "docs/merchant-test-vectors.json").read_bytes())
        cases = []
        for case in vectors["cases"]:
            if case["method"] != "inspect":
                continue
            report = case["expected"]
            scope = (report["processor"], report["api"])

            def entry(field, result):
                if "error" in result:
                    return result
                key = (*scope, field, result["code"])
                if result.get("reason") == "unknown":
                    return {"reason": "unknown", "code": result["code"], "dataVersion": VERSION}
                return {**PUBLISHED[key], "code": result["code"], "dataVersion": VERSION}

            primary = report["primary"]
            signals = [{**s, "result": entry(s["field"], s["result"])} for s in report["signals"]]
            full = {**report, "signals": signals, "primary": primary and entry(primary["field"], primary)}
            cases.append((case["input"], self.raw_decision(full)))
        self.assert_clients(cases)

    def test_rule_bound_or_retry_decisions(self):
        # All published rows have empty rules. Exercise the fallback with a disposable snapshot.
        args = {"processor": "authorize.net", "field": HELD["field"], "code": "4"}
        rule = {"id": "fixture-only", "effectiveFrom": "2026-01-01"}
        cases = []
        rows = [HELD]
        for code, avs, change in (("2", "A", {"rules": [rule]}), ("3", "Z", {"baseAction": "retry"})):
            changed_primary = {**PUBLISHED[(*self.scope, args["field"], code)], **change}
            changed_avs = {**PUBLISHED[(*self.scope, self.avs_field, avs)], **change}
            rows.extend((changed_primary, changed_avs))
            cases.extend([({**args, "code": code}, {"error": "decision_unavailable"}),
                          ({**args, "avs": avs}, {"error": "decision_unavailable"})])
            for primary_row, avs_row in ((changed_primary, None), (HELD, changed_avs)):
                primary = {**primary_row, "dataVersion": VERSION}
                transaction = {"responseCode": primary["code"]}
                signals = [signal(primary["field"], primary)]
                if avs_row is not None:
                    transaction["avsResultCode"] = avs_row["code"]
                    signals.append(signal(self.avs_field, {**avs_row, "dataVersion": VERSION}))
                request = {"processor": "authorize.net", "operation": "transaction",
                           "response": {"transactionResponse": transaction}}
                report = {"processor": "authorize.net", "api": "json", "operation": "transaction",
                          "primary": primary, "signals": signals}
                cases.append((request, {"report": report, "primaryDecision": {"error": "decision_unavailable"}, "stops": []}))
        with TemporaryDirectory() as temporary:
            root = Path(temporary)
            shutil.copytree(ROOT / "clients", root / "clients")
            shutil.copy2(ROOT / "package.json", root)
            (root / "data").mkdir()
            snapshot = fixture_catalog(rows, CATALOG["processors"], VERSION)
            (root / "data/catalog.json").write_text(json.dumps(snapshot), encoding="utf-8")
            self.assert_clients(cases, root)


class Inspection(DecisionExpectations, unittest.TestCase):
    def setUp(self):
        self.cases = []

    def add_case(self, label, operation, body, signals, primary=None, *, processor="authorize.net", api="json"):
        request = {"processor": processor, "operation": operation, "response": body}
        want = {"processor": processor, "api": api, "operation": operation,
                "primary": primary, "signals": signals}
        self.cases.append((label, request, want))

    def test_jpmorgan_secondary_advice(self):
        processor, api = "jpmorgan", "online-payments-v2"
        field = "paymentMethodType.card.networkResponse.additionalData.merchantAdviceCode"
        def match(name, code):
            return {**INDEX[processor, api, name, code], "dataVersion": VERSION}

        primary = match("responseCode", "DECLINED_CVV")
        for code, advice in (("03", match(field, "03")), ("21", match(field, "21")),
                             ("99", {"reason": "unknown", "code": "99", "dataVersion": VERSION}),
                             (3, {"error": "invalid_input"})):
            network = {"additionalData": {"merchantAdviceCode": code}}
            body = {"responseStatus": "DENIED", "responseCode": "DECLINED_CVV",
                    "paymentMethodType": {"card": {"networkResponse": network}}}
            self.add_case(str(code), "payment", body, [signal("responseCode", primary),
                          signal("responseStatus", match("responseStatus", "DENIED")), signal(field, advice)],
                          primary, processor=processor, api=api)
            self.add_case(f"advice only {code}", "payment", {"paymentMethodType": body["paymentMethodType"]},
                          [signal(field, advice)], processor=processor, api=api)
        self.assert_inspections()

    def test_paypal_refused_payment_in_a_completed_order(self):
        field = "processor_response.response_code"
        complete = {**INDEX["paypal", "orders-v2", "status", "COMPLETED"], "dataVersion": VERSION}

        def match(code, name=field):
            row = INDEX.get(("paypal", "orders-v2", name, code), {"reason": "unknown", "code": code})
            return {**row, "dataVersion": VERSION}

        def payment(status, code=None, **other):
            detail = {} if code is None else {"processor_response": {"response_code": code}}
            return {"status": status, **detail, **other}

        def add(label, want, *captures, authorizations=(), status="COMPLETED"):
            payments = {"captures": list(captures)}
            if authorizations:
                payments = {"authorizations": list(authorizations), **payments}
            order = match(status, "status")
            listed = [item.get("processor_response", {}).get("response_code")
                      for item in (*authorizations, *captures)]
            signals = [signal("status", order), *(
                signal(field, {"error": "invalid_input"} if type(code) is not str else match(code), index)
                for index, code in enumerate(listed) if code not in (None, ""))]
            self.add_case(label, "order", {"status": status, "purchase_units": [{"payments": payments}]}, signals,
                          want, processor="paypal", api="orders-v2")

        funds = match("5120")
        self.assertEqual((funds["reason"], funds["baseAction"]), ("insufficient_funds", "contact_customer"))
        for status in ("DECLINED", "FAILED"):
            add(f"one {status} capture", funds, payment(status, "5120"))
        add("one DENIED authorization", match("9500"), authorizations=[payment("DENIED", "9500")])
        add("two refusals with one cause", funds, payment("DECLINED", "5120"), payment("DECLINED", "5120"))
        # Every decline in https://developer.paypal.com/tools/sandbox/card-testing/
        for code in ("0500", "9500", "5400", "5180", "5120", "9520", "1330", "5100", "00N7"):
            add(f"sandbox decline {code}", match(code), payment("DECLINED", code))

        # No single reason covers the order, and "complete" would hide the refusal.
        refused = payment("DECLINED", "5120")
        for label, *captures in (
            ("another payment succeeded", refused, payment("COMPLETED", "0000")),
            ("another payment has no code", refused, payment("COMPLETED")),
            ("different causes", refused, payment("DECLINED", "5400")),
            ("no code", payment("DECLINED")),
            ("blank code", payment("DECLINED", "")),
            ("unmapped code", payment("DECLINED", "ZZZZ")),
            ("invalid code", payment("DECLINED", 5120)),
            ("approval code", payment("DECLINED", "0000")),
            ("partial approval code", payment("DECLINED", "1000")),
            ("code that points to another field", payment("DECLINED", "PPAV")),
            ("voided code", payment("FAILED", "PPS2")),
            ("canceled code", payment("DECLINED", "0R00")),
            ("outstanding condition", payment("FAILED", "PCNR")),
            ("code PayPal could not identify", payment("DECLINED", "9600")),
        ):
            add(f"refused, {label}", None, *captures)
        add("refused capture of an authorization", None, refused, authorizations=[payment("CAPTURED", "0000")])

        # Without a refusal the order status keeps its meaning.
        for label, *captures in (
            ("captured", payment("COMPLETED", "0000")), ("pending", payment("PENDING", "0000")),
            ("no payment status", {"processor_response": {"response_code": "5120"}}),
            ("unfamiliar payment status", payment("declined", "5120")),
            ("unusable payment status", payment(["DECLINED"], "5120")), ("no payments",),
        ):
            add(label, complete, *captures)
        for status in ("APPROVED", "SAVED", "VOIDED"):
            add(f"{status} order with a refusal", match(status, "status"), refused, status=status)
        self.assert_inspections()

    def assert_inspections(self):
        inputs = [request for _, request, _ in self.cases]
        for method in ("inspect", "decide"):
            for client, command in client_commands(method).items():
                results = client_results(command, inputs, ROOT)
                self.assertEqual(len(results), len(self.cases), (method, client))
                for (label, _, report), result in zip(self.cases, results):
                    with self.subTest(method=method, client=client, case=label):
                        self.assertEqual(result, report if method == "inspect" else self.raw_decision(report))
                        if method == "decide" and "error" not in report:
                            self.assertEqual(list(result), ["primaryDecision", "stops", "report"])

        with local_api() as port:
            for label, payload, want in self.cases:
                with self.subTest(client="HTTP", case=label), closing(HTTPConnection("127.0.0.1", port, timeout=5)) as api:
                    api.request("POST", "/v1/inspect", json.dumps(payload), {"Content-Type": "application/json"})
                    with api.getresponse() as response:
                        self.assertEqual(response.status, 400 if "error" in want else 200)
                        self.assertEqual(response.headers.get_content_type(), "application/json")
                        self.assertEqual(json.load(response), http_expected(want))

    def test_affinipay_failed_charge_event(self):
        def row(field, code):
            return {**INDEX["affinipay", "chargeio-v1", field, code], "dataVersion": VERSION}

        def report(signals=(), primary=None):
            return {"processor": "affinipay", "api": "chargeio-v1", "operation": "charge",
                    "signals": list(signals), "primary": primary}

        def add(label, body, want, *, explicit=False):
            request = {"processor": "affinipay", "response": body}
            if explicit:
                request["operation"] = "charge"
            self.cases.append((label, request, want))

        charge = {
            "type": "CHARGE", "status": "FAILED", "failure_code": "settlement_failed",
            "messages": [{"code": "invalid_data", "sub_code": "invalid_length", "message": "private detail"},
                         {"code": "new_gateway_message", "sub_code": "not_blank"}],
            "avs_result": "NO_MATCH", "cvv_result": "NOT_MATCHED", "id": "private charge ID",
        }
        event = {"type": "transaction.failed", "data": charge, "id": "private event ID"}
        primary = row("failure_code", "settlement_failed")
        self.assertEqual((primary["reason"], primary["baseAction"]), ("settlement_failure", "check_status_first"))
        unknown = {"reason": "unknown", "code": "new_gateway_message", "dataVersion": VERSION}
        signals = [
            signal("failure_code", primary), signal("status", row("status", "FAILED")),
            signal("messages[].code", row("messages[].code", "invalid_data"), 0),
            signal("messages[].code", unknown, 1),
            signal("messages[].sub_code", row("messages[].sub_code", "invalid_length"), 0),
            signal("messages[].sub_code", row("messages[].sub_code", "not_blank"), 1),
            signal("avs_result", row("avs_result", "NO_MATCH")),
            signal("cvv_result", row("cvv_result", "NOT_MATCHED")),
        ]
        known = report(signals, primary)
        add("direct charge", charge, known, explicit=True)
        add("failed charge event", event, known)
        add("serialized failed charge event", json.dumps(event), known, explicit=True)
        future_charge = {**charge, "failure_code": "future_failure"}
        future_signal = signal("failure_code", {"reason": "unknown", "code": "future_failure", "dataVersion": VERSION})
        add("unknown failure with other known fields", {**event, "data": future_charge},
            report([future_signal, *signals[1:]]))

        invalid = {"error": "invalid_input"}
        outer_fields = {"status": "COMPLETED", "failure_code": "card_declined",
                        "messages": [{"code": "not_authorized"}], "avs_result": "ADDRESS", "cvv_result": "MATCHED"}
        for field, value in outer_fields.items():
            add(f"outer charge field {field}", {**event, field: value}, invalid)
        add("missing data", {"type": "transaction.failed"}, invalid)
        for label, data in [
            ("null data", None), ("wrong data shape", [charge]),
            ("refund", {**charge, "type": "REFUND"}), ("missing charge type", {"status": "FAILED"}),
            ("charge already completed", {**charge, "status": "COMPLETED"}),
            ("missing charge status", {"type": "CHARGE"}),
        ]:
            add(label, {"type": "transaction.failed", "data": data}, invalid, explicit=True)
        refund = {"type": "transaction.pending_parent_settlement", "data": {"type": "REFUND", "status": "PENDING"}}
        add("related refund awaiting settlement", refund, report())
        occurrence = {"type": "recurring_charge.occurrence.failed",
                      "data": {"status": "FAILED", "transactions": [charge, charge]}}
        add("recurring occurrence with multiple attempts", occurrence, report())
        add("outer charge status on an occurrence", {**occurrence, "status": "COMPLETED"}, invalid)
        add("outer null charge field on a refund event", {**refund, "failure_code": None}, invalid, explicit=True)
        message = row("messages[].code", "card_declined")
        add("message-only failure with incidental metadata",
            {"messages": [{"code": "card_declined"}], "data": {"request_id": "private"}},
            report([signal("messages[].code", message, 0)], message))
        add("direct fields alongside opaque metadata", {"status": "FAILED", "failure_code": "settlement_failed",
            "data": {"status": "unrelated"}}, report(signals[:2], primary), explicit=True)
        add("undiscriminated competing nested charge", {"status": "COMPLETED", "data": charge}, invalid)
        self.assert_inspections()

    def test_braintree_primary_from_failed_stage(self):
        auth = "processorResponseCode"
        kind = "processorResponseType"
        gateway = "gatewayRejectionReason"
        settlement = "processorSettlementResponseCode"
        advice = "merchantAdviceCode"

        def add(status, fields, primary="status", *, credit=False, wrapped=False):
            body = {"status": status, **fields}
            signals = []
            decisions = {}
            for field, code in body.items():
                if not isinstance(code, str):
                    result = {"error": "invalid_input"}
                elif ("braintree", "node", field, code) in PUBLISHED:
                    row = PUBLISHED["braintree", "node", field, code]
                    result = {**row, "code": code, "dataVersion": VERSION}
                else:
                    result = {"reason": "unknown", "code": code, "dataVersion": VERSION}
                decisions[field] = result
                signals.append(signal(field, result))
            if credit:
                body["type"] = "credit"
            self.add_case(str(body), "transaction", {"transaction": body} if wrapped else body,
                          signals, decisions.get(primary), processor="braintree", api="node")

        for code in ("01", "02", "03", "21"):
            add("processor_declined", {auth: "2001", kind: "soft_declined", advice: code}, auth, wrapped=True)
        add("processor_declined", {auth: "2500"}, auth)
        for reason in ("cvv", "fraud", "duplicate"):
            add("gateway_rejected", {auth: "1000", gateway: reason, "cvvResponseCode": "N"}, gateway)
        add("settlement_declined", {auth: "1000", settlement: "4001", advice: "03"}, settlement)

        for status, field in [("processor_declined", auth), ("gateway_rejected", gateway),
                              ("settlement_declined", settlement)]:
            add(status, {})
            add(status, {field: False})
            add(status, {field: "new_code" if field == gateway else "9999"})
        for code in ("1000", "1001", "1002", "1004", "2035", "2037", "2092", "2094", "3000"):
            add("processor_declined", {auth: code})
        add("processor_declined", {auth: "1005"}, credit=True)
        add("processor_declined", {auth: "2001", kind: "approved"})
        for code in ("4000", "4002"):
            add("settlement_declined", {settlement: code})
        for code in ("4003", "4004"):
            add("settlement_declined", {settlement: code}, settlement)
        add("authorized", {auth: "2001", gateway: "fraud"})
        add("new_status", {auth: "2001"}, None)
        self.assert_inspections()

    def test_nuvei_declined_sale_detail(self):
        status, detail = "result.status", "result.errors.code"

        def row(field, code):
            return {**INDEX["nuvei", "rest-v2-card-sale", field, code], "dataVersion": VERSION}

        def add(result, signals, primary):
            body = {"transactionType": "Sale", "result": result}
            expected = {"processor": "nuvei", "api": "rest-v2-card-sale", "operation": "sale",
                        "signals": signals, "primary": primary}
            for options in ({}, {"operation": "sale"}):
                request = {"processor": "nuvei", "response": body, **options}
                self.cases.append((str(request), request, expected))

        declined, approved = row(status, "declined"), row(status, "approved")
        for code in ("1000.1162", "1000.1167"):
            leaf = row(detail, code)
            for outcome, primary in ((declined, leaf), (approved, approved)):
                add({"status": outcome["code"], "errors": {"code": code}},
                    [signal(status, outcome), signal(detail, leaf)], primary)

        unknown = {"reason": "unknown", "code": "1000.1999", "dataVersion": VERSION}
        invalid = {"error": "invalid_input"}
        for outcome in (declined, approved):
            result = {"status": outcome["code"]}
            outcome_signals = [signal(status, outcome)]
            add(result, outcome_signals, outcome)
            for code, decision in (("1000.1999", unknown), ("1167", invalid), (1167, invalid)):
                add({**result, "errors": {"code": code}}, [*outcome_signals, signal(detail, decision)], outcome)

        leaf = row(detail, "1000.1167")
        errors = {"code": leaf["code"]}
        add({"errors": errors}, [signal(detail, leaf)], None)
        pending = {"reason": "unknown", "code": "pending", "dataVersion": VERSION}
        add({"status": "pending", "errors": errors}, [signal(status, pending), signal(detail, leaf)], None)
        add({"status": None, "errors": errors}, [signal(status, invalid), signal(detail, leaf)], None)
        self.assert_inspections()

    def test_http_matches_every_public_response_field(self):
        bindings = json.loads((ROOT / "clients/operations.json").read_bytes())
        fixtures = json.loads((ROOT / "test/provider-responses.json").read_bytes())
        requests = []
        cases = []
        for fixture in fixtures:
            name = fixture["provider"] + "." + fixture["method"]
            if name == "authorizeNet.status":
                continue
            requests.append({"processor": bindings[name]["processor"],
                             "operation": fixture["method"], "response": fixture["body"]})
            cases.append((name, fixture))

        results = client_results(client_commands("inspect")["JavaScript"], requests, ROOT)
        covered = set()
        for (name, fixture), request, result in zip(cases, requests, results, strict=True):
            self.cases.append((fixture["name"], request, result))
            if "lookup" not in fixture:
                continue
            exact = fixture["lookup"]
            codes = {exact["field"]: exact["code"], **fixture.get("inspectCodes", {})}
            for field, code in codes.items():
                key = (exact["processor"], exact["api"], field, code)
                if key not in PUBLISHED and field == exact["field"]:
                    # Some helper fixtures deliberately supply unknown codes.
                    continue
                expected = {**PUBLISHED[key], "code": code, "dataVersion": VERSION}
                with self.subTest(case=fixture["name"], field=field):
                    self.assertIn(expected, [s["result"] for s in result.get("signals", [])
                                             if s["field"] == field])
                covered.add((name, field))

        declared = {(name, field) for name, binding in bindings.items() if name != "authorizeNet.status"
                    for field in (*binding["primary"], *binding.get("extra", []),
                                  *binding.get("requestEnvelope", {}).get("fields", []))}
        self.assertEqual(covered, declared)
        self.assert_inspections()

    def test_blank_optional_fields_read_as_absent(self):
        """Blank each member that carries only optional fields, at every depth."""
        bindings = json.loads((ROOT / "clients/operations.json").read_bytes())
        fixtures = json.loads((ROOT / "test/provider-responses.json").read_bytes())

        def members(node, path=()):
            for key, value in node.items() if isinstance(node, dict) else enumerate(node):
                yield (*path, key)
                if isinstance(value, (dict, list)):
                    yield from members(value, (*path, key))

        def edited(body, path, *value):
            copy = json.loads(json.dumps(body))
            node = copy
            for key in path[:-1]:
                node = node[key]
            if value:
                node[path[-1]], = value
            elif isinstance(node, list):
                node[path[-1]] = {}  # Keep the other items in their positions.
            else:
                del node[path[-1]]
            return copy

        names, requests = [], []
        for fixture in fixtures:
            name, body = fixture["provider"] + "." + fixture["method"], fixture["body"]
            if name == "authorizeNet.status" or "lookup" not in fixture:
                continue
            if isinstance(body, str) and body.startswith("{"):
                body = json.loads(body)
            if not isinstance(body, dict):
                continue
            for path in members(body):
                names.append((name, path))
                requests.append([{"processor": bindings[name]["processor"], "operation": fixture["method"], "response": response}
                                 for response in (body, edited(body, path), *(edited(body, path, blank) for blank in (None, "")))])

        inputs = [request for group in requests for request in group]
        for client, command in client_commands("inspect").items():
            results = iter(client_results(command, inputs, ROOT))
            covered = set()
            for (name, path), group in zip(names, requests):
                full, absent, *blanks = (next(results) for _ in group)
                if "error" in full or "error" in absent:
                    continue
                lost = [s["field"] for s in full["signals"] if s not in absent["signals"]]
                # A main field or request status stays visible when it is blank. Other tests cover those.
                required = (*bindings[name]["primary"], *bindings[name].get("requestEnvelope", {}).get("fields", ()))
                if not lost or any(field in required for field in lost):
                    continue
                with self.subTest(client=client, operation=name, path=path):
                    self.assertEqual(blanks, [absent] * len(blanks))
                covered.update((name, field) for field in lost)
            self.assertEqual(covered,
                             {(name, field) for name, binding in bindings.items() for field in binding.get("extra", ())
                              if binding.get("format") not in ("elavon", "heartland")}, client)

        for name, xml, element in [
            ("elavon.sale", "<txn><ssl_result>1</ssl_result>{}</txn>", "ssl_issuer_response"),
            ("heartland.gateway", '<PosResponse xmlns="http://Hps.Exchange.PosGateway"><Ver1.0><Header>'
             "<GatewayRspCode>0</GatewayRspCode></Header><Transaction><CheckQuery>{}</CheckQuery></Transaction>"
             "</Ver1.0></PosResponse>", "TransactionStatus"),
        ]:
            processor, operation = name.split(".")
            self.assertEqual([field.split(".")[-1] for field in bindings[name]["extra"]], [element])
            bodies = [xml.format(part) for part in ("", f"<{element}/>", f"<{element}></{element}>")]
            for client, command in client_commands("inspect").items():
                with self.subTest(client=client, operation=name):
                    absent, *blanks = client_results(command, [
                        {"processor": processor, "operation": operation, "response": body} for body in bodies], ROOT)
                    self.assertEqual(blanks, [absent, absent])

    def test_stripe_card_error_advice_across_envelopes(self):
        def matched(field, code):
            return {**PUBLISHED["stripe", "v1", field, code], "dataVersion": VERSION}

        def intent(error):
            return {"object": "payment_intent", "last_payment_error": error}

        def event(error):
            previous = {"last_payment_error": {"type": "card_error", "advice_code": "do_not_try_again"}}
            return {"object": "event", "type": "payment_intent.payment_failed",
                    "data": {"object": intent(error), "previous_attributes": previous}}

        def add(label, body, signals, primary=None):
            self.add_case(label, "error", body, signals, primary, processor="stripe", api="v1")

        field = "error.advice_code"
        kind = matched("error.type", "card_error")
        card = signal("error.type", kind)
        code = matched("error.code", "card_declined")
        wrapper = signal("error.code", code)
        funds = matched("error.decline_code", "insufficient_funds")
        leaf = signal("error.decline_code", funds)
        stop = signal(field, matched(field, "do_not_try_again"))
        direct = {"type": "card_error", "advice_code": "do_not_try_again"}
        decline = {**direct, "code": "card_declined", "decline_code": "insufficient_funds"}
        future = {"code": "private_future", "reason": "unknown", "dataVersion": VERSION}

        add("advice without a code", {"error": direct}, [card, stop], kind)
        add("explicit decline", {"error": decline}, [leaf, wrapper, card, stop], funds)
        add("null API code", intent({**direct, "code": None}), [card, stop], kind)
        add("unmapped primary", event({**decline, "decline_code": future["code"]}),
            [signal("error.decline_code", future), wrapper, card, stop])
        add("unmapped advice", {"error": {**direct, "advice_code": future["code"]}},
            [card, signal(field, future)], kind)
        for value in ("try_again_later", "confirm_card_data"):
            add(value, event({**direct, "code": "card_declined", "advice_code": value}),
                [wrapper, card, signal(field, matched(field, value))], code)
        self.assert_advice_detection("stripe.error")

        other = matched("error.code", "expired_card")
        invalid = matched("error.type", "invalid_request_error")
        add("conflicting code", intent({**direct, "code": "expired_card"}),
            [signal("error.code", other), card], other)
        add("different type", {"error": {**direct, "type": "invalid_request_error"}},
            [signal("error.type", invalid)], invalid)
        add("missing type", {"error": {"code": "card_declined", "advice_code": "do_not_try_again"}}, [wrapper], code)
        add("null advice and stale previous error", event({**direct, "advice_code": None}), [card], kind)
        add("successful webhook", {**event(decline), "type": "payment_intent.succeeded"}, [])
        self.assert_inspections()

    def test_checkout_payment_advice_requires_a_decline(self):
        def matched(field, code):
            return {**PUBLISHED["checkout.com", "payments-201", field, code], "dataVersion": VERSION}

        def add(label, body, signals, primary=None):
            self.add_case(label, "payment", body, signals, primary, processor="checkout.com", api="payments-201")

        recommendation = "processing.recommendation_code"
        partner = "processing.partner_merchant_advice_code"
        advice = {"recommendation_code": "03", "partner_merchant_advice_code": "21"}
        body = {"response_code": "20051", "approved": False, "status": "Declined", "processing": advice}
        funds = matched("response_code", "20051")
        code = signal("response_code", funds)
        status = signal("status", matched("status", "Declined"))
        stop = signal(recommendation, matched(recommendation, "03"))
        partner_stop = signal(partner, matched(partner, "21"))
        future = {"reason": "unknown", "code": "99999", "dataVersion": VERSION}

        add("two independent stops", body, [code, status, stop, partner_stop], funds)
        add("unmapped primary", {**body, "response_code": "99999"},
            [signal("response_code", future), status, stop, partner_stop])
        add("same code in different fields", {**body, "processing": {
            "recommendation_code": "21", "partner_merchant_advice_code": "03"}},
            [code, status, signal(recommendation, {**future, "code": "21"}),
             signal(partner, matched(partner, "03"))], funds)
        # PHP associative decoding represents both empty JSON containers as [].
        for value in (None, {}, []):
            add(f"empty processing {value!r}", {**body, "processing": value}, [code, status], funds)
        add("malformed recommendation", {**body, "processing": {**advice, "recommendation_code": 3}},
            [code, status, signal(recommendation, {"error": "invalid_input"}), partner_stop], funds)
        self.assert_advice_detection("checkout.payment")

        for value in (0, "false", True, None):
            add(f"approved={value!r}", {**body, "approved": value}, [code, status], funds)
        add("missing approval", {"response_code": "20051", "status": "Declined", "processing": advice},
            [code, status], funds)
        add("missing status", {"response_code": "20051", "approved": False, "processing": advice}, [code], funds)
        add("wrong status", {**body, "status": "Authorized"},
            [code, signal("status", matched("status", "Authorized"))], funds)
        add("null recommendation", {**body, "processing": {**advice, "recommendation_code": None}},
            [code, status, partner_stop], funds)
        add("null advice", {**body, "processing": dict.fromkeys(advice)}, [code, status], funds)
        self.assert_inspections()

    def assert_advice_detection(self, operation):
        inputs = [request["response"] for _, request, _ in self.cases]
        expected = [{**report, "detectedOperation": operation} for _, _, report in self.cases]
        for language, command in client_commands("detectAndInspect").items():
            with self.subTest(language=language, operation=operation):
                self.assertEqual(client_results(command, inputs, ROOT), expected)

    def test_advice_detection_requires_scope_and_preserves_ambiguity(self):
        untyped = {"advice_code": "do_not_try_again"}
        replies = [
            {"error": untyped},
            {"error": {**untyped, "type": "invalid_request_error"}},
            {"error": {"type": "card_error", "advice_code": None}},
            {"object": "payment_intent", "last_payment_error": untyped},
            {"processing": {"recommendation_code": "03", "partner_merchant_advice_code": "21"}},
        ]
        expected = [{"error": "unrecognized_operation"}] * len(replies)
        replies.append({"error": {**untyped, "type": "card_error"}, "approved": False, "response_code": "20051"})
        expected.append({"error": "ambiguous_operation", "candidates": ["checkout.payment", "stripe.error"]})
        for language, command in client_commands("detectAndInspect").items():
            with self.subTest(language=language):
                self.assertEqual(client_results(command, replies, ROOT), expected)

    def test_stripe_payment_intent_errors(self):
        def matched(field, code):
            return {**PUBLISHED["stripe", "v1", field, code], "dataVersion": VERSION}

        def intent(error):
            return {"object": "payment_intent", "last_payment_error": error}

        def event(payment):
            previous = {"last_payment_error": {"decline_code": "stolen_card"}}
            return {"object": "event", "type": "payment_intent.payment_failed",
                    "data": {"object": payment, "previous_attributes": previous}}

        def report(signals=(), primary=None):
            return {"processor": "stripe", "api": "v1", "operation": "error",
                    "primary": primary, "signals": list(signals)}

        def add(label, body, want, *, explicit=False):
            request = {"processor": "stripe", "response": body}
            if explicit:
                request["operation"] = "error"
            self.cases.append((label, request, want))

        leaf = "error.decline_code"
        error = {
            "decline_code": "insufficient_funds", "code": "card_declined", "type": "card_error",
            "message": "private diagnostic", "payment_intent": intent({"decline_code": "lost_card"}),
        }
        decline = matched(leaf, "insufficient_funds")
        wrapper = signal("error.code", matched("error.code", "card_declined"))
        kind = signal("error.type", matched("error.type", "card_error"))
        known = report([signal(leaf, decline), wrapper, kind], decline)
        metadata = {"id": "synthetic-id", "request_id": "synthetic-request",
                    "type": "unrelatedLogMetadata", "metadata": {"code": "unrelated"}}
        add("direct API envelope", {"error": error}, known)
        add("API envelope with metadata", {"error": error, **metadata}, known)
        add("last confirmation on a retrieved intent", intent(error), known, explicit=True)
        add("retrieved intent with metadata", {**intent(error), **metadata}, known)
        add("failed snapshot event", event(intent(error)), known)
        add("read only the selected error", {**intent(error), "decline_code": "lost_card"}, known)
        add("nullable leaf", intent({**error, "decline_code": None}), report([wrapper, kind], wrapper["result"]))

        unknown = {"code": "future_code", "reason": "unknown", "dataVersion": VERSION}
        invalid = {"error": "invalid_input"}
        for value, result in [("future_code", unknown), (4, invalid)]:
            add(f"unresolved leaf {value!r}", event(intent({**error, "decline_code": value})),
                report([signal(leaf, result), wrapper, kind]))

        for label, body in [
            ("bare error", error),
            ("absent last error", {"object": "payment_intent"}),
            ("cleared last error", event(intent(None))),
            # Associative PHP decoding represents both empty JSON containers as [].
            ("empty decoded error object", intent({})),
            ("empty decoded error list", intent([])),
            ("error with diagnostics only", intent({"message": "private diagnostic", "param": "unrelated"})),
            ("wrong intent kind", {**intent(error), "object": "setup_intent"}),
            ("wrong event type", {**event(intent(error)), "type": "payment_intent.succeeded"}),
            ("missing event kind", {"type": "payment_intent.payment_failed", "data": {"object": intent(error)}}),
            ("wrong event object", event({**intent(error), "object": "charge"})),
            ("thin event", {"object": "v2.core.event", "type": "payment_intent.payment_failed",
                            "related_object": intent(error)}),
        ]:
            add(label, body, report())

        for label, body in [
            ("malformed last error", intent("private diagnostic")),
            ("malformed event error", event(intent(["private diagnostic"]))),
            ("API envelope mixed with intent", {**intent(error), "error": {"type": "api_error"}}),
            ("API envelope mixed with event", {**event(intent(error)), "error": {"type": "api_error"}}),
            ("API error on another resource", {"error": error, "object": "charge"}),
            ("API error alongside untagged event type", {"error": error, "type": "payment_intent.payment_failed"}),
            ("API error alongside untagged event data", {"error": error, "data": {"object": intent(error)}}),
            ("API error alongside untagged last error", {"error": error, "last_payment_error": None}),
            ("intent alongside event type", {**intent(error), "type": "payment_intent.payment_failed"}),
            ("intent alongside another event", {**intent(error), "type": "charge.failed", "data": {"object": {}}}),
            ("intent alongside event data", {**intent(error), "data": {"object": intent(error)}}),
            ("event alongside intent error", {**event(intent(error)), "last_payment_error": error}),
        ]:
            add(label, body, invalid)
        self.assert_inspections()

    def test_stripe_failed_charges(self):
        def matched(field, code):
            return {**PUBLISHED["stripe", "v1", field, code], "dataVersion": VERSION}

        def report(signals=(), primary=None):
            return {"processor": "stripe", "api": "v1", "operation": "error",
                    "primary": primary, "signals": list(signals)}

        def charge(outcome, failure_code="card_declined", details=None, **fields):
            return {"object": "charge", "status": "failed", "failure_code": failure_code,
                    "failure_message": "private diagnostic", "outcome": outcome,
                    "payment_method_details": details or {"type": "card", "card": {"brand": "visa"}}, **fields}

        def event(resource, kind="charge.failed"):
            return {"object": "event", "type": kind, "data": {
                "object": resource, "previous_attributes": {"outcome": {"reason": "stolen_card"}}}}

        def add(label, body, want):
            self.cases.append((label, {"processor": "stripe", "response": body}, want))

        issuer = {"type": "issuer_declined", "reason": "insufficient_funds", "advice_code": "try_again_later",
                  "network_status": "declined_by_network", "network_decline_code": "51",
                  "seller_message": "private diagnostic"}
        decline = signal("error.decline_code", matched("error.decline_code", "insufficient_funds"))
        declined = signal("error.code", matched("error.code", "card_declined"))
        later = signal("error.advice_code", matched("error.advice_code", "try_again_later"))
        known = report([decline, declined, later], decline["result"])
        add("failed card charge", charge(issuer), known)
        add("charge.failed event", event(charge(issuer)), known)
        add("charge without a failure code", charge(issuer, None), report([decline, later], decline["result"]))
        add("absent failure code", {key: value for key, value in charge(issuer).items() if key != "failure_code"},
            report([decline, later], decline["result"]))
        add("null reason", charge({**issuer, "reason": None}), report([declined, later], declined["result"]))

        expired = signal("error.decline_code", matched("error.decline_code", "expired_card"))
        expired_code = signal("error.code", matched("error.code", "expired_card"))
        add("advice outside a card_declined failure", charge(
            {**issuer, "reason": "expired_card", "advice_code": "confirm_card_data"}, "expired_card"),
            report([expired, expired_code], expired["result"]))
        unknown = {"reason": "unknown", "dataVersion": VERSION}
        invalid = {"error": "invalid_input"}
        # An unresolved first field leaves primary empty, as for a PaymentIntent error.
        add("unknown reason", charge({**issuer, "reason": "future_reason"}),
            report([signal("error.decline_code", {**unknown, "code": "future_reason"}), declined, later]))
        add("malformed reason", charge({**issuer, "reason": 4}),
            report([signal("error.decline_code", invalid), declined, later]))

        stop = {"type": "blocked", "reason": "highest_risk_level", "advice_code": "do_not_try_again",
                "network_status": "not_sent_to_network", "risk_level": "highest"}
        add("Radar block", charge(stop), report([declined], declined["result"]))
        add("Radar block event", event(charge(stop)), report([declined], declined["result"]))
        add("Adaptive Acceptance block", charge({**stop, "reason": "low_probability_of_authorization"}),
            report([declined], declined["result"]))
        incorrect = signal("error.code", matched("error.code", "incorrect_number"))
        add("invalid request", charge({"type": "invalid"}, "incorrect_number"), report([incorrect], incorrect["result"]))
        add("invalid request without a failure code", charge({"type": "invalid"}, None), report())

        provider = signal("error.code", matched("error.code", "payment_method_provider_decline"))
        for method, reason in [("klarna", "klarna_payment_canceled"), ("blik", "generic_decline")]:
            add(f"{method} reason stays outside the card decline codes",
                charge({**issuer, "reason": reason}, "payment_method_provider_decline", {"type": method, method: {}}),
                report([provider], provider["result"]))
        funds = signal("error.code", matched("error.code", "insufficient_funds"))
        add("bank debit failure", charge({"type": "issuer_declined", "reason": None}, "insufficient_funds",
                                         {"type": "us_bank_account", "us_bank_account": {}}),
            report([funds], funds["result"]))
        add("card-present reason", charge(issuer, details={"type": "card_present", "card_present": {}}),
            report([declined], declined["result"]))

        for label, body in [
            ("succeeded charge", {**charge({"type": "authorized"}, None), "status": "succeeded"}),
            ("pending charge", {**charge({"type": "authorized"}, None), "status": "pending"}),
            ("failed charge without an outcome", charge(None)),
            ("outcome without a type", charge({"reason": "insufficient_funds"})),
            # Associative PHP decoding represents both empty JSON containers as [].
            ("empty decoded outcome object", charge({})),
            ("empty decoded outcome list", charge([])),
            ("string payment method details", charge(issuer, details="card")),
            ("other charge event", event(charge(issuer), "charge.updated")),
            ("charge.failed event around another object", event({**charge(issuer), "object": "payment_intent"})),
            ("untagged charge.failed event", {"type": "charge.failed", "data": {"object": charge(issuer)}}),
            ("thin event", {"object": "v2.core.event", "type": "v1.charge.failed", "related_object": charge(issuer)}),
        ]:
            add(label, body, report())

        for label, body in [
            ("charge with an API error", {**charge(issuer), "error": {"type": "api_error"}}),
            ("charge with a null API error", {**charge(issuer), "error": None}),
            ("charge with a last payment error", {**charge(issuer), "last_payment_error": None}),
            ("charge with event data", {**charge(issuer), "data": {"object": {}}}),
            ("charge with an intent event type", {**charge(issuer), "type": "payment_intent.payment_failed"}),
            ("charge event with an API error", {**event(charge(issuer)), "error": {"type": "api_error"}}),
            ("charge event with a last payment error", {**event(charge(issuer)), "last_payment_error": None}),
        ]:
            add(label, body, invalid)
        self.assert_inspections()

    def test_required_operation(self):
        self.cases.append(("ambiguous operation", {"processor": "authorize.net", "response": {}}, {
            "error": "operation_required", "operations": ["transaction", "getTransactionDetails", "acceptJs"],
        }))
        self.assert_inspections()

    def test_dwolla_and_nacha_return_attribution(self):
        def cites_dwolla_failure_resource(source):
            url = urlsplit(source["url"])
            if url.hostname == "developers.dwolla.com":
                return url.path.rstrip("/") == "/docs/transfer-failures"
            return (url.hostname in {"github.com", "raw.githubusercontent.com"}
                    and url.path.lower().startswith("/dwolla/dwolla-openapi/")
                    and url.path.endswith("/specs/resources/transfers/retrieveTransferFailureReason.yml"))

        def assert_citation(row, prefixes):
            self.assertTrue(any(
                source["url"].startswith(prefixes) and re.search(rf"\b{row['code']}\b", source["quote"])
                for source in row["sources"]
            ), f"Missing {row['processor']} evidence for {row['code']}")

        for code, reason, action in [
            ("R01", "insufficient_funds", "check_status_first"),
            ("R18", "invalid_request", "fix_request"),
            ("R24", "duplicate", "check_status_first"),
            ("R80", "invalid_request", "fix_request"),
            ("R85", "invalid_request", "fix_request"),
        ]:
            nacha = {**INDEX["nacha", "ach", "returnCode", code], "dataVersion": VERSION}
            self.assertEqual((nacha["reason"], nacha["baseAction"]), (reason, action), code)
            assert_citation(nacha, ("https://www.nacha.org/", "https://github.com/moov-io/ach/blob/"))
            self.add_case(f"Nacha return {code}", "returnEntry", {"returnCode": code},
                          [signal("returnCode", nacha)], nacha, processor="nacha", api="ach")

            if code == "R01":
                dwolla = {**INDEX["dwolla", "ach-transfers", "code", code], "dataVersion": VERSION}
                self.assertEqual((dwolla["reason"], dwolla["baseAction"]), (reason, action), code)
                assert_citation(dwolla, "https://developers.dwolla.com/docs/transfer-failures#")
                primary = dwolla
            else:
                self.assertFalse(any(cites_dwolla_failure_resource(source) for source in nacha["sources"]),
                                 f"Dwolla's failure resource does not document {code}")
                dwolla = {"reason": "unknown", "code": code, "dataVersion": VERSION}
                primary = None
            self.add_case(f"Dwolla failure {code}", "failure", {"code": code},
                          [signal("code", dwolla)], primary, processor="dwolla", api="ach-transfers")
        self.assert_inspections()

    def test_braintree_optional_checks_and_advice(self):
        codes = {
            "avsPostalCodeResponseCode": "M", "avsStreetAddressResponseCode": "N",
            "avsErrorResponseCode": "E", "cvvResponseCode": "I", "merchantAdviceCode": "03",
        }

        def matched(field, code):
            return {**PUBLISHED["braintree", "node", field, code], "dataVersion": VERSION}

        status = matched("status", "processor_declined")
        invalid = {"error": "invalid_input"}
        for label, fields, other_signals in [
            ("missing", {}, []),
            ("empty", dict.fromkeys(codes, ""), []),
            ("null", dict.fromkeys(codes), []),
            ("malformed", dict.fromkeys(codes, False), [signal(field, invalid) for field in codes]),
            ("populated", codes, [signal(field, matched(field, code)) for field, code in codes.items()]),
            ("mixed", {"merchantAdviceCode": "03", "cvvResponseCode": " ", "avsErrorResponseCode": None,
                       "avsStreetAddressResponseCode": "", "avsPostalCodeResponseCode": "Z"},
             [signal("avsPostalCodeResponseCode", {"reason": "unknown", "code": "Z", "dataVersion": VERSION}),
              signal("cvvResponseCode", invalid), signal("merchantAdviceCode", matched("merchantAdviceCode", "03"))]),
        ]:
            body = {"transaction": {"status": status["code"], **fields}}
            self.add_case(label, "transaction", body, [signal("status", status), *other_signals], status,
                          processor="braintree", api="node")
        self.assert_inspections()

    def test_braintree_ach_return_code(self):
        def matched(field, code):
            return {**PUBLISHED["braintree", "node", field, code], "dataVersion": VERSION}

        status = matched("status", "settlement_declined")
        invalid = {"error": "invalid_input"}
        unlisted = {"reason": "unknown", "code": "R99", "dataVersion": VERSION}
        for label, code, signals in [
            ("return", "R01", [signal("achReturnCode", matched("achReturnCode", "R01"))]),
            ("unauthorized return", "R10", [signal("achReturnCode", matched("achReturnCode", "R10"))]),
            ("processor reject", "RJCT", [signal("achReturnCode", matched("achReturnCode", "RJCT"))]),
            ("return Braintree does not list", "R05", [signal("achReturnCode", matched("achReturnCode", "R05"))]),
            ("code Nacha does not define", "R99", [signal("achReturnCode", unlisted)]),
            ("null", None, []), ("empty", "", []), ("malformed", 1, [signal("achReturnCode", invalid)]),
        ]:
            # The reject reason is free text and is never looked up or echoed.
            body = {"transaction": {"status": "settlement_declined", "achReturnCode": code,
                                    "achRejectReason": "PRIVATE_TOKEN"}}
            self.add_case(label, "transaction", body, [signal("status", status), *signals], status,
                          processor="braintree", api="node")
        declined = matched("processorResponseCode", "2001")
        for blank in (None, ""):
            companions = dict.fromkeys(("gatewayRejectionReason", "processorSettlementResponseCode",
                                        "processorResponseType"), blank)
            self.add_case(f"partial reply with {blank!r} companions", "transaction",
                          {"processorResponseCode": "2001", **companions},
                          [signal("processorResponseCode", declined)], declined, processor="braintree", api="node")
        self.add_case("no return member", "transaction", {"transaction": {"status": "settlement_declined"}},
                      [signal("status", status)], status, processor="braintree", api="node")
        self.assert_inspections()

    def test_ach_event_and_error_codes(self):
        for processor, api, operation, field, codes in [
            ("plaid", "auth-get-2020-09-14", "authError", "error_code", ["INVALID_ACCESS_TOKEN"]),
            ("dwolla", "ach-failure-events", "event", "topic", ["customer_transfer_cancelled", "customer_bank_transfer_cancelled"]),
        ]:
            unknown = "FUTURE_CODE" if processor == "plaid" else "future_event"
            for code in [*codes, unknown]:
                result = dict(INDEX.get((processor, api, field, code), {"reason": "unknown", "code": code}), dataVersion=VERSION)
                self.add_case(code, operation, {field: code}, [signal(field, result)], result if code in codes else None,
                              processor=processor, api=api)
        self.assert_inspections()

    def test_plaid_response_shapes(self):
        errors, webhooks = "auth-get-2020-09-14", "auth-webhooks-2020-09-14"

        def known(api, field, code):
            return {**INDEX["plaid", api, field, code], "dataVersion": VERSION}

        def case(label, body, signals, primary=None, *, operation=None, api=errors, reads="authError"):
            request = {"processor": "plaid", "response": body}
            if operation:
                request["operation"] = operation
            self.cases.append((label, request, {"processor": "plaid", "api": api, "operation": reads,
                                                "primary": primary, "signals": signals}))

        login = known(errors, "error_code", "ITEM_LOGIN_REQUIRED")
        future = {"reason": "unknown", "code": "FUTURE_CODE", "dataVersion": VERSION}
        stored = {"error_type": "ITEM_ERROR", "error_code": "ITEM_LOGIN_REQUIRED", "error_message": "synthetic"}
        for operation in ("authError", None):
            suffix = " with the operation omitted" if operation is None else ""
            case("top-level error" + suffix, stored, [signal("error_code", login)], login, operation=operation)
            case("/item/get stored error" + suffix, {"item": {"item_id": "synthetic", "error": stored}, "request_id": "synthetic"},
                 [signal("error_code", login)], login, operation=operation)
            for item in ({"item_id": "synthetic", "error": None}, {"item_id": "synthetic"}):
                case(f"/item/get without a stored error{suffix} {sorted(item)}", {"item": item, "status": None}, [],
                     operation=operation)
            hook = {"webhook_type": "ITEM", "webhook_code": "ERROR", "item_id": "synthetic"}
            case("Item webhook" + suffix, {**hook, "error": stored}, [signal("error_code", login)], login, operation=operation)
            case("Item webhook with an unlisted code" + suffix, {**hook, "error": {"error_code": "FUTURE_CODE"}},
                 [signal("error_code", future)], operation=operation)
            # PHP decodes an empty JSON object as an empty list. Every client reads both as no stored error.
            for empty in ({"item": {}}, {"item": []}, {"item": {"error": []}}, {**hook, "error": []}):
                case(f"an empty Item error{suffix} {json.dumps(empty)}", empty, [], operation=operation)
            # Only the Item error webhook carries a stored Item error.
            for other in ({"webhook_type": "ITEM", "webhook_code": "PENDING_EXPIRATION"},
                          {"webhook_type": "TRANSACTIONS", "webhook_code": "ERROR"}):
                case(f"another webhook's error member{suffix} {other['webhook_type']}", {**other, "error": stored}, [],
                     operation=operation)
        for label, body in (("an error at both levels", {**stored, "item": {"error": stored}}),
                            ("two stored errors", {"webhook_type": "ITEM", "webhook_code": "ERROR", "error": stored,
                                                   "item": {"error": stored}}),
                            ("a stored error that is not an object", {"item": {"error": "ITEM_LOGIN_REQUIRED"}})):
            self.cases.append((label, {"processor": "plaid", "operation": "authError", "response": body},
                               {"error": "invalid_input"}))

        def auth(code, **members):
            return {"webhook_type": "AUTH", "webhook_code": code, "item_id": "synthetic", "account_id": "synthetic", **members}

        tagged = auth("AUTOMATICALLY_VERIFIED")
        for body in (tagged, json.dumps(tagged), {"webhook_type": "AUTH"}, {**tagged, **stored}):
            self.cases.append(("Auth webhook without an operation", {"processor": "plaid", "response": body},
                               {"error": "operation_required", "operations": ["authError", "authWebhook"]}))
        case("explicit error operation stays scoped to errors", tagged, [], operation="authError")
        self.cases.append(("malformed JSON does not select an operation",
                           {"processor": "plaid", "response": '{"webhook_type":"AUTH"'},
                           {"error": "invalid_input"}))

        def hook_case(label, body, signals, primary):
            case(label, body, signals, primary, operation="authWebhook", api=webhooks, reads="authWebhook")

        for code in ("AUTOMATICALLY_VERIFIED", "VERIFICATION_EXPIRED", "DEFAULT_UPDATE"):
            result = known(webhooks, "webhook_code", code)
            hook_case(code, auth(code), [signal("webhook_code", result)], result)
        sms = known(webhooks, "webhook_code", "SMS_MICRODEPOSITS_VERIFICATION")
        for status in ("MANUALLY_VERIFIED", "VERIFICATION_FAILED"):
            result = known(webhooks, "status", status)
            hook_case(status, auth("SMS_MICRODEPOSITS_VERIFICATION", status=status),
                      [signal("webhook_code", sms), signal("status", result)], result)
        # A missing or unlisted status leaves the verification unresolved.
        hook_case("SMS verification without a status", auth("SMS_MICRODEPOSITS_VERIFICATION"), [signal("webhook_code", sms)], sms)
        unlisted = {"reason": "unknown", "code": "FUTURE_STATUS", "dataVersion": VERSION}
        hook_case("SMS verification with an unlisted status", auth("SMS_MICRODEPOSITS_VERIFICATION", status="FUTURE_STATUS"),
                  [signal("webhook_code", sms), signal("status", unlisted)], sms)
        code = {"reason": "unknown", "code": "FUTURE_CODE", "dataVersion": VERSION}
        hook_case("unlisted Auth webhook", auth("FUTURE_CODE"), [signal("webhook_code", code)], None)
        for label, body in (("another product's webhook with the same code",
                             {"webhook_type": "TRANSACTIONS", "webhook_code": "DEFAULT_UPDATE", "new_transactions": 3}),
                            ("webhook without a type", {"webhook_code": "AUTOMATICALLY_VERIFIED"}),
                            ("webhook type in another case", {"webhook_type": "auth", "webhook_code": "DEFAULT_UPDATE"})):
            self.cases.append((label, {"processor": "plaid", "operation": "authWebhook", "response": body},
                               {"error": "invalid_input"}))
        self.assert_inspections()

    def test_authorizenet_wire_values(self):
        add = self.add_case
        reason = "transaction.responseReasonCode"
        status = "transactionResponse.responseCode"
        message = "messages.message[].code"
        result_code = "messages.resultCode"
        tx_error = "transactionResponse.errors[].errorCode"
        tx_message = "transactionResponse.messages[].code"
        invalid = {"error": "invalid_input"}
        expired = published(reason, "8")
        for raw, want in [
            (8, expired), (8.0, expired), ("8", expired),
            ("08", {"reason": "unknown", "code": "08", "dataVersion": VERSION}),
            (True, invalid), (8.5, invalid), (2**53, invalid),
        ]:
            add(f"report reason {raw!r}", "getTransactionDetails",
                {"transaction": {"responseReasonCode": raw}}, [signal(reason, want)])
        for key, code in (("AVSResponse", "X"), ("cardCodeResponse", "M"), ("CAVVResponse", "2")):
            field = "transaction." + key
            add(field, "getTransactionDetails", {"transaction": {key: code}}, [signal(field, published(field, code))])
        for errors in ({"errorCode": "8"}, [{"errorCode": "8"}]):
            leaf = published(tx_error, "8")
            add("expired at submission", "transaction", {"transactionResponse": {"responseCode": "3", "errors": errors}},
                [signal(status, published(status, "3")), signal(tx_error, leaf, 0)], leaf)
        add("absent report reason", "getTransactionDetails", {"transaction": {}}, [])

        error = published(message, "E00007")
        add("singleton API error", "transaction",
            {"messages": {"resultCode": "Error", "message": {"code": "E00007"}}},
            [signal(message, error, 0), signal(result_code, published(result_code, "Error"))], error)
        leaves = {"errors": {"errorCode": "27"}, "messages": {"code": "310"}}
        leaf_signals = [signal(tx_error, published(tx_error, "27"), 0),
                        signal(tx_message, published(tx_message, "310"), 0)]
        add("singleton transaction details", "transaction", {"transactionResponse": leaves}, leaf_signals)
        declined = published(status, "2")
        add("status and singleton details", "transaction",
            {"transactionResponse": {"responseCode": "2", **leaves}},
            [signal(status, declined), *leaf_signals], published(tx_error, "27"))
        add("sparse array with unknown and mapped errors", "transaction",
            {"transactionResponse": {"errors": [{}, {"errorCode": "9999"}, {"errorCode": "27"}]}},
            [signal(tx_error, {"reason": "unknown", "code": "9999", "dataVersion": VERSION}, 1),
             signal(tx_error, published(tx_error, "27"), 2)])
        add("numeric transaction status", "transaction", {"transactionResponse": {"responseCode": 4}},
            [signal(status, invalid)])

        optional = ("avsResultCode", "cvvResultCode", "cavvResultCode")
        for raw in ("", None, " "):
            fields = {field: raw for field in optional}
            signals = [signal(f"transactionResponse.{field}", invalid) for field in optional] if raw == " " else []
            add(f"verification fields {raw!r}", "transaction", {"transactionResponse": fields}, signals)
        add("Square requires an array", "error", {"errors": {"code": "CARD_DECLINED"}},
            [signal("errors[].code", invalid, 0), signal("errors[].category", invalid, 0)],
            processor="square", api="v2")
        self.assert_inspections()

    def test_raw_verification_context(self):
        status_field = "transactionResponse.responseCode"
        for code, avs, leaf in (("2", "Y", "27"), ("4", "A", None), ("3", 35, None),
                                ("4", "Q", None), ("4", "", None), ("1", "N", None)):
            status = published(status_field, code)
            transaction = {"responseCode": code, "avsResultCode": avs}
            body = {"transactionResponse": transaction}
            primary = status
            signals = [signal(status_field, status)]
            if code == "1":
                body["messages"] = {"resultCode": "Ok"}
                signals.append(signal("messages.resultCode", published("messages.resultCode", "Ok")))
            if leaf:
                transaction["errors"] = [{"errorCode": leaf}]
                primary = published(self.leaf, leaf)
                signals.append(signal(self.leaf, primary, 0))
            if avs != "":
                if avs == "Q":
                    observed = {"reason": "unknown", "code": avs, "dataVersion": VERSION}
                elif isinstance(avs, str):
                    observed = published(self.avs_field, avs)
                else:
                    observed = {"error": "invalid_input"}
                signals.append(signal(self.avs_field, observed))
            self.add_case(f"{code} with AVS {avs!r}", "transaction", body, signals, primary)
        request = {"processor": "nacha", "response": {"returnCode": "R01"}}
        for key, val in (("code", "R01"), ("field", "returnCode"), ("api", "ach"), ("avs", "Y")):
            self.cases.append((f"mixed {key}", {**request, key: val}, {"error": "invalid_input"}))
        self.assert_inspections()

    def test_authorizenet_transaction_detail_primary(self):
        status = "transactionResponse.responseCode"
        detail = "transactionResponse.errors[].errorCode"
        wrapper = "messages.resultCode"
        invalid = {"error": "invalid_input"}
        unknown = {"code": "9999", "reason": "unknown", "dataVersion": VERSION}

        for label, outer, codes, chosen in [
            ("one specific decline", "2", ["27"], "27"),
            ("one specific transaction error", "3", ["154"], "154"),
            ("repeated identical detail", "2", ["27", "27"], "27"),
            ("generic before specific", "3", ["153", "27"], "27"),
            ("specific before generic", "3", ["27", "153"], "27"),
            ("generic details only", "3", ["2", "153", "261"], None),
            ("no details", "2", [], None),
            ("different specific causes", "2", ["27", "11"], None),
            ("different codes with the same reason", "3", ["154", "2001"], None),
            ("unknown before specific", "2", ["9999", "27"], None),
            ("unknown after specific", "2", ["27", "9999"], None),
            ("invalid after specific", "3", ["154", 27], None),
            ("held for review", "4", ["27"], None),
            ("confirmed approval", "1", ["27"], None),
            ("missing transaction status", None, ["27"], None),
        ]:
            transaction = {"errors": [{"errorCode": value} for value in codes]}
            body = {"transactionResponse": transaction}
            signals = []
            primary = None
            if outer is not None:
                transaction["responseCode"] = outer
                primary = published(status, outer)
                signals.append(signal(status, primary))
            if outer == "1":
                body["messages"] = {"resultCode": "Ok"}
                signals.append(signal(wrapper, published(wrapper, "Ok")))
            for index, value in enumerate(codes):
                if isinstance(value, int):
                    row = invalid
                elif value == "9999":
                    row = unknown
                else:
                    row = published(detail, value)
                signals.append(signal(detail, row, index))
            if chosen is not None:
                primary = published(detail, chosen)
            self.add_case(label, "transaction", body, signals, primary)

        declined = published(status, "2")
        outer_signal = signal(status, declined)
        second = signal(detail, published(detail, "27"), 1)
        for missing in ({}, {"errorText": "Other error"}):
            body = {"transactionResponse": {"responseCode": "2", "errors": [missing, {"errorCode": "27"}]}}
            self.add_case(f"omitted error code in {missing!r}", "transaction", body,
                          [outer_signal, second], declined)

        malformed = {"transactionResponse": {"responseCode": "2", "errors": [[], {"errorCode": "27"}]}}
        self.add_case("empty array slot in raw JSON", "transaction", json.dumps(malformed),
                      [outer_signal, signal(detail, invalid, 0), second], declined)

        # Associative PHP decoding turns both {} and [] into []. Preserve its known
        # diagnostics, and require the same conservative primary in every client.
        request = {"processor": "authorize.net", "operation": "transaction", "response": malformed}
        for client, command in client_commands("inspect").items():
            with self.subTest(client=client, case="decoded empty array slot"):
                signals = [outer_signal]
                if client != "PHP":
                    signals.append(signal(detail, invalid, 0))
                signals.append(second)
                want = {"processor": "authorize.net", "api": "json", "operation": "transaction",
                        "primary": declined, "signals": signals}
                self.assertEqual(client_results(command, [request], ROOT), [want])

        leaf = signal(detail, published(detail, "27"), 0)
        for raw, result in [(2, invalid), ("02", {"code": "02", "reason": "unknown", "dataVersion": VERSION})]:
            body = {"transactionResponse": {"responseCode": raw, "errors": {"errorCode": "27"}}}
            self.add_case(f"unresolved status {raw!r}", "transaction", body, [signal(status, result), leaf])

        message = "messages.message[].code"
        request_error = published(message, "E00027")
        body = {"messages": {"resultCode": "Error", "message": {"code": "E00027"}},
                "transactionResponse": {"responseCode": "1", "errors": {"errorCode": "27"}}}
        self.add_case("guarded approval leaves request error primary", "transaction", body,
                      [signal(message, request_error, 0), signal(wrapper, published(wrapper, "Error")),
                       signal(status, invalid), leaf], request_error)
        self.assert_inspections()

    def test_authorizenet_reporting_envelopes(self):
        add = self.add_case
        report = "getTransactionDetails"
        wrapper = "getTransactionDetailsResponse"
        create = "createTransactionResponse"
        message = "messages.message[].code"
        result_code = "messages.resultCode"
        status = "transaction.transactionStatus"
        reason = "transaction.responseReasonCode"
        info = published(message, "I00001")
        auth_error = published(message, "E00007")
        error = published(result_code, "Error")
        approved = published(status, "authorizedPendingCapture")
        stored = {"transaction": {"transactionStatus": "authorizedPendingCapture", "responseReasonCode": 1}}
        stored_signals = [signal(status, approved), signal(reason, published(reason, "1"))]
        ok = {"messages": {"resultCode": "Ok", "message": {"code": "I00001"}}}
        failure = {"messages": {"resultCode": "Error", "message": {"code": "E00007"}}}
        ok_signals = [signal(message, info, 0), signal(result_code, published(result_code, "Ok"))]
        error_signals = [signal(message, auth_error, 0), signal(result_code, error)]

        add("report without envelope", report, stored, stored_signals, approved)
        add("wrapped successful report", report, {wrapper: {**ok, **stored}},
            [*stored_signals, *ok_signals], approved)
        add("request succeeded without a transaction", report, ok, ok_signals)
        add("successful report without a message code", report,
            {**stored, "messages": {"resultCode": "Ok", "message": {"code": None}}},
            [*stored_signals, ok_signals[1]], approved)
        for name in (None, wrapper, "ErrorResponse"):
            body = {**failure, **stored}
            add(f"failed report with stored approval ({name})", report, {name: body} if name else body,
                [*error_signals, *stored_signals], auth_error)
        add("error envelope without report data", report, {"ErrorResponse": failure}, error_signals, auth_error)
        add("failed report without a detail", report, {**stored, "messages": {"resultCode": "Error"}},
            [signal(result_code, error), *stored_signals], error)
        for details, signals in [
            ({"code": "E99999"}, [signal(message, {"code": "E99999", "reason": "unknown", "dataVersion": VERSION}, 0)]),
            ({"code": 7}, [signal(message, {"error": "invalid_input"}, 0)]),
            ({"code": None}, [signal(message, {"error": "invalid_input"}, 0)]),
            ({"code": ""}, [signal(message, {"error": "invalid_input"}, 0)]),
            ({"code": "I00001"}, [signal(message, info, 0)]),
            ([{}, {"code": "E00007"}, {"code": "E00003"}],
             [signal(message, auth_error, 1), signal(message, published(message, "E00003"), 2)]),
        ]:
            body = {**stored, "messages": {"resultCode": "Error", "message": details}}
            add(f"detail cannot resolve the failed report ({details})", report, body,
                [*signals, signal(result_code, error), *stored_signals])

        tx_status = "transactionResponse.responseCode"
        held = published(tx_status, "4")
        transaction = {"transactionResponse": {"responseCode": "4"}}
        add("wrapped transaction", "transaction", {create: transaction}, [signal(tx_status, held)], held)
        add("generic transaction error", "transaction", {"ErrorResponse": failure}, error_signals, auth_error)

        contradictory = {"messages": {"resultCode": "Error", "message": {"code": "I00001"}}}
        contradictory_signals = [signal(message, info, 0), signal(result_code, error)]
        for wrap in (None, create, "ErrorResponse"):
            body = {wrap: contradictory} if wrap else contradictory
            add(f"transaction failure with success message {wrap}", "transaction", body, contradictory_signals)
        held = published("transactionResponse.responseCode", "4")
        add("a hold remains primary on a contradictory message", "transaction",
            {**contradictory, "transactionResponse": {"responseCode": "4"}},
            [signal("transactionResponse.responseCode", held), *contradictory_signals], held)
        malformed = {"messages": {"resultCode": "Error", "message": [[], {"code": "E00007"}]}}
        add("raw JSON preserves a malformed message slot", report, json.dumps(malformed),
            [signal(message, {"error": "invalid_input"}, 0), signal(message, auth_error, 1),
             signal(result_code, error)])

        for operation, label, body in [
            (report, "missing status", {"messages": {}}),
            (report, "null envelope", {"messages": None}),
            (report, "wrong status spelling", {"messages": {"resultCode": "OK"}}),
            (report, "status of wrong type", {"messages": {"resultCode": ["Error"]}}),
            (report, "wrong operation wrapper", {create: failure}),
            ("transaction", "wrong operation wrapper", {wrapper: failure}),
            (report, "mixed wrapper and flat record", {wrapper: failure, **stored}),
            ("transaction", "mixed operation wrappers", {create: transaction, "ErrorResponse": failure}),
            (report, "nested wrapper", {wrapper: {"ErrorResponse": failure}}),
            (report, "invalid inner body", {wrapper: False}),
            (report, "generic wrapper claims success", {"ErrorResponse": ok}),
            ("transaction", "generic wrapper lacks discriminator", {"ErrorResponse": transaction}),
        ]:
            request = {"processor": "authorize.net", "operation": operation, "response": body}
            self.cases.append((label, request, {"error": "invalid_input"}))
        self.assert_inspections()


class InspectionBatch(unittest.TestCase):
    def test_python_reads_each_metadata_file_once(self):
        script = """import sys
from collections import Counter
from pathlib import Path
sys.path.insert(0, 'clients/python')
from decline import decide, inspect, inspect_many, detect_and_inspect

read = Path.read_text
reads = Counter()
def record(path, *args, **kwargs):
    reads[path.name] += 1
    return read(path, *args, **kwargs)
Path.read_text = record

body = {"transactionResponse": {"responseCode": "4", "avsResultCode": "Y"}}
request = {"processor": "authorize.net", "operation": "transaction", "response": body}
for _ in range(5):
    assert inspect(request)["primary"]["reason"] == "held_for_review"
    assert inspect_many([request])[0]["operation"] == "transaction"
    assert detect_and_inspect(body)["detectedOperation"] == "authorizeNet.transaction"
    assert decide(request)["primaryDecision"]["usedContext"] == ["avs"]
assert reads == {"operations.json": 1, "decision-context.json": 1}, reads
"""
        subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT, check=True, timeout=10)

    def test_python_pins_exactly_one_snapshot(self):
        script = """import sys
sys.path.insert(0, 'clients/python')
import decline
read = decline._catalog
calls = []
decline._catalog = lambda: (calls.append(None), read())[1]
request = {"processor": "authorize.net", "operation": "transaction",
           "response": {"transactionResponse": {"responseCode": "4"}}}
matches = decline.inspect_many([request, None, request])
assert len(calls) == 1
matches[0]["primary"]["sources"][0]["quote"] = "changed"
assert matches[2]["primary"]["sources"][0]["quote"] != "changed"
"""
        subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT, check=True, timeout=10)

    def test_batch_keeps_order_and_isolates_errors(self):
        requests = [
            {"processor": "authorize.net", "operation": "transaction",
             "response": {"transactionResponse": {"responseCode": "4"}}},
            None,
            {"processor": "authorize.net", "response": {}},
            {"processor": "square", "operation": "error",
             "response": {"errors": [{"code": "CARD_DECLINED"}, {"code": "FUTURE_CODE"}]}},
        ]
        reference = client_results(client_commands("inspect")["JavaScript"], requests, ROOT)
        self.assertEqual(reference[0]["primary"]["reason"], "held_for_review")
        self.assertEqual(reference[1]["error"], "invalid_input")
        self.assertEqual(reference[2]["error"], "operation_required")
        self.assertEqual(len(reference[3]["signals"]), 2)
        invalid = {"error": "invalid_input"}
        inputs = [requests, [], None, "text", {"items": requests}, {"2": requests[0]}]
        expected = [reference, [], invalid, invalid, invalid, invalid]
        for language, command in client_commands("inspectBatch").items():
            with self.subTest(language=language):
                self.assertEqual(client_results(command, inputs, ROOT), expected)


class InspectionBoundary(unittest.TestCase):
    def test_python_advice_uses_the_same_item_access_as_the_primary_code(self):
        script = """import sys
sys.path.insert(0, 'clients/python')
from decline import decide, decline

class CardError(dict):
    def __getitem__(self, key):
        return self.projected if key == "code" else super().__getitem__(key)

for stored, projected in [("expired_card", "card_declined"), ("card_declined", "expired_card")]:
    error = CardError(type="card_error", code=stored, advice_code="do_not_try_again")
    error.projected = projected
    body = {"error": error}
    decision = decide({"processor": "stripe", "response": body})
    advice = decline.stripe.error(body, field="error.advice_code")
    assert decision["report"]["primary"]["code"] == projected
    if projected == "card_declined":
        assert decision["stops"] == [{"signalIndex": 2, "action": "stop"}]
        assert advice["baseAction"] == "stop"
    else:
        assert decision["stops"] == []
        assert advice == {"error": "invalid_input"}
"""
        subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT, timeout=10, check=True)

    def test_single_result_stripe_helper_still_takes_an_api_error(self):
        charge = {"object": "charge", "status": "failed", "failure_code": "card_declined",
                  "outcome": {"type": "issuer_declined", "reason": "insufficient_funds", "advice_code": "try_again_later"},
                  "payment_method_details": {"type": "card", "card": {}}}
        inputs = [charge, {"object": "event", "type": "charge.failed", "data": {"object": charge}}]
        scripts = {
            "JavaScript": ["node", "--input-type=module", "-e",
                           "import {decline} from '@pwngh/decline'; import {readFileSync} from 'node:fs';"
                           "const fields = [undefined, 'error.decline_code', 'error.code', 'error.advice_code'];"
                           "console.log(JSON.stringify(JSON.parse(readFileSync(0, 'utf8')).flatMap(body => fields.map(field =>"
                           "  field ? decline.stripe.error(body, {field}) : decline.stripe.error(body)))));"],
            "Python": [sys.executable, "-B", "-c",
                       "import json, sys; sys.path.insert(0, 'clients/python'); from decline import decline;"
                       "fields = [None, 'error.decline_code', 'error.code', 'error.advice_code'];"
                       "print(json.dumps([decline.stripe.error(body, field=field) if field else decline.stripe.error(body)"
                       " for body in json.load(sys.stdin) for field in fields]))"],
        }
        for mode in ("assoc", "object"):
            scripts[f"PHP {mode}"] = ["php", "-r", r"require 'clients/php/decline.php';"
                                      r"$inputs = json_decode(stream_get_contents(STDIN), $argv[1] === 'assoc', 512, JSON_THROW_ON_ERROR);"
                                      r"$out = [];"
                                      r"foreach ($inputs as $body) { foreach ([null, 'error.decline_code', 'error.code', 'error.advice_code'] as $field) {"
                                      r"  $out[] = $field === null ? \Decline\decline()->stripe->error($body)"
                                      r"    : \Decline\decline()->stripe->error($body, ['field' => $field]); } }"
                                      r"echo json_encode($out, JSON_THROW_ON_ERROR);", mode]
        for language, command in scripts.items():
            with self.subTest(language=language):
                self.assertEqual(client_results(command, inputs, ROOT), [{"error": "invalid_input"}] * 8)

    def test_batch_limit_and_hostile_keys(self):
        for language, command in client_commands("inspectBatch").items():
            with self.subTest(language=language):
                invalid = {"error": "invalid_input"}
                requests = [{"processor": "stripe", "response": {"error": {"prototype": {}}}}, None]
                cases = [[None] * 1000, [None] * 1001, requests]
                self.assertEqual(client_results(command, cases, ROOT), [[invalid] * 1000, invalid, [invalid, invalid]])

    def test_local_catalog_pins(self):
        contents = (ROOT / "data/catalog.json").read_bytes()
        sha = sha256(contents).hexdigest()
        sha_long = sha384(contents).hexdigest()
        py = """import sys
sys.path.insert(0, 'clients/python')
import decline
sha = sys.argv[1]
failed = {"error": "catalog_integrity_failed"}
assert decline.processors(expected_catalog_sha256=sha)
assert decline.inspect_many([], expected_catalog_sha256=sha) == []
assert decline.inspect_many([], expected_catalog_sha256="0" * 64) == failed
assert decline.detect_and_inspect({}, expected_catalog_sha256=None) == failed
assert decline.inspect_many(type("CustomList", (list,), {})()) == {"error": "invalid_input"}
assert decline.detect_and_inspect(type("CustomDict", (dict,), {})()) == {"error": "invalid_input"}
"""
        php = r"""require 'clients/php/decline.php';
$sha = $argv[1];
$failed = ['error' => 'catalog_integrity_failed'];
if (!array_is_list(Decline\processors(['expectedCatalogSha256' => $sha]))) exit(1);
if (Decline\inspectBatch([], ['expectedCatalogSha256' => $sha]) !== []) exit(2);
if (Decline\inspectBatch([], ['expectedCatalogSha256' => str_repeat('0', 64)]) !== $failed) exit(3);
if (Decline\detectAndInspect(new stdClass, ['expectedCatalogSha256' => null]) !== $failed) exit(4);
if (Decline\inspectBatch(new ArrayObject([])) !== ['error' => 'invalid_input']) exit(5);
if (Decline\detectAndInspect(new class extends stdClass {}) !== ['error' => 'invalid_input']) exit(6);
"""
        env = {**os.environ, "DECLINE_CATALOG_SHA256": sha.upper(), "DECLINE_CATALOG_SHA384": sha_long}
        for command in ([sys.executable, "-B", "-c", py, sha], ["php", "-r", php, sha]):
            with self.subTest(language=command[0]):
                subprocess.run(command, env=env, cwd=ROOT, timeout=10, check=True)
        env["DECLINE_CATALOG_SHA384"] = ""
        for language, command in client_commands("detectAndInspect").items():
            with self.subTest(language=language):
                result = subprocess.run(command, env=env, cwd=ROOT, input="[{}]", text=True,
                                        capture_output=True, timeout=10, check=True)
                self.assertEqual(json.loads(result.stdout), [{"error": "catalog_integrity_failed"}])


class InspectionDetection(unittest.TestCase):
    def test_stripe_error_sources_require_their_own_object_kind(self):
        error = {"last_payment_error": {"decline_code": "lost_card"}}
        intent = {"object": "payment_intent", **error}
        event = {"type": "payment_intent.payment_failed", "data": {"object": intent}}
        plaid = {"webhook_type": "AUTH", "webhook_code": "AUTOMATICALLY_VERIFIED"}
        unrecognized = [error, {**error, "object": "setup_intent"}, event, {**event, "object": "charge"},
                        {"object": "payment_intent", "last_payment_error": None}]
        cases = [*unrecognized, {**intent, "error": {"type": "api_error"}}, {**intent, **plaid}]
        expected = [{"error": "unrecognized_operation"} for _ in unrecognized] + [
            {"error": "invalid_input", "detectedOperation": "stripe.error"},
            {"error": "ambiguous_operation", "candidates": ["plaid.authWebhook", "stripe.error"]},
        ]
        for language, command in client_commands("detectAndInspect").items():
            with self.subTest(language=language):
                self.assertEqual(client_results(command, cases, ROOT), expected)

    def test_failed_charges_and_return_resources_detection(self):
        charge = {"object": "charge", "status": "failed", "failure_code": "card_declined",
                  "outcome": {"type": "issuer_declined", "reason": "insufficient_funds"},
                  "payment_method_details": {"type": "card", "card": {"brand": "visa"}}}
        failure = {"_links": {"self": {"href": "https://api-sandbox.dwolla.com/transfers/synthetic-id/failure"}},
                   "code": "R01", "description": "Insufficient Funds"}
        entry = {"returnCode": "R01", "traceNumber": "091000019999999"}
        detected = [
            ("stripe.error", charge),
            ("stripe.error", {"object": "event", "type": "charge.failed", "data": {"object": charge}}),
            ("stripe.error", {**charge, "outcome": {"type": "blocked", "reason": "highest_risk_level"}}),
            ("dwolla.failure", failure),
            ("dwolla.failure", {**failure, "_links": {"self": {
                "href": "https://api.dwolla.com/transfers/synthetic-id/failure", "resource-type": "failure"}}}),
            ("dwolla.failure", {**failure, "code": "R99"}),
            ("nacha.returnEntry", entry),
            ("nacha.returnEntry", {"id": "", "typeCode": "99", **entry, "originalTrace": "091000010000001"}),
        ]
        bindings = json.loads((ROOT / "clients/operations.json").read_bytes())
        for name, body in detected:
            processor, operation = bindings[name]["processor"], name.split(".")[1]
            explicit = client_results(client_commands("inspect")["JavaScript"],
                                      [{"processor": processor, "operation": operation, "response": body}], ROOT)[0]
            self.assertTrue(explicit["signals"], name)
            for language, command in client_commands("detectAndInspect").items():
                with self.subTest(language=language, operation=name):
                    self.assertEqual(client_results(command, [body], ROOT), [{**explicit, "detectedOperation": name}])

        # A Clover Ecommerce charge has the same tags, with a string payment_method_details or none.
        clover = {**charge, "payment_method_details": "card"}
        unrecognized = [
            {**charge, "status": "succeeded"}, {**charge, "outcome": None}, {**charge, "object": "Charge"},
            {**charge, "outcome": {"type": "invalid"}, "failure_code": None},
            {"object": "event", "type": "charge.updated", "data": {"object": charge}},
            clover, {key: value for key, value in clover.items() if key != "payment_method_details"},
            {"object": "event", "type": "charge.failed", "data": {"object": clover}},
            {**charge, "payment_method_details": {}},
            {"object": "charge", "status": "failed", "failure_code": "insufficient_fund", "failure_message": "x"},
            {"object": "charge", "paid": False, "failure_code": "card_declined", "failure_message": "x"},
            {"code": "R01", "description": "Insufficient Funds"},
            {**failure, "_links": {"self": {"href": "https://example.test/transfers/synthetic-id/failure"}}},
            {**failure, "_links": {"self": {"href": "https://api.dwolla.com/transfers/synthetic-id"}}},
            {**failure, "_links": {"self": {"href": "https://api.dwolla.com/funding-sources/synthetic-id/failure"}}},
            {**failure, "_links": {"self": {"href": failure["_links"]["self"]["href"] + "\n"}}},
            {**failure, "code": "AC04"}, {**failure, "code": "R01\n"}, {**failure, "description": None},
            {"_links": {"self": {"href": "https://api.dwolla.com/funding-sources/synthetic-id/micro-deposits"}},
             "status": "failed", "failure": {"code": "R03", "description": "No Account"}},
            {"returnCode": "R01"}, {"returnCode": "R1", "traceNumber": "1"}, {"returnCode": "R01\n", "traceNumber": "1"},
            {"returnCode": "R\u0660\u0661", "traceNumber": "1"}, {"returnCode": "R01", "traceNumber": None},
            {"returnCode": "1104", "returnMessage": "Merchant not found.", "traceNumber": "123456"},
            {"typeCode": "98", "changeCode": "C01", "traceNumber": "091000019999999"},
        ]
        for language, command in client_commands("detectAndInspect").items():
            with self.subTest(language=language):
                self.assertEqual(client_results(command, unrecognized, ROOT),
                                 [{"error": "unrecognized_operation"}] * len(unrecognized))

        mixed = [{**charge, "error": {"type": "api_error"}}, {**charge, "last_payment_error": None},
                 {**failure, **entry}]
        expected = [{"error": "invalid_input", "detectedOperation": "stripe.error"}] * 2 + [
            {"error": "ambiguous_operation", "candidates": ["dwolla.failure", "nacha.returnEntry"]}]
        for language, command in client_commands("detectAndInspect").items():
            with self.subTest(language=language, case="mixed"):
                self.assertEqual(client_results(command, mixed, ROOT), expected)

    def test_nested_errors_need_a_projected_signal_for_detection(self):
        stripe = {"processor": "stripe", "api": "v1", "operation": "error"}
        plaid = {"processor": "plaid", "api": "auth-get-2020-09-14", "operation": "authError"}
        invalid = {"error": "invalid_input"}
        future = {"reason": "unknown", "code": "future_code", "dataVersion": VERSION}
        stored = {"item": {"error": {"error_code": "FUTURE_CODE"}}}
        hook = {"webhook_type": "ITEM", "webhook_code": "ERROR"}

        def intent(error):
            return {"object": "payment_intent", "last_payment_error": error}

        def event(error):
            return {"object": "event", "type": "payment_intent.payment_failed", "data": {
                "object": intent(error), "previous_attributes": {"last_payment_error": {"decline_code": "lost_card"}}}}

        cases = [
            (stripe, intent({}), []),
            (stripe, event([]), []),
            (stripe, event({"message": "private", "code": None, "decline_code": None}), []),
            (plaid, {"item": {"error": {}}}, []),
            (plaid, {**hook, "error": {"message": "private"}}, []),
            (stripe, intent({"type": None}), [signal("error.type", invalid)]),
            (stripe, event({"decline_code": 4}), [signal("error.decline_code", invalid)]),
            (plaid, {**hook, "error": {"error_code": None}}, [signal("error_code", invalid)]),
            (plaid, stored, [signal("error_code", {**future, "code": "FUTURE_CODE"})]),
            (stripe, {**intent({"code": "future_code"}), "item": {"error": {"message": "metadata"}}},
             [signal("error.code", future)]),
        ]
        explicit = [{"processor": op["processor"], "operation": op["operation"], "response": body}
                    for op, body, _ in cases]
        reports = [{**op, "primary": None, "signals": signals} for op, _, signals in cases]
        inputs = [body for _, body, _ in cases]
        detected = [{**r, "detectedOperation": r["processor"] + "." + r["operation"]}
                    if r["signals"] else {"error": "unrecognized_operation"} for r in reports]
        inputs.append({**intent({"decline_code": 4}), **stored})
        detected.append({"error": "ambiguous_operation", "candidates": ["plaid.authError", "stripe.error"]})
        for method, requests, expected in [("inspect", explicit, reports), ("detectAndInspect", inputs, detected)]:
            for language, command in client_commands(method).items():
                with self.subTest(language=language, method=method):
                    self.assertEqual(client_results(command, requests, ROOT), expected)

    def test_detected_matches_equal_explicit_inspection(self):
        held = {"transactionResponse": {"responseCode": "4"}}
        inputs = [
            ("authorizeNet.transaction", "authorize.net", {"createTransactionResponse": held}),
            ("authorizeNet.getTransactionDetails", "authorize.net",
             {"getTransactionDetailsResponse": {"transaction": {"transactionStatus": "settledSuccessfully"}}}),
            ("stripe.error", "stripe", {"object": "payment_intent",
                                        "last_payment_error": {"decline_code": "insufficient_funds"}}),
            ("stripe.error", "stripe", {"object": "event", "type": "payment_intent.payment_failed", "data": {"object": {
                "object": "payment_intent", "last_payment_error": {"decline_code": "insufficient_funds"}}}}),
            ("affiniPay.charge", "affinipay", {"type": "transaction.failed", "data": {
                "type": "CHARGE", "status": "FAILED", "failure_code": "card_declined"}}),
            ("square.error", "square", {"errors": [{"category": "PAYMENT_METHOD_ERROR", "code": "CARD_DECLINED"}]}),
            ("plaid.authError", "plaid", {"error_type": "ITEM_ERROR", "error_code": "ITEM_LOGIN_REQUIRED"}),
            ("plaid.authError", "plaid", {"item": {"error": {"error_type": "ITEM_ERROR", "error_code": "ITEM_LOGIN_REQUIRED"}}}),
            ("plaid.authError", "plaid", {"webhook_type": "ITEM", "webhook_code": "ERROR",
                                          "error": {"error_type": "ITEM_ERROR", "error_code": "ITEM_LOGIN_REQUIRED"}}),
            ("plaid.authWebhook", "plaid", {"webhook_type": "AUTH", "webhook_code": "SMS_MICRODEPOSITS_VERIFICATION",
                                            "status": "VERIFICATION_FAILED"}),
            ("stripe.error", "stripe", {"object": "charge", "status": "failed", "failure_code": "card_declined",
                                        "outcome": {"type": "issuer_declined", "reason": "insufficient_funds"},
                                        "payment_method_details": {"type": "card", "card": {}}}),
            ("stripe.error", "stripe", {"object": "event", "type": "charge.failed", "data": {"object": {
                "object": "charge", "status": "failed", "failure_code": "card_declined",
                "outcome": {"type": "blocked", "reason": "highest_risk_level"},
                "payment_method_details": {"type": "card", "card": {}}}}}),
            ("dwolla.failure", "dwolla", {"_links": {"self": {"href": "https://api.dwolla.com/transfers/synthetic-id/failure"}},
                                          "code": "R01", "description": "Insufficient Funds"}),
            ("nacha.returnEntry", "nacha", {"returnCode": "R10", "traceNumber": "091000019999999"}),
        ]
        explicit = [{"processor": processor, "operation": name.split(".")[1], "response": payload}
                    for name, processor, payload in inputs]
        results = client_results(client_commands("inspect")["JavaScript"], explicit, ROOT)
        self.assertTrue(all(item["signals"] for item in results))
        expected = [{**result, "detectedOperation": name} for (name, _, _), result in zip(inputs, results)]
        cases = [payload for _, _, payload in inputs]
        cases.extend([{**held, "error": {"decline_code": "insufficient_funds"}},
                      {"ErrorResponse": {"messages": {"resultCode": "Error"}}},
                      {"createTransactionResponse": {"getTransactionDetailsResponse": {}}},
                      {"status": "declined"}, {"code": "R01"}, {"returnCode": "R01"},
                      {"errors": [{"code": "CARD_DECLINED"}]}, None, [], "invalid",
                      {"webhook_type": "TRANSACTIONS", "webhook_code": "DEFAULT_UPDATE"},
                      {"item": {"error": None}}, {"webhook_type": "ITEM", "webhook_code": "PENDING_EXPIRATION"}])
        expected.extend([
            {"error": "ambiguous_operation", "candidates": ["authorizeNet.transaction", "stripe.error"]},
            {"error": "ambiguous_operation",
             "candidates": ["authorizeNet.getTransactionDetails", "authorizeNet.transaction"]},
            {"error": "invalid_input", "detectedOperation": "authorizeNet.transaction"},
            *[{"error": "unrecognized_operation"} for _ in range(10)],
        ])
        for language, command in client_commands("detectAndInspect").items():
            with self.subTest(language=language):
                self.assertEqual(client_results(command, cases, ROOT), expected)


class Lookup(unittest.TestCase):
    def test_catalog(self):
        self.assertEqual((HELD["reason"], HELD["baseAction"], HELD["audience"]),
                         ("held_for_review", "check_status_first", "merchant"))
        self.assertTrue(HELD["sources"])
        for source in HELD["sources"]:
            self.assertTrue(all(source[key] for key in ("url", "checkedAt", "quote")))

    def test_inventory(self):
        entries = ROWS
        schema = json.loads((ROOT / "contracts/entry.schema.json").read_text())
        props = schema["properties"]
        grouped = defaultdict(list)
        for row in entries:
            grouped[identity(row)[:3]].append(row)
        self.assertEqual(len(PUBLISHED), sum(sum(p["fields"].values()) for p in CATALOG["processors"]))
        for source in CATALOG["processors"]:
            for field, count in source["fields"].items():
                pattern = source.get("codePatterns", {}).get(field, "[0-9]{1,2}")
                group = grouped.pop((source["processor"], source["api"], field), [])
                self.assertEqual(field_count(group, pattern), count)
        self.assertFalse(grouped, "entries missing from the processor index")
        for row in entries:
            with self.subTest(entry=identity(row)):
                self.assertTrue(set(schema["required"]) <= row.keys() <= props.keys())
                for field in ("reason", "errorKind", "audience", "cardStatus", "baseAction"):
                    self.assertIn(row[field], props[field]["enum"])
                self.assertTrue(row["sources"])
                for citation in row["sources"]:
                    self.assertTrue(citation["url"].startswith("https://") and citation["quote"].strip())
                    self.assertRegex(citation["checkedAt"], r"^\d{4}-\d{2}-\d{2}$")

    def test_elavon_card_sale_scope(self):
        rows = {key[2:]: row for key, row in INDEX.items() if key[:2] == ("elavon", "converge-xml-v1")}
        self.assertEqual(Counter(field for field, _ in rows), {
            "ssl_result": 2, "ssl_result_message": 27, "ssl_issuer_response": 15, "errorCode": 10})
        self.assertNotIn(("ssl_issuer_response", "11"), rows)
        for row in rows.values():
            self.assertFalse(row["rules"])
            self.assertNotIn("tested", row)
        self.assertIn("ssl_balance_due", rows["ssl_result_message", "PARTIAL APPROVAL"]["processorText"])
        self.assertNotEqual(rows["ssl_result", "0"]["reason"], "approved")
        self.assertEqual(rows["ssl_result_message", "DECLINE CVV2"]["errorKind"], "payment_decline")
        self.assertEqual(rows["errorCode", "5021"]["errorKind"], "gateway_error")

    def test_jpmorgan_online_payments(self):
        rows = {key[2:]: row for key, row in INDEX.items() if key[:2] == ("jpmorgan", "online-payments-v2")}
        self.assertEqual(Counter(field for field, _ in rows), {"responseStatus": 3, "transactionState": 6,
                                                              "responseCode": 19,
                                                              "paymentMethodType.card.networkResponse.additionalData.merchantAdviceCode": 2})
        self.assertEqual({v for field, v in rows if field == "responseStatus"}, {"SUCCESS", "DENIED", "ERROR"})
        self.assertEqual({v for field, v in rows if field == "transactionState"},
                         {"AUTHORIZED", "VOIDED", "PENDING", "DECLINED", "CLOSED", "ERROR"})
        for code in ("CARD_EXPIRED", "DECLINED_AVS_CVV", "DECLINED_CVV", "DECLINED_INVALID_CVV",
                     "INVALID_ACCOUNT", "NEW_CARD_ISSUED"):
            self.assertIn("secure", rows["responseCode", code]["processorText"])
        for (field, code), row in rows.items():
            self.assertEqual(row["cardStatus"], "unknown")
            self.assertFalse(row["rules"])
            self.assertNotIn("tested", row)
            if field == "responseCode":
                self.assertTrue(any(s["url"].endswith("/testing#payment-response-1") and s["quote"] == code
                                    for s in row["sources"]))

    def test_usaepay_transaction_fields(self):
        source = ("usaepay", "transaction-api")
        entries = {(key[2], key[3]): row for key, row in INDEX.items() if key[:2] == source}
        self.assertEqual(Counter(field for field, _ in entries), {
            "UMerrorcode": 20, "UMresult": 5, "UMcvv2ResultCode": 6, "UMavsResultCode": 36})
        self.assertEqual({key for key, row in entries.items() if row["cardStatus"] != "unknown"},
                         {("UMerrorcode", "00017")})
        for code in ("10127", "10204", "10205"):
            self.assertIn("hard decline", entries["UMerrorcode", code]["processorText"])
        self.assertEqual(entries["UMerrorcode", "10204"]["baseAction"], "check_status_first")
        for (field, code), row in entries.items():
            self.assertEqual(row["rules"], [])
            self.assertNotIn("tested", row)
            self.assertNotIn("issuerCode", row)
            if field in ("UMavsResultCode", "UMcvv2ResultCode"):
                self.assertEqual((row["audience"], row["baseAction"]), ("merchant", "inspect_response"))
        self.assertNotEqual(entries["UMerrorcode", "10116"]["reason"], "cvv_mismatch")
        self.assertIn("UMauthAmount", entries["UMresult", "P"]["processorText"])
        self.assertEqual(entries["UMresult", "V"]["baseAction"], "complete_authentication")
        self.assertEqual(entries["UMerrorcode", "00043"]["baseAction"], "check_status_first")
        self.assertEqual(entries["UMerrorcode", "00000"]["reason"], "api_information")
        for code in ("YYG", "B", "M"):
            self.assertIn("postal code could not be compared", entries["UMavsResultCode", code]["processorText"])

    def test_usaepay_rest_fields(self):
        rows = {key[2:]: row for key, row in INDEX.items() if key[:2] == ("usaepay", "rest-v2")}
        self.assertEqual(Counter(field for field, _ in rows), {
            "result_code": 5, "status_code": 11, "avs.result_code": 36, "cvc.result_code": 6,
            "error_code": 8, "errorcode": 3})
        self.assertEqual({code for field, code in rows if field == "error_code"},
                         {"12", "10127", "10205", "10251", "10257", "10262", "10297", "20019"})
        self.assertIn("auth_amount", rows["result_code", "P"]["processorText"])
        self.assertEqual(rows["result_code", "V"]["baseAction"], "complete_authentication")
        self.assertIn("result_code", rows["status_code", "P"]["processorText"])
        self.assertIn("authorization was released", rows["status_code", "R"]["processorText"])
        self.assertIn("bank returned", rows["status_code", "R"]["processorText"])
        self.assertNotEqual(rows["error_code", "10297"]["reason"], "cvv_mismatch")
        for (field, _), row in rows.items():
            self.assertEqual(row["cardStatus"], "unknown")
            self.assertFalse(row["rules"])
            self.assertNotIn("tested", row)
            if field in ("avs.result_code", "cvc.result_code"):
                self.assertEqual((row["audience"], row["baseAction"]), ("merchant", "inspect_response"))

    def test_usaepay_payrequests(self):
        rows = {key[2:]: row for key, row in INDEX.items()
                if key[:2] == ("usaepay", "payment-engine-payrequests")}
        self.assertEqual(Counter(field for field, _ in rows),
                         {"status": 15, "complete": 2, "transaction.complete": 1, "transaction.error_code": 1})
        self.assertEqual({key for key in rows if key[0] != "status"},
                         {("complete", "true"), ("complete", "false"), ("transaction.complete", "true"),
                          ("transaction.error_code", "00000")})
        self.assertTrue(all(row["cardStatus"] == "unknown" and row["rules"] == [] and "tested" not in row
                            and row["reason"] not in ("approved", "payment_captured") for row in rows.values()))
        self.assertIn("processed transaction", rows["complete", "false"]["processorText"])
        self.assertIn("transaction.result_code", rows["status", "transaction complete"]["processorText"])

    def test_affinipay_event_types(self):
        rows = {key[3]: row for key, row in INDEX.items() if key[:3] == ("affinipay", "chargeio-events-v1", "type")}
        self.assertEqual(len(rows), 7)
        self.assertIn("data.failure_code", rows["transaction.failed"]["processorText"])
        self.assertIn("data.type", rows["transaction.completed"]["processorText"])
        self.assertIn("refund", rows["transaction.completed"]["processorText"])
        self.assertEqual(rows["transaction.pending_parent_settlement"]["reason"], "refund_pending")
        self.assertTrue(all(row["cardStatus"] == "unknown" and row["rules"] == [] and "tested" not in row
                            and row["sources"][0]["quote"] == code for code, row in rows.items()))

    def test_affinipay_fields(self):
        rows = {key[2:]: entry for key, entry in INDEX.items() if key[:2] == ("affinipay", "chargeio-v1")}
        self.assertEqual(Counter(field for field, _ in rows),
                         {"messages[].code": 66, "failure_code": 7, "status": 5, "avs_result": 18,
                          "cvv_result": 8, "messages[].sub_code": 7})
        echeck_failures = {"ach_not_authorized": ("charge", "treat_as_dispute"),
                           "ach_authorization_revoked": ("charge", "stop"),
                           "ach_payment_stopped": ("charge", "stop"),
                           "ach_payment_refused": ("charge", "check_status_first"),
                           "ach_deferred_refund_rejected_charge_failed": ("refund", "check_status_first")}
        self.assertEqual({code for field, code in rows if field == "failure_code"},
                         {"settlement_failed", "card_declined", *echeck_failures})
        for code, (record, action) in echeck_failures.items():
            self.assertNotIn(("messages[].code", code), rows)
            stored = rows["failure_code", code]
            self.assertEqual(stored["baseAction"], action)
            self.assertIn((f"https://developers.8am.com/reference/api.html#{record}", "failure_code"),
                          {(source["url"], source["quote"]) for source in stored["sources"]})
        subcodes = {code: row for (field, code), row in rows.items() if field == "messages[].sub_code"}
        self.assertEqual(set(subcodes), {"number_out_of_range", "invalid_length", "exceeds_maximum_value",
                                        "below_minimum_value", "not_blank", "not_null", "invalid"})
        self.assertTrue(all(row["baseAction"] == "fix_request" and "invalid_data" in row["processorText"]
                            and "context" in row["processorText"] for row in subcodes.values()))
        for code in ("server_error", "version_conflict", "ach_declined_duplicate", "ach_processor_not_available",
                     "ach_processing_error"):
            self.assertEqual(rows["messages[].code", code]["baseAction"], "check_status_first")
        self.assertEqual(rows["messages[].code", "ach_declined_hold"]["baseAction"], "stop")
        self.assertIn("cancel the recurring charge", rows["messages[].code", "update_results_in_no_occurrences"]["processorText"])
        self.assertTrue(all(row["rules"] == [] and "tested" not in row and "issuerCode" not in row
                            for row in rows.values()))
        for field, count in (("avs_result", 18), ("cvv_result", 8)):
            checks = [row for (name, _), row in rows.items() if name == field]
            self.assertEqual(len(checks), count)
            self.assertTrue(all(row["baseAction"] == "inspect_response" and row["cardStatus"] == "unknown"
                                for row in checks))
        self.assertEqual(rows["messages[].code", "card_expired"]["errorKind"], "gateway_error")
        for suffix in ("insufficient_funds", "limit_exceeded", "refer_to_issuer", "hold", "no_account"):
            self.assertEqual(rows["messages[].code", "card_declined_" + suffix]["errorKind"], "payment_decline")

    def test_authorizenet_reporting(self):
        rows = {key[3]: row for key, row in INDEX.items() if key[:3] == ("authorize.net", "json", "transaction.responseReasonCode")}
        self.assertEqual(len(rows), 192)
        self.assertEqual(rows["8"]["errorKind"], "gateway_error")
        for code in ("37", "315", "316", "317", "318", "319"):
            self.assertEqual(rows[code]["errorKind"], "payment_decline")
        self.assertEqual({code for code, row in rows.items() if row["cardStatus"] != "unknown"}, {"8", "317"})
        for code in ("3", "11", "36", "52", "104", "110", "120", "127", "152", "181", "252", "253", "295", "308", "310", "311"):
            self.assertEqual(rows[code]["baseAction"], "check_status_first")
        for code in ("0", "32", "84", "85", "86", "87", "88", "89", "90", "185"):
            self.assertNotIn(code, rows)
        for row in rows.values():
            self.assertEqual(row["rules"], [])
            self.assertNotIn("tested", row)
            self.assertNotIn("issuerCode", row)

    def test_authorizenet_reporting_status(self):
        scope = ("authorize.net", "json", "transaction.transactionStatus")
        rows = {key[3]: row for key, row in INDEX.items() if key[:3] == scope}
        self.assertEqual(len(rows), 19)
        self.assertIn("capture is still pending", rows["authorizedPendingCapture"]["processorText"])
        self.assertIn("international processor", rows["pendingFinalSettlement"]["processorText"])
        for code in ("approvedReview", "underReview", "failedReview", "returnedItem"):
            self.assertIn("eCheck", rows[code]["processorText"])
        self.assertIn("before authorization", rows["FDSPendingReview"]["processorText"])
        self.assertIn("authorized the transaction", rows["FDSAuthorizedPendingReview"]["processorText"])
        for row in rows.values():
            self.assertEqual((row["errorKind"], row["cardStatus"], row["rules"]), ("gateway_state", "unknown", []))
            self.assertNotIn("issuerCode", row)
            self.assertNotIn("tested", row)

    def test_authorizenet_profile_subscription_hosted_errors(self):
        scope = ("authorize.net", "json", "messages.message[].code")
        actions = {
            "fix_request": ("E00098", "E00099", "E00100", "E00102", "E00103", "E00111", "E00119", "E00121", "E00138"),
            "inspect_response": ("E00087", "E00105", "E00106", "E00107"),
            "check_status_first": ("E00101", "E00144"),
        }
        for action, codes in actions.items():
            for code in codes:
                with self.subTest(code=code):
                    entry = INDEX[(*scope, code)]
                    self.assertEqual((entry["baseAction"], entry["cardStatus"], entry["rules"]), (action, "unknown", []))
                    self.assertNotIn("tested", entry)
                    self.assertNotIn("issuerCode", entry)
        for code, subject in (("E00105", "payment"), ("E00106", "customer"), ("E00107", "shipping")):
            self.assertIn(subject + " profile", INDEX[(*scope, code)]["processorText"].lower())
        self.assertIn("payment details", INDEX[(*scope, "E00119")]["processorText"].lower())
        self.assertIn("payment or shipping profile", INDEX[(*scope, "E00138")]["processorText"].lower())

    def test_authorizenet_payment_data_error(self):
        row = INDEX[("authorize.net", "json", "transactionResponse.errors[].errorCode", "153")]
        self.assertEqual((row["audience"], row["cardStatus"], row["baseAction"]), ("merchant", "unknown", "inspect_response"))
        self.assertNotRegex(row["processorText"].lower(), r"apple pay|google pay")
        self.assertNotIn("tested", row)
        urls = {source["url"] for source in row["sources"]}
        self.assertIn("https://support.authorize.net/knowledgebase/Knowledgearticle/?code=000002395", urls)
        self.assertIn("https://support.authorize.net/knowledgebase/Knowledgearticle/?code=KA-05458", urls)

    def test_authorizenet_combined_coverage(self):
        from audit_authorizenet import audit, audit_profiles
        feed = [{"code": c} for c in ("E00003", "E00045", "2000", "2003", "84", "312", "355", "32", "35", "E00023", "I99999", "E00999")]
        _, json_gaps = audit(feed, CATALOG)
        self.assertTrue({"84", "312", "355", "32", "E00023"} <= set(json_gaps))
        # Fields on the same API and same-named fields at another processor cannot establish coverage.
        unrelated = [{"processor": "authorize.net", "api": "card-present-nvp", "field": "responseReasonCode", "code": "E00999"},
                     {"processor": "other", "api": "in-person-emv", "field": "Response Reason Code", "code": "E00999"}]
        profiles, covered, gaps = audit_profiles(feed, fixture_catalog([*ROWS, *unrelated], (), 'fixture'), json_gaps)
        self.assertEqual(profiles, {"json": {"E00003", "2000", "35"}, "aim-paypal-express": {"2000", "2003"},
                                    "merchant-boarding-xml": {"E00003", "E00045"}, "card-present-nvp": {"84"},
                                    "sim-hosted": {"312"}, "in-person-emv": {"355"}, "adc-relay-v3": {"32", "35"},
                                    "arb-xml-2007-02": {"E00003", "E00023"}, "accept-js": set()})
        self.assertEqual(covered, {"E00003", "E00045", "2000", "2003", "84", "312", "355", "32", "35", "E00023"})
        self.assertEqual(gaps, ["E00999"])
        boarding = [r for r in ROWS if r["api"] == "merchant-boarding-xml"]
        self.assertEqual(len(boarding), 25)
        self.assertTrue(all(r["cardStatus"] == "unknown" and not r["rules"] and "tested" not in r for r in boarding))

    def test_authorizenet_webhook_statuses_are_event_specific(self):
        from audit_authorizenet import audit, audit_profiles
        field = "payload.responseCode"
        rows = [r for r in ROWS if r["processor"] == "authorize.net" and r["field"] == field]
        self.assertEqual({(r["api"], r["code"]): r["reason"] for r in rows}, {
            ("webhook-authcapture-created", "0"): "outcome_unconfirmed",
            ("webhook-authcapture-created", "1"): "approved",
            ("webhook-fraud-held", "4"): "held_for_review",
            ("webhook-fraud-approved", "1"): "fraud_review_approved",
        })
        for row in rows:
            self.assertEqual((row["baseAction"], row["cardStatus"], row["rules"]), ("check_status_first", "unknown", []))
            self.assertNotIn("tested", row)
            self.assertNotIn("issuerCode", row)
        feed = [{"code": "0"}]
        _, missing = audit(feed, CATALOG)
        _, covered, missing = audit_profiles(feed, CATALOG, missing)
        self.assertEqual((covered, missing), (set(), ["0"]))

    def test_authorizenet_historical_reason_scope(self):
        scopes = {
            ("card-present-nvp", "Response Code"): {"1", "2", "3", "4"},
            ("card-present-nvp", "Reason Code"): {"1", "2", "3", "4", "84", "85", "86", "87", "88", "89", "90", "185"},
            ("sim-hosted", "x_response_reason_code"): {"312", "313"},
            ("arb-xml-2007-02", "messages/message/code"): {f"E{n:05d}" for n in range(1, 39)} | {"I00001"},
            ("arb-xml-2007-02", "messages/resultCode"): {"Ok", "Error"},
            ("adc-relay-v3", "x_response_reason_code"): {str(n) for n in range(1, 36)},
            ("in-person-emv", "Response Reason Code"): {str(n) for n in range(355, 363)},
        }
        apis = {api for api, field in scopes}
        rows = [r for r in ROWS if r["processor"] == "authorize.net" and r["api"] in apis]
        self.assertEqual({(r["api"], r["field"], r["code"]) for r in rows},
                         {(api, field, c) for (api, field), codes in scopes.items() for c in codes})
        for row in rows:
            self.assertEqual((row["cardStatus"], row["rules"]), ("unknown", []))
            self.assertNotIn("issuerCode", row)
            self.assertNotIn("tested", row)

        adc = ("authorize.net", "adc-relay-v3", "x_response_reason_code")
        self.assertEqual(INDEX[(*adc, "26")]["errorKind"], "communication_error")
        self.assertEqual(INDEX[(*adc, "35")]["errorKind"], "processor_error")
        cp = ("authorize.net", "card-present-nvp")
        self.assertIn("before another submission", INDEX[(*cp, "Response Code", "3")]["processorText"])
        self.assertIn("issuer referral", INDEX[(*cp, "Reason Code", "3")]["processorText"])
        self.assertIn("holding the transaction for review", INDEX[(*cp, "Response Code", "4")]["processorText"])
        self.assertIn("reported lost or stolen", INDEX[(*cp, "Reason Code", "4")]["processorText"])

    def test_authorizenet_feed_evidence(self):
        sys.path.insert(0, str(ROOT / "scripts"))
        from audit_authorizenet import audit
        feed = [{"code": n} for n in ("1", "4", "2", "9999", "I00005", "I99999")]
        groups, gaps = audit(feed, CATALOG)
        self.assertEqual(groups["numeric_detail", "both"], 2)
        self.assertEqual(groups["numeric_detail", "reporting_only"], 1)
        self.assertEqual(groups["numeric_detail", "unmapped"], 1)
        self.assertEqual(groups["informational", "response_only"], 1)
        self.assertEqual(groups["informational", "placeholder"], 1)
        self.assertEqual(gaps, ["9999"])

    def test_worldpay_authorization_outcomes(self):
        scope = ("worldpay", "access-card-payments-v7", "outcome")
        rows = {key[3]: row for key, row in INDEX.items() if key[:3] == scope}
        self.assertEqual(set(rows), {"authorized", "Sent for Settlement", "refused"})
        self.assertEqual(rows["authorized"]["baseAction"], "check_status_first")
        self.assertIn("authorized amount", rows["authorized"]["processorText"])
        self.assertEqual(rows["Sent for Settlement"]["reason"], "payment_pending")
        self.assertEqual(rows["refused"]["reason"], "payment_declined")
        self.assertTrue(all(row["rules"] == [] and "tested" not in row and "issuerCode" not in row
                            for row in rows.values()))

    def test_worldpay_refusal_advice(self):
        scope = ("worldpay", "access-card-payments-v7", "advice.code")
        rows = {key[3]: row for key, row in INDEX.items() if key[:3] == scope}
        self.assertEqual(set(rows), {"01", "02", "03", "04", "21", "22", "24", "25", "26", "27", "28", "29", "30"})
        for code, interval in {"02": "72-hour", "24": "one-hour", "25": "24-hour", "26": "two-day",
                               "27": "four-day", "28": "six-day", "29": "eight-day", "30": "ten-day"}.items():
            self.assertEqual(rows[code]["baseAction"], "check_status_first")
            self.assertIn(interval, rows[code]["processorText"])
        self.assertEqual(rows["03"]["baseAction"], "stop")
        self.assertEqual(rows["21"]["baseAction"], "stop_recurring")
        self.assertEqual(rows["22"]["baseAction"], "stop")
        self.assertIn("Stop further attempts on this payment", rows["22"]["processorText"])
        self.assertTrue(all(row["errorKind"] == "network_advice" and row["cardStatus"] == "unknown"
                            and row["rules"] == [] and "tested" not in row and "issuerCode" not in row
                            for row in rows.values()))

    def test_worldpay_risk_factors(self):
        fields = {"riskFactors[].type": {"avs", "cvc", "riskProfile"},
                  "riskFactors[].risk": {"notChecked", "notMatched", "notSupplied", "verificationFailed"},
                  "riskFactors[].detail": {"address", "postcode"}}
        for field, codes in fields.items():
            scope = ("worldpay", "access-card-payments-v7", field)
            rows = {key[3]: row for key, row in INDEX.items() if key[:3] == scope}
            self.assertEqual(set(rows), codes)
            for row in rows.values():
                self.assertEqual((row["errorKind"], row["cardStatus"], row["baseAction"], row["rules"]),
                                 ("gateway_state", "unknown", "inspect_response", []))
                self.assertNotIn("issuerCode", row)
                self.assertNotIn("tested", row)

    def test_adyen_payments(self):
        rows = {key[2:]: row for key, row in INDEX.items() if key[:2] == ("adyen", "checkout-v72-payments")}
        counts = Counter(field for field, _ in rows)
        self.assertEqual(counts, {"resultCode": 14, "refusalReasonCode": 42})
        self.assertIn("ignore", rows["refusalReasonCode", "0"]["processorText"])
        self.assertIn("amount", rows["resultCode", "PartiallyAuthorised"]["processorText"])
        self.assertTrue(all(row["audience"] == "merchant" and row["rules"] == [] and "issuerCode" not in row
                            for row in rows.values()))
        for trigger in ("1", "13", "43", "44", "45"):
            self.assertNotIn(("refusalReasonCode", trigger), rows)

    def test_fiserv_primary_and_inquiry(self):
        rows = {key[2:]: row for key, row in INDEX.items() if key[:2] == ("fiserv", "ipg-rest-v2")}
        self.assertEqual(Counter(field for field, _ in rows), {"transactionResult": 7, "transactionState": 12})
        for code in ("CHECKED", "INITIALIZED", "PENDING", "READY"):
            row = rows["transactionState", code]
            self.assertEqual((row["reason"], row["baseAction"]), ("api_information", "no_action"))
        self.assertTrue(all(row["rules"] == [] and row["cardStatus"] == "unknown" and "tested" not in row
                            and "issuerCode" not in row for row in rows.values()))

    def test_clover_create_charge(self):
        rows = {key[2:]: row for key, row in INDEX.items() if key[:2] == ("clover", "ecommerce-v1")}
        codes = {"amount_too_large", "card_declined", "card_on_file_missing", "email_invalid",
                 "invalid_charge_amount", "invalid_tax_amount", "invalid_tip_amount", "processing_error",
                 "rate_limit", "resource_missing", "token_already_used"}
        types = {"api_connection_error", "api_error", "authentication_error", "card_error",
                 "idempotency_error", "invalid_request_error", "rate_limit_error"}
        self.assertEqual(set(rows), {("error.code", code) for code in codes} | {("error.type", code) for code in types})
        self.assertTrue(all(row["rules"] == [] and row["cardStatus"] == "unknown" and "tested" not in row
                            and "issuerCode" not in row for row in rows.values()))
        for code in ("processing_error", "token_already_used"):
            self.assertEqual(rows["error.code", code]["baseAction"], "check_status_first")
        self.assertEqual(rows["error.code", "card_declined"]["errorKind"], "payment_decline")
        for code in ("api_connection_error", "api_error", "idempotency_error"):
            self.assertEqual(rows["error.type", code]["baseAction"], "check_status_first")
        self.assertEqual(rows["error.type", "authentication_error"]["audience"], "developer")
        self.assertEqual(rows["error.type", "card_error"]["errorKind"], "gateway_state")

    def test_quickbooks_payments_errors(self):
        rows = {key[3]: row for key, row in INDEX.items() if key[:3] == ("quickbooks", "payments-v4", "errors[].code")}
        warnings = ("PMT-1000", "PMT-1001", "PMT-1002", "PMT-1003")
        canceled = ("PMT-2000", "PMT-2001", "PMT-2002", "PMT-2003")
        self.assertEqual(set(rows), set((*warnings, *canceled, "PMT-3000", "PMT-4000", "PMT-4001", "PMT-4002",
                                         "PMT-4009", "PMT-4012", "PMT-5000", "PMT-5001", "PMT-5002", "PMT-6000", "PMT-10305")))
        for code in warnings:
            row = rows[code]
            self.assertEqual((row["errorKind"], row["baseAction"]), ("gateway_state", "check_status_first"))
            for detail in ("processed the charge", "automatic refund failed", "issue it manually", "authorization-only"):
                self.assertIn(detail, row["processorText"])
        for code in canceled:
            self.assertEqual((rows[code]["reason"], rows[code]["errorKind"]), ("payment_canceled", "gateway_rejection"))
            self.assertIn("canceled the transaction", rows[code]["processorText"])
        self.assertEqual([rows[c]["reason"] for c in warnings],
                         ["cvv_mismatch", "cvv_unavailable", "avs_mismatch", "avs_unavailable"])
        self.assertTrue(all(row["rules"] == [] and row["cardStatus"] == "unknown" and "tested" not in row
                            and "issuerCode" not in row for row in rows.values()))

    def test_checkout_payments(self):
        profile = ("checkout.com", "payments-201")
        rows = {key[2:]: row for key, row in INDEX.items() if key[:2] == profile}
        hard = {"30004", "30007", "30015", "30021", "30022", "30033", "30034", "30035",
                "30036", "30037", "30038", "30041", "30043", "30044", "30046"}
        soft = {"20001", "20003", "20005", "20012", "20013", "20014", "20020", "20030", "20038", "20051",
                "20054", "20057", "20059", "2005C", "20061", "20062", "20063", "20065", "20068",
                "20072", "20078", "20082", "20091", "20096", "2009G", "200N7", "200R1", "200R3",
                "20150", "20154", "20157", "20179", "20182", "20183"}
        risk = {"41101", "41201", "41202", "41203", "41204", "41205", "41206", "41301",
                "42101", "42201", "42202", "42203", "42204", "42205", "42206", "42301",
                "43101", "43102", "43201", "43202", "43203", "43204", "43205", "43206", "43301", "43401"}
        self.assertEqual({code for field, code in rows if field == "response_code"}, {"10000"} | hard | soft | risk)
        for code in risk:
            row = rows["response_code", code]
            self.assertEqual((row["errorKind"], row["cardStatus"]), ("gateway_rejection", "unknown"))
            self.assertEqual(row["baseAction"], "complete_authentication" if code == "43401" else "inspect_response")
        self.assertNotRegex(rows["response_code", "42206"]["processorText"].lower(), r"client|entity")
        self.assertEqual({code for field, code in rows if field == "status"},
                         {"Authorized", "Pending", "Card Verified", "Declined", "Retry Scheduled"})
        self.assertIn("capture", rows["response_code", "10000"]["processorText"])
        self.assertEqual({key: row["processorDeclineType"] for key, row in rows.items() if "processorDeclineType" in row},
                         {("response_code", code): "hard" if code in hard else "soft" for code in hard | soft})
        self.assertEqual(rows["response_code", "20054"]["cardStatus"], "reverify")
        self.assertIn("scope", rows["response_code", "200R3"]["processorText"])
        self.assertTrue(all(row["audience"] == "merchant" and row["rules"] == [] and "tested" not in row
                            and "issuerCode" not in row for row in rows.values()))

    def test_checkout_card_test_outcomes(self):
        from build_checkout import TEST_CARDS, check_card_tests

        declines = {code: {"evidence_url": f"{TEST_CARDS}#{section}"} for code, section in (
            ("20012", "Response_code_tests"),
            ("20020", "Default_cards_and_responses"),
            ("20150", "Non-3D_Secure_enabled_cards"),
        )}
        html = '''
            <span id="Response_code_tests" data-content></span>
            <table><tr><td>20012</td><td>See also 20012</td></tr></table>
            <span id="Default_cards_and_responses" data-content></span>
            <p>See the guide for 20020.</p>
            <table>
                <tr><td>20020</td><td>Card A</td><td>20020</td></tr>
                <tr><td>Card B</td><td>Trigger</td><td>20020</td></tr>
            </table>
            <span id="Non-3D_Secure_enabled_cards" data-content></span>
            <p>The <code>response_code</code> field returns the code <code>20150</code>.</p>
        '''
        check_card_tests(html, declines)
        for code, original, replacement in (
            ("20012", "<td>20012</td>", "<td>20005</td>"),
            ("20020", "<td>20020</td></tr>", "<td>20021</td></tr>"),
            ("20150", "field returns the code", "field is documented alongside"),
        ):
            with self.subTest(code=code):
                with self.assertRaisesRegex(ValueError, f"card test for {code} has changed"):
                    check_card_tests(html.replace(original, replacement), declines)

    def test_ach_returns(self):
        ranges = [(1, 47), (50, 53), (61, 62), (67, 77), (80, 85)]
        expected_codes = {f"R{n:02}" for start, end in ranges for n in range(start, end + 1)}
        rows = {key[3]: row for key, row in INDEX.items() if key[:3] == ("nacha", "ach", "returnCode")}
        self.assertEqual(set(rows), expected_codes)
        for row in rows.values():
            self.assertEqual((row["errorKind"], row["cardStatus"], row["rules"]), ("ach_return", "unknown", []))
            self.assertNotIn("tested", row)
        for code in ("R01", "R09"):
            self.assertIn("two reinitiations within 180 days of original settlement", rows[code]["processorText"])
        self.assertIn("separate authorization after the return", rows["R08"]["processorText"])
        self.assertIn("180 days of the original settlement", rows["R08"]["processorText"])
        self.assertIn("ledger balance covered", rows["R09"]["processorText"])
        self.assertIn("available balance was too low", rows["R09"]["processorText"])
        self.assertIn("both the check and the electronic debit posted", rows["R39"]["processorText"])
        self.assertEqual(rows["R39"]["baseAction"], "check_status_first")
        self.assertIn("60 days of this return’s settlement", rows["R11"]["processorText"])
        for code in ("R10", "R11"):
            self.assertEqual(rows[code]["effectiveFrom"], "2020-04-01")
            self.assertEqual(rows[code]["baseAction"], "treat_as_dispute")
        self.assertIn("Office of Foreign Assets Control", rows["R16"]["processorText"])
        self.assertIn("before or after posting", rows["R17"]["processorText"])

    def test_nmi_direct_post(self):
        expected = {
            "response": "1 2 3",
            "response_code": ("100 200 201 202 203 204 220 221 222 223 224 225 226 240 "
                              "250 251 252 253 260 261 262 263 264 300 301 400 410 411 420 421 430 440 441 460 461"),
            "avsresponse": "0 1 2 3 4 5 6 7 8 A B C D E G I L M N O P R S U W X Y Z",
            "cvvresponse": "M N P S U",
        }
        profile = {k[2:]: row for k, row in INDEX.items() if k[:2] == ("nmi", "direct-post")}
        self.assertEqual(set(profile), {(field, code) for field, codes in expected.items() for code in codes.split()})
        self.assertTrue(all(not row["rules"] and "issuerCode" not in row and "tested" not in row
                            for row in profile.values()))
        for k in (("response", "1"), ("response_code", "100")):
            self.assertIn("partial", profile[k]["processorText"].lower())
        self.assertIn("all recurring", profile["response_code", "261"]["processorText"])
        self.assertIn("this transaction", profile["response_code", "262"]["processorText"])
        self.assertIn("unavailable", profile["avsresponse", "B"]["processorText"])
        self.assertIn("street-address-only", profile["avsresponse", "B"]["processorText"])
        review_first = {"240": "issuer_referral", "300": "gateway_rejection", "301": "gateway_error",
                        "400": "processor_error", "420": "communication_error", "421": "communication_error",
                        "430": "processor_error", "440": "processor_error"}
        for code, expected_kind in review_first.items():
            row = profile["response_code", code]
            self.assertEqual((row["errorKind"], row["baseAction"]), (expected_kind, "check_status_first"))
        self.assertEqual(profile["response_code", "240"]["reason"], "call_issuer")
        self.assertIn("issuer-referral procedure", profile["response_code", "240"]["processorText"])
        self.assertIn("allow the limit to clear", profile["response_code", "301"]["processorText"])
        self.assertEqual(profile["response_code", "430"]["reason"], "duplicate")
        processor_error = profile["response_code", "440"]
        self.assertEqual(processor_error["reason"], "processing_error")
        for cause in ("format error", "Nuvei decline"):
            self.assertIn(cause, processor_error["processorText"])

    def test_status_group(self):
        coverage = next(p for p in CATALOG["processors"] if p["processor"] == "authorize.net" and p["api"] == "json")
        rows = {e["code"]: e for e in ROWS if e["processor"] == "authorize.net"
                and e["api"] == "json" and e["field"] == "transactionResponse.responseCode"}
        self.assertEqual(set(rows), {"1", "2", "3", "4", "5"})
        self.assertEqual(len(rows), coverage["fields"]["transactionResponse.responseCode"])
        for case in VECTORS:
            if "reason" in case:
                row = expected(case)
                self.assertEqual((row["reason"], row["baseAction"]), (case["reason"], case["action"]))

    def test_square_v2_errors(self):
        fields = ("errors[].code", "errors[].category")
        codes, categories = ({key[3]: row for key, row in INDEX.items() if key[:3] == ("square", "v2", field)}
                             for field in fields)
        self.assertEqual(len(codes), 164)
        self.assertEqual(set(categories), {"API_ERROR", "AUTHENTICATION_ERROR", "INVALID_REQUEST_ERROR",
                         "RATE_LIMIT_ERROR", "PAYMENT_METHOD_ERROR", "REFUND_ERROR", "MERCHANT_SUBSCRIPTION_ERROR",
                         "EXTERNAL_VENDOR_ERROR"})
        for values in (codes, categories):
            for name, row in values.items():
                self.assertEqual(row["sources"][0]["quote"], name)
                self.assertRegex(row["sources"][0]["url"], r"/api[.]json#L[0-9]+-L[0-9]+$")
                self.assertEqual(row["rules"], [])
                self.assertNotIn("tested", row)
                self.assertNotIn("issuerCode", row)
        self.assertEqual({name for name, row in codes.items() if row["cardStatus"] == "retire"}, {"CARD_EXPIRED"})
        self.assertEqual({row["cardStatus"] for row in categories.values()}, {"unknown"})
        for name in ("CARD_TOKEN_USED", "SOURCE_USED", "DELAYED_TRANSACTION_CAPTURED", "IDEMPOTENCY_KEY_REUSED",
                     "REFUND_ALREADY_PENDING", "REQUEST_TIMEOUT", "RATE_LIMITED", "INTERNAL_SERVER_ERROR",
                     "SERVICE_UNAVAILABLE", "TEMPORARY_ERROR", "GATEWAY_TIMEOUT", "BAD_GATEWAY"):
            self.assertEqual(codes[name]["baseAction"], "check_status_first", name)
        for name in ("CARD_DECLINED_CALL_ISSUER", "VOICE_FAILURE"):
            self.assertEqual((codes[name]["reason"], codes[name]["errorKind"], codes[name]["baseAction"]),
                             ("call_issuer", "issuer_decline", "check_status_first"))
        self.assertEqual(codes["CARD_DECLINED"]["errorKind"], "payment_decline")
        self.assertEqual(codes["RESERVATION_DECLINED"]["reason"], "refund_declined")
        self.assertEqual(codes["BUYER_REFUSED_PAYMENT"]["cardStatus"], "unknown")
        self.assertEqual(codes["INVALID_EXPIRATION"]["cardStatus"], "reverify")
        self.assertEqual(codes["ALLOWABLE_PIN_TRIES_EXCEEDED"]["baseAction"], "check_status_first")
        gift_card = codes["GIFT_CARD_AVAILABLE_AMOUNT"]["processorText"]
        for fact in ("failed", "INSUFFICIENT_FUNDS", "detail", "available balance"):
            self.assertIn(fact, gift_card)
        self.assertIn("token in this error’s detail", codes["APPLE_TTP_PIN_TOKEN"]["processorText"])

    def test_stripe_declines(self):
        profile = ("stripe", "v1", "error.decline_code")
        rows = {key[3]: row for key, row in INDEX.items() if key[:3] == profile}
        self.assertEqual(len(rows), 71)
        self.assertEqual({code for code, row in rows.items() if row["cardStatus"] == "retire"},
                         {"lost_card", "stolen_card"})
        self.assertEqual((rows["expired_card"]["cardStatus"], rows["expired_card"]["baseAction"]),
                         ("unknown", "contact_customer"))
        for code in ("fraudulent", "merchant_blacklist"):
            self.assertEqual(rows[code]["errorKind"], "gateway_state")
            self.assertEqual(rows[code]["audience"], "merchant")
            self.assertEqual(rows[code]["cardStatus"], "unknown")
        for code in ("generic_decline", "authentication_not_handled", "insufficient_funds", "currency_not_supported",
                     "duplicate_transaction", "invalid_amount", "expired_card"):
            self.assertEqual(rows[code]["errorKind"], "payment_decline")
        for code in ("revocation_of_authorization", "revocation_of_all_authorizations", "stop_payment_order"):
            self.assertEqual((rows[code]["reason"], rows[code]["baseAction"]), ("card_declined", "stop"))
        self.assertEqual((rows["lost_or_stolen_card"]["cardStatus"], rows["lost_or_stolen_card"]["baseAction"]),
                         ("unknown", "contact_customer"))
        for code in ("partner_high_risk_customer", "payment_disputed", "invalid_business_account"):
            self.assertEqual(rows[code]["audience"], "merchant")
            self.assertNotEqual(rows[code]["errorKind"], "issuer_decline")
        for row in rows.values():
            self.assertNotIn("issuerCode", row)
            self.assertNotEqual(row["baseAction"], "retry")

    def test_paypal_nvp_transaction_details(self):
        scope = ("paypal", "nvp-get-transaction-details")
        groups = defaultdict(dict)
        for (processor, api, field, code), row in INDEX.items():
            if (processor, api) == scope:
                groups[field][code] = row
                self.assertEqual((row["cardStatus"], row["rules"]), ("unknown", []))
                self.assertNotIn("issuerCode", row)
                self.assertNotIn("tested", row)
        self.assertEqual({field: len(rows) for field, rows in groups.items()},
                         {"ACK": 4, "PAYMENTSTATUS": 13, "PENDINGREASON": 14, "REASONCODE": 16})
        self.assertEqual({code: row["reason"] for code, row in groups["ACK"].items()},
                         {"Success": "request_ok", "SuccessWithWarning": "request_ok",
                          "Failure": "request_error", "FailureWithWarning": "request_error"})
        status = groups["PAYMENTSTATUS"]
        self.assertNotEqual(status["Processed"]["reason"], status["Completed"]["reason"])
        self.assertNotEqual(status["Partially-Refunded"]["reason"], status["Refunded"]["reason"])
        self.assertIn("bank account", status["Failed"]["processorText"])
        pending = groups["PENDINGREASON"]
        for variant, documented in (("None", "none"), ("multicurrency", "multi-currency")):
            self.assertEqual(pending[variant]["reason"], pending[documented]["reason"])
            self.assertNotEqual(pending[variant]["sources"][0]["url"], pending[documented]["sources"][0]["url"])
            self.assertIn(documented, {s["quote"] for s in pending[variant]["sources"]})
        reasons = groups["REASONCODE"]
        for code in ("buyercomplaint", "chargeback", "unauthorized_claim", "unauthorized_spoof"):
            self.assertEqual(reasons[code]["baseAction"], "review_dispute")
        for code in ("chargeback_reimbursement", "chargeback_settlement", "admin_reversal", "refund"):
            self.assertEqual(reasons[code]["baseAction"], "inspect_response")
        for code in ("regulatory_block", "regulatory_reject", "regulatory_review_exceeding_sla"):
            self.assertIn("denied", reasons[code]["processorText"].lower())
        self.assertEqual(reasons["None"]["reason"], "api_information")

    def test_paypal_capture_issues(self):
        scope = ("paypal", "orders-v2-capture", "details[].issue")
        issues = {key[3]: row for key, row in INDEX.items() if key[:3] == scope}
        self.assertEqual(len(issues), 98)
        self.assertEqual({code for code, row in issues.items() if
                          row["sources"][0]["url"] != "https://developer.paypal.com/api/orders/v2/error-messages"},
                         {"ACTION_DOES_NOT_MATCH_INTENT"})
        self.assertIn("AUTHORIZE intent", issues["ACTION_DOES_NOT_MATCH_INTENT"]["processorText"])
        self.assertIn("payer-action", issues["PAYER_ACTION_REQUIRED"]["processorText"])
        for code in ("PREVIOUS_REQUEST_IN_PROGRESS", "ORDER_COMPLETION_IN_PROGRESS",
                     "AUTO_CAPTURE_ENABLED", "ORDER_ALREADY_CAPTURED", "DUPLICATE_INVOICE_ID"):
            self.assertEqual(issues[code]["baseAction"], "check_status_first", code)
        for code, row in issues.items():
            self.assertEqual(row["sources"][0]["quote"], code)
            self.assertEqual((row["rules"], row["cardStatus"]), ([], "unknown"))
            self.assertNotIn("issuerCode", row)
            self.assertNotIn("tested", row)

    def test_payflow_gateway_results(self):
        scope = ("paypal", "payflow-gateway", "RESULT")
        rows = {key[3]: row for key, row in INDEX.items() if key[:3] == scope}
        self.assertEqual(len(rows), 74)
        for row in rows.values():
            self.assertEqual((row["cardStatus"], row["rules"]), ("unknown", []))
            self.assertNotIn("issuerCode", row)
            self.assertNotIn("tested", row)
        for code in ("11", "30", "103", "104", "107", "109", "112", "114", "161"):
            self.assertEqual(rows[code]["baseAction"], "check_status_first", code)
        self.assertEqual(rows["126"]["reason"], "held_for_review")
        for detail in ("partial approval", "ORIGRESULT", "TRANSSTATE"):
            self.assertIn(detail, rows["0"]["processorText"])
        self.assertNotIn("-12", rows)

    def test_payflow_gateway_states(self):
        scope = ("paypal", "payflow-gateway", "TRANSSTATE")
        rows = {key[3]: row for key, row in INDEX.items() if key[:3] == scope}
        self.assertEqual(set(rows), set("0 1 3 4 6 7 8 9 10 11 12 14 15 16 106 206 1003 1006".split()))
        self.assertIn("approved void", rows["0"]["processorText"])
        for detail in ("awaiting review", "immediate response", "ORIGRESULT"):
            self.assertIn(detail, rows["1"]["processorText"])
        self.assertTrue(all(r["errorKind"] == "gateway_state" and r["cardStatus"] == "unknown" and
                            not r["rules"] and "tested" not in r for r in rows.values()))

    def test_payflow_verification_guidance(self):
        scope = ("paypal", "payflow-gateway")
        for code, meaning in (("Y", "is international"), ("N", "from the US"), ("X", "could not determine")):
            with self.subTest(code=code):
                self.assertIn(meaning, INDEX[(*scope, "IAVS", code)]["processorText"])
        mismatch = INDEX[(*scope, "CVV2MATCH", "N")]
        self.assertIn("issuer may still approve", mismatch["processorText"])
        self.assertEqual(mismatch["cardStatus"], "unknown")

    def test_payflow_processor_verification(self):
        scope = ("paypal", "payflow-paypal-processor")
        avs = {"YN": "AB", "NN": "CN", "YY": "DFXY", "XX": "EGIRSU", "NY": "PWZ"}
        cvv = {"Y": "M", "N": "N", "X": "PSUX"}
        for field, outcomes, normalized_fields in (("PROCAVS", avs, ("AVSADDR", "AVSZIP")),
                                                   ("PROCCVV2", cvv, ("CVV2MATCH",))):
            rows = {key[3]: row for key, row in INDEX.items() if key[:3] == (*scope, field)}
            self.assertEqual(set(rows), set("".join(outcomes.values())))
            for flags, codes in outcomes.items():
                for code in codes:
                    with self.subTest(field=field, code=code):
                        row = rows[code]
                        for normalized_field, flag in zip(normalized_fields, flags, strict=True):
                            self.assertIn(f"{normalized_field}={flag}", row["processorText"])
                        self.assertEqual(row["baseAction"], "inspect_response")
                        self.assertEqual((row["cardStatus"], row["rules"]), ("unknown", []))
        self.assertIn("original transaction status", INDEX[(*scope, "PROCAVS", "R")]["processorText"])
        self.assertIn("issuer may still approve", INDEX[(*scope, "PROCCVV2", "N")]["processorText"])
        self.assertIn("no response", INDEX[(*scope, "PROCCVV2", "X")]["processorText"])

    def test_paypal_orders(self):
        scope = ("paypal", "orders-v2")
        def field(name):
            return {key[3]: row for key, row in INDEX.items() if key[:3] == (*scope, name)}

        response, avs, cvv, advice = [field("processor_response." + name) for name in
                                      ("response_code", "avs_code", "cvv_code", "payment_advice_code")]
        status = field("status")
        self.assertEqual([len(group) for group in (response, avs, cvv, advice, status)], [154, 24, 13, 15, 6])
        self.assertEqual(response["0R00"]["reason"], "payment_canceled")
        self.assertEqual(response["5950"]["errorKind"], "payment_decline")
        self.assertIn("Do not try this card again", response["5150"]["processorText"])
        self.assertEqual(set(avs), set("ABCDEFGIMNPRSUWXYZ01234") | {"Null"})
        self.assertEqual(set(cvv), set("EIMNPSUX01234"))
        self.assertEqual(set(status), {"CREATED", "SAVED", "APPROVED", "VOIDED", "COMPLETED", "PAYER_ACTION_REQUIRED"})
        for group in (response, avs, cvv, advice, status):
            for code, row in group.items():
                self.assertEqual(row["sources"][0]["quote"], code)
                self.assertRegex(row["sources"][0]["url"], r"/checkout_orders_v2[.]json#L[0-9]+$")
                self.assertEqual(row["rules"], [])
                self.assertNotIn("tested", row)
                self.assertNotIn("issuerCode", row)
        for code in ("0100", "9530"):
            self.assertEqual((response[code]["errorKind"], response[code]["baseAction"]), ("issuer_referral", "check_status_first"))
        for code in ("0800", "0960", "1000", "5200", "5920", "7600", "8100", "8110", "9100", "PPIF"):
            self.assertEqual(response[code]["baseAction"], "check_status_first", code)
        self.assertEqual({code for code,row in response.items() if row["cardStatus"] == "retire"}, {"5140", "5400", "9520"})
        for group in (avs, cvv, advice, status):
            self.assertEqual({row["cardStatus"] for row in group.values()}, {"unknown"})
        for code in ("E", "F", "W", "X"):
            self.assertEqual(avs[code]["reason"], "avs_ambiguous")
            self.assertIn("American Express", avs[code]["processorText"])
        self.assertEqual({row["errorKind"] for row in advice.values()}, {"network_advice"})
        for code in ("02", "03"):
            self.assertIn("Visa", advice[code]["processorText"])
            self.assertIn("Mastercard", advice[code]["processorText"])
        for code in ("24", "25", "26", "27", "28", "29", "30"):
            self.assertEqual(advice[code]["baseAction"], "check_status_first")
        self.assertIn("decline", status["COMPLETED"]["processorText"])
        self.assertIn("capture", status["APPROVED"]["processorText"])

    def test_stax(self):
        profile = ("stax", "stax-pay", "status")
        rows = {key[3]: row for key, row in INDEX.items() if key[:3] == profile}
        self.assertEqual(set(rows), {"SUCCESS", "FAILED", "PENDING"})
        for row in rows.values():
            self.assertEqual((row["errorKind"], row["cardStatus"], row["rules"]), ("gateway_state", "unknown", []))
            self.assertNotIn("issuerCode", row)

        unconfirmed = INDEX["stax", "stax-pay", "success", "false"]
        waiting = INDEX["stax", "stax-pay", "message", "terminalservice.waiting"]
        self.assertEqual((unconfirmed["reason"], waiting["reason"]), ("outcome_unconfirmed", "transaction_pending"))
        for row in (unconfirmed, waiting):
            self.assertEqual(row["baseAction"], "check_status_first")
            self.assertTrue({"https://docs.staxpayments.com/reference/charge",
                             "https://docs.staxpayments.com/reference/charge-queue"}
                            <= {source["url"] for source in row["sources"]})
        self.assertIn("waiting for the customer", waiting["processorText"])
        self.assertIn("queued", waiting["processorText"])

    def test_visa_decline_categories(self):
        profile = ("visa", "core-rules-2026-10-24", "responseCode")
        rows = {key[3]: row for key, row in INDEX.items() if key[:3] == profile}
        self.assertEqual(len(rows), 40)
        never = "Visa category 1: never resubmit"
        first = {code for code, row in rows.items() if never in row["processorText"]}
        self.assertEqual(first, {"04", "07", "12", "14", "15", "41", "43", "46", "57", "R0", "R1", "R3"})
        self.assertEqual(Counter(row["networkDeclineCategory"] for row in rows.values()), {1: 12, 2: 21, 3: 7})
        for code, row in rows.items():
            self.assertEqual((row["errorKind"], row["audience"], row["rules"]),
                             ("network_response" if code == "83" else "issuer_decline", "merchant", []))
            self.assertIn(f"Visa category {row['networkDeclineCategory']}: ", row["processorText"])
            self.assertTrue(all("visa-rules-public.pdf#page=" in source["url"] and source["quote"] == code
                                for source in row["sources"]))
            if code in first:
                # No category 1 entry sends the same credential again.
                self.assertIn(row["baseAction"], {"stop", "stop_recurring", "ask_new_card"})
            else:
                self.assertIn("limited to 20 in 30 days", row["processorText"])
        for code in ("R1", "R3"):
            self.assertEqual(len(rows[code]["sources"]), 2)
        self.assertEqual({code for code, row in rows.items() if row["cardStatus"] == "retire"},
                         {"04", "07", "14", "15", "41", "43", "46"})

    def test_range_validation(self):
        first = {"code": "097", "codeRange": {"first": "097", "last": "103"}}
        self.assertEqual(field_count([first, {"code": "097"}, {"code": "100"}], "[0-9]{3}"), 7)
        self.assertEqual(field_count([first, {"code": "97"}], "[0-9]{2,3}"), 8)
        for bounds in ({"first": "98", "last": "103"}, {"first": "097", "last": "10"},
                       {"first": "097", "last": "096"}, {"first": "097", "last": "10A"},
                       {"first": "097", "last": "１０３"}, {"first": "096", "last": "103"},
                       {"first": "097", "last": None}, {"first": "097"}):
            with self.subTest(bounds=bounds), self.assertRaises(ValueError):
                field_count([{"code": "097", "codeRange": bounds}], "[0-9]{3}")
        with self.assertRaisesRegex(ValueError, "Overlapping"):
            field_count([first, {"code": "103", "codeRange": {"first": "103", "last": "109"}}], "[0-9]{3}")
        with self.assertRaisesRegex(ValueError, "unreachable"):
            field_count([first], "097|103")

    def test_shared_field_requires_explicit_api(self):
        profiles = [{"processor": "sample", "api": api, "fields": {"status": 1, api: 1}} for api in ("one", "two")]
        rows = [{"processor": "sample", "api": p["api"], "field": field, "code": "01"}
                for p in profiles for field in p["fields"]]
        key = {"processor": "sample", "code": "01", "field": "status"}
        inputs = [key, {**key, "api": "two"}, {**key, "field": "one"}, {**key, "api": "two", "field": "one"}]
        invalid = {"error": "invalid_input"}
        answers = [invalid, {**key, "api": "two", "dataVersion": "v", "sources": []},
                   {**key, "field": "one", "api": "one", "dataVersion": "v", "sources": []}, invalid]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "clients", root / "clients")
            shutil.copy2(ROOT / "package.json", root)
            (root / "data").mkdir()
            catalog = fixture_catalog(rows, profiles, "v")
            (root / "data/catalog.json").write_text(json.dumps(catalog))
            for client, command in CLIENTS.items():
                with self.subTest(client=client):
                    self.assertEqual(client_results(command, inputs, root), answers)

    def test_exact_codes_override_ranges_in_all_clients(self):
        scope = {"processor": "example", "api": "v1", "field": "check"}
        range_row = {**scope, "code": "097", "reason": "general", "codeRange": {"first": "097", "last": "103"}}
        rows = [range_row, {**scope, "code": "097", "reason": "specific"}, {**scope, "code": "100", "reason": "specific"}]
        profile = {"processor": "example", "api": "v1", "fields": {"check": 7}, "codePatterns": {"check": "[0-9A-Z]{1,5}"}}
        codes = ["097", "098", "100", "103", "0A0", "97", "0100", "104"]
        inputs = [{**scope, "code": c} for c in codes]
        answers = ["specific", "general", "specific", "general", "unknown", "unknown", "unknown", "unknown"]
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "clients", root / "clients")
            shutil.copy2(ROOT / "package.json", root)
            (root / "data").mkdir()
            for records in (rows, list(reversed(rows))):
                (root / "data/catalog.json").write_text(json.dumps(fixture_catalog(records, [profile], "test")))
                for command in CLIENTS.values():
                    with self.subTest(client=command[0], range_first=records[0] is range_row):
                        parsed = client_results(command, inputs, root)
                        self.assertEqual([r["reason"] for r in parsed], answers)
                        self.assertEqual([r["code"] for r in parsed], codes)
                        self.assertEqual(["codeRange" in r for r in parsed], [a == "general" for a in answers])

    def test_braintree_merchant_advice(self):
        scope = ("braintree", "node", "merchantAdviceCode")
        advice = {key[3]: row for key, row in INDEX.items() if key[:3] == scope}
        self.assertEqual(set(advice), set("01 02 03 04 21 24 25 26 27 28 29 30 40 41 43".split()))
        self.assertIn("transaction_gateway_spec.js#L84", advice["01"]["sources"][-1]["url"])
        self.assertIn("no specific waiting period", advice["02"]["processorText"])
        self.assertEqual(advice["03"]["baseAction"], "stop")
        self.assertEqual(advice["21"]["baseAction"], "stop_recurring")
        for code, wait in zip(("24", "25", "26", "27", "28", "29", "30"),
                              ("one-hour", "24-hour", "two-day", "four-day", "six-day", "eight-day", "ten-day")):
            self.assertIn(wait, advice[code]["processorText"])
            self.assertEqual(advice[code]["baseAction"], "check_status_first")
        for row in advice.values():
            self.assertEqual((row["errorKind"], row["cardStatus"], row["rules"]), ("network_advice", "unknown", []))
            self.assertNotIn("processorDeclineType", row)
            self.assertNotIn("tested", row)

    def test_braintree_transactions(self):
        def field(name):
            return {key[3]: row for key, row in INDEX.items() if key[:3] == ("braintree", "node", name)}

        auth = field("processorResponseCode")
        settlement = field("processorSettlementResponseCode")
        statuses = field("status")
        rejections = field("gatewayRejectionReason")
        self.assertEqual(set(auth), {str(i) for i in (*range(1000, 1006), *range(2000, 2109), 3000)})
        self.assertEqual(set(settlement), {str(i) for i in (*range(4000, 4007), *range(4018, 4027))})
        generic = next(r for r in RANGES if identity(r)[:3] == ("braintree", "node", "processorResponseCode"))
        self.assertEqual((generic["code"], generic["codeRange"]), ("2109", {"first": "2109", "last": "2999"}))
        self.assertEqual(generic["sources"][0]["quote"], "2109-2999")
        self.assertEqual(generic["rules"], [])
        self.assertEqual(len(statuses), 13)
        self.assertEqual(len(rejections), 10)
        # Four Braintree SDKs use unrecognized as a placeholder for a value they do not know. The gateway never sends it.
        self.assertNotIn("unrecognized", statuses)
        self.assertNotIn("unrecognized", rejections)
        retry = rejections["excessive_retry"]
        self.assertEqual((retry["reason"], retry["baseAction"], retry["cardStatus"]), ("gateway_rejected", "stop", "unknown"))
        self.assertRegex(retry["sources"][0]["url"], r"/braintree/braintree_php/blob/[0-9a-f]{40}/lib/Braintree/Transaction\.php#L185$")
        self.assertEqual([source["quote"] for source in retry["sources"]],
                         ["excessive_retry", "EXCESSIVE_RETRY", "gatewayRejectionReason"])
        # A merchant can reject a missing or unsupported check, so the reason alone never establishes a mismatch.
        for code in ("avs", "cvv", "avs_and_cvv"):
            self.assertEqual((rejections[code]["baseAction"], rejections[code]["cardStatus"]), ("inspect_response", "unknown"))
        returns = field("achReturnCode")
        nacha = {key[3] for key in INDEX if key[:3] == ("nacha", "ach", "returnCode")}
        self.assertEqual(set(returns), nacha | {"RJCT"})
        listed = {"R01", "R02", "R03", "R07", "R08", "R10", "R29"}
        for code, row in returns.items():
            self.assertIn("/guides/payment-methods/ach#", row["sources"][0]["url"])
            # A return Braintree does not list cites the sentence that refers to Nacha.
            self.assertEqual(row["sources"][0]["quote"].startswith(code + ": "), code in listed)
            if code == "RJCT":
                self.assertEqual((row["reason"], row["errorKind"], row["baseAction"]),
                                 ("invalid_request", "processor_error", "fix_request"))
                continue
            standard = INDEX["nacha", "ach", "returnCode", code]
            for name in ("reason", "errorKind", "audience", "cardStatus", "baseAction", "processorText"):
                self.assertEqual(row[name], standard[name], (code, name))
            self.assertEqual(row["sources"][2:], standard["sources"])
        self.assertEqual(set(field("processorResponseType")), {"approved", "soft_declined", "hard_declined"})
        for name in ("avsStreetAddressResponseCode", "avsPostalCodeResponseCode"):
            self.assertEqual(set(field(name)), set("MNUIAB"))
        self.assertEqual(set(field("avsErrorResponseCode")), set("SE"))
        self.assertEqual(set(field("cvvResponseCode")), set("MNUIABS"))
        self.assertEqual({r["errorKind"] for r in rejections.values()}, {"gateway_rejection"})
        self.assertIn("child", statuses["settlement_confirmed"]["processorText"])
        self.assertIn("submitted for settlement", auth["1005"]["processorText"])
        self.assertEqual(auth["2031"]["baseAction"], "fix_merchant_setup")
        self.assertEqual(auth["2031"]["audience"], "merchant")
        self.assertIn("zero-dollar", auth["2031"]["processorText"])
        self.assertIn("Retry All Failed $0", auth["2031"]["processorText"])
        self.assertEqual((auth["2047"]["reason"], auth["2047"]["cardStatus"], auth["2047"]["baseAction"]),
                         ("card_retention_requested", "retire", "ask_new_card"))
        self.assertIn("lost or stolen", auth["2047"]["processorText"])
        self.assertIn("online payment", auth["2047"]["processorText"])
        stored = [*auth.values(), generic]
        self.assertEqual(Counter(r["processorDeclineType"] for r in stored if "processorDeclineType" in r),
                         {"hard": 83, "soft": 28})
        self.assertEqual({r["code"] for r in stored if "processorDeclineType" not in r},
                         {"1000", "1001", "1002", "1003", "1004", "1005"})
        self.assertEqual(generic["processorDeclineType"], "soft")
        self.assertEqual(auth["2031"]["processorDeclineType"], "hard")
        for code, row in statuses.items():
            self.assertIn("/braintree_node/blob/", row["sources"][0]["url"])
            if code == "authorizing":
                self.assertEqual(len(row["sources"]), 1)
            else:
                self.assertEqual(row["sources"][1]["url"], "https://developer.paypal.com/braintree/docs/reference/general/statuses#"
                                 + code.replace("_", "-"))
        self.assertIn("sending the transaction to the processor", statuses["failed"]["processorText"])
        for code in ("2011", "2041", "2043", "2044"):
            self.assertEqual((auth[code]["errorKind"], auth[code]["baseAction"]), ("issuer_referral", "check_status_first"))
        for code in ("2012", "2013"):
            self.assertEqual((auth[code]["cardStatus"], auth[code]["baseAction"]), ("unknown", "stop"))
        self.assertEqual({code for code,r in auth.items() if r["cardStatus"] == "retire"}, {"2004", "2047", "2053", "2108"})
        for key,row in INDEX.items():
            if key[:2] == ("braintree", "node"):
                if key[2] != "processorResponseCode":
                    self.assertNotIn("processorDeclineType", row)
                self.assertEqual(row["rules"], [])
                self.assertNotIn("tested", row)
                self.assertNotIn("issuerCode", row)

    def test_plaid_auth_applicability(self):
        from build_plaid import applies_to_auth
        for cell in ("Auth", "Signal, **[Auth](https://plaid.com/docs/auth/)**, Assets", "All institution-based products"):
            self.assertTrue(applies_to_auth(cell), cell)
        for cell in ("All institution-based products except Auth", "Income, Auth only in Link", "Identity, Invest Auth"):
            self.assertFalse(applies_to_auth(cell), cell)

    def test_plaid_auth_webhooks(self):
        profile, = (p for p in CATALOG["processors"] if (p["processor"], p["api"]) == ("plaid", "auth-webhooks-2020-09-14"))
        self.assertEqual(profile["fields"], {"webhook_code": 4, "status": 2})
        rows = {key[2:]: row for key, row in INDEX.items() if key[:2] == ("plaid", "auth-webhooks-2020-09-14")}
        self.assertEqual({key: (row["reason"], row["baseAction"]) for key, row in rows.items()}, {
            ("webhook_code", "AUTOMATICALLY_VERIFIED"): ("processing_complete", "no_action"),
            ("webhook_code", "VERIFICATION_EXPIRED"): ("verification_failed", "contact_customer"),
            ("webhook_code", "DEFAULT_UPDATE"): ("api_information", "inspect_response"),
            ("webhook_code", "SMS_MICRODEPOSITS_VERIFICATION"): ("verification_result_unavailable", "inspect_response"),
            ("status", "MANUALLY_VERIFIED"): ("processing_complete", "no_action"),
            ("status", "VERIFICATION_FAILED"): ("verification_failed", "contact_customer"),
        })
        # Verifying an account or refreshing its numbers says nothing about a transfer.
        for key in (("webhook_code", "AUTOMATICALLY_VERIFIED"), ("status", "MANUALLY_VERIFIED")):
            self.assertIn("does not show that a transfer settled", rows[key]["processorText"])
        self.assertNotRegex(rows["webhook_code", "DEFAULT_UPDATE"]["processorText"], r"(?i)settle|paid|complete")
        for row in rows.values():
            self.assertEqual((row["errorKind"], row["audience"], row["cardStatus"], row["rules"]),
                             ("gateway_state", "merchant", "unknown", []))
            self.assertEqual([urlsplit(source["url"]).netloc for source in row["sources"]],
                             ["plaid.com", "github.com", "github.com"])

    def test_dwolla_ach(self):
        rows = {(k[2], k[3]): r for k, r in INDEX.items() if k[:2] == ("dwolla", "ach-transfers")}
        returns = {code: row for (field, code), row in rows.items() if field == "code"}
        self.assertEqual(set(returns), set("R01 R02 R03 R04 R05 R06 R07 R08 R09 R10 R11 R12 R13 R14 R15 R16 R17 R20 R22 R23 R29 R31 R37 R38 R51".split()))
        self.assertEqual({code for field, code in rows if field == "status"}, {"pending", "processed", "cancelled", "failed"})
        self.assertIn("suspending", returns["R10"]["processorText"])
        self.assertIn("deactivating", returns["R11"]["processorText"])
        self.assertIn("processed ACH transfer can still be returned", rows["status", "processed"]["processorText"])
        self.assertTrue(all(row["rules"] == [] and "tested" not in row for row in rows.values()))

    def test_dwolla_failure_events(self):
        events = [r for (processor, api, field, _), r in INDEX.items()
                  if (processor, api, field) == ("dwolla", "ach-failure-events", "topic")]
        self.assertEqual(len(events), 9)
        self.assertTrue(all(r["errorKind"] == "gateway_state" and r["cardStatus"] == "unknown"
                            and not r["rules"] and "tested" not in r for r in events))
        self.assertEqual({r["code"] for r in events if r["baseAction"] == "pause_customer_transfers"},
                         {"customer_deactivated", "customer_suspended"})
        removed = next(r for r in events if r["code"] == "customer_funding_source_removed")
        self.assertEqual(removed["baseAction"], "inspect_response")
        self.assertIn("If another bank payment is appropriate", removed["processorText"])

    def test_de39(self):
        profile = ("iso8583", "iso8583tool-spec87ascii", "39")
        rows = {key[3]: row for key, row in INDEX.items() if key[:3] == profile}
        self.assertEqual(len(rows), 37)
        self.assertEqual({code for code, row in rows.items() if row["cardStatus"] != "unknown"},
                         {"41", "43", "54"})
        for code in ("41", "43", "54"):
            self.assertEqual(rows[code]["cardStatus"], "retire")
        for code in ("01", "02", "06", "19", "91", "94", "96"):
            self.assertEqual(rows[code]["baseAction"], "check_status_first")
        self.assertEqual(rows["55"]["audience"], "merchant")
        self.assertEqual(rows["30"]["audience"], "developer")
        self.assertEqual(rows["75"]["audience"], "customer")
        for row in rows.values():
            self.assertEqual(row["errorKind"], "network_response")
            self.assertEqual(row["rules"], [])
            self.assertNotIn("tested", row)
            self.assertNotIn("issuerCode", row)
            self.assertNotEqual(row["baseAction"], "retry")

    def test_optimized_wire_verifier(self):
        checks = [
            ("verify_unknowns({'01'}, {'01': (1, 'Referral')})", "Unknown controls"),
            ("verify_message('01', {'mti':'0110', 'fields':{'39':'02'}}, {})", "did not round-trip"),
            ("verify_message('01', {'mti':'0110', 'fields':{'39':'01'}}, {'01':(1, 'Referral')})",
             "decoded assignment differs"),
        ]
        for expression, message in checks:
            with self.subTest(check=message):
                result = subprocess.run(
                    [sys.executable, "-O", "-B", "-c",
                     "from verify_de39_wire import verify_message, verify_unknowns;" + expression],
                    cwd=ROOT / "scripts", capture_output=True, text=True, timeout=10)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(message, result.stderr)

    def test_offline_catalog_refresh_and_isolation(self):
        key = {"processor": "test", "field": "0", "code": "1"}
        profile = {"processor": "test", "api": "v1", "fields": {"0": 1}}
        row = {**key, "api": "v1", "sources": [{"quote": "old"}]}
        fixture = json.dumps(fixture_catalog([row], [profile], "old"))
        python = """import json, os, sys
from pathlib import Path
sys.path.insert(0, 'clients/python')
from decline import lookup, processors
key = json.load(sys.stdin)
lookup(key)['sources'][0]['quote'] = 'changed'
del processors()[0]['fields']['0']
print(lookup(key)['sources'][0]['quote'])
os.replace('data/next.json', 'data/catalog.json')
print(lookup(key)['sources'][0]['quote'], lookup(key)['dataVersion'])
path = Path('data/catalog.json')
path.write_bytes(path.read_bytes().replace(b'"new"', b'"now"'))
updated = lookup(key)
assert (updated['sources'][0]['quote'], updated['dataVersion']) == ('now', 'now')
"""
        php = r"""namespace Decline {
            function stream_get_contents($file) {
                $GLOBALS['catalogReads'] = ($GLOBALS['catalogReads'] ?? 0) + 1;
                return \stream_get_contents($file);
            }
        }
        namespace {
        require 'clients/php/decline.php';
        $key = json_decode(stream_get_contents(STDIN), true);
        $row = Decline\lookup($key);
        $row['sources'][0]['quote'] = 'changed';
        $profiles = Decline\processors();
        unset($profiles[0]['fields']->{'0'});
        Decline\catalog()->sources[0]->quote = 'changed';
        echo Decline\lookup($key)['sources'][0]['quote'], PHP_EOL;
        if ($GLOBALS['catalogReads'] !== 1) throw new RuntimeException('Warm lookup read the catalog again');
        rename('data/next.json', 'data/catalog.json');
        $updated = Decline\lookup($key);
        echo $updated['sources'][0]['quote'], ' ', $updated['dataVersion'], PHP_EOL;
        if ($GLOBALS['catalogReads'] !== 2) throw new RuntimeException('Replacement did not read once');
        }"""
        with TemporaryDirectory() as tmp:
            root = Path(tmp)
            shutil.copytree(ROOT / "clients", root / "clients")
            (root / "data").mkdir()
            for command in ([sys.executable, "-B", "-c", python], ["php", "-r", php]):
                with self.subTest(client=command[0]):
                    for name, text in (("catalog", fixture), ("next", fixture.replace('"old"', '"new"'))):
                        path = root / "data" / (name + ".json")
                        path.write_text(text, encoding="utf-8")
                        os.utime(path, (1000, 1000))
                    result = subprocess.run(command, cwd=root, input=json.dumps(key), text=True,
                                            capture_output=True, check=True, timeout=10)
                    self.assertEqual(result.stdout.splitlines(), ["old", "new new"])

    def test_python_raw_decision_uses_one_transaction(self):
        script = """import sys
sys.path.insert(0, 'clients/python')
from decline import decide, inspect

class Response(dict):
    reads = 0

    def __getitem__(self, key):
        if key == "transactionResponse":
            self.reads += 1
            if self.reads > 1:
                return {"responseCode": "2", "avsResultCode": "N"}
        return super().__getitem__(key)

    def get(self, key, default=None):
        return self[key] if key in self else default

def request(body):
    return {"processor": "authorize.net", "operation": "transaction", "response": body}

transaction = {"responseCode": "4", "avsResultCode": "Y"}
reference = request({"transactionResponse": transaction})
for wrapped in (False, True):
    record = Response(transactionResponse=transaction, unrelated=object())
    body = {"createTransactionResponse": record} if wrapped else record
    assert inspect(request(body)) == inspect(reference)
    assert decide(request(body)) == decide(reference)
    assert record.reads == 0

class Stored(dict):
    def __getitem__(self, key):
        raise AssertionError("Use the stored field")
    get = __getitem__

class StoredList(list):
    def __iter__(self):
        raise AssertionError("Use the stored elements")

tx = Stored(responseCode="2", errors=StoredList([Stored(errorCode="27")]), avsResultCode="Y")
body = Stored(createTransactionResponse=Stored(transactionResponse=tx, unrelated=object()))
expected = {"transactionResponse": {"responseCode": "2", "errors": [{"errorCode": "27"}], "avsResultCode": "Y"}}
assert decide(request(body)) == decide(request(expected))
"""
        subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT, check=True, timeout=10)

    def test_python_catalog_warm_reads(self):
        script = """import os, sys
sys.path.insert(0, 'clients/python')
from unittest.mock import patch
import decline
from decline import inspect, lookup, processors

catalog = os.path.abspath('data/catalog.json')
reads = []
def observe(frame, event, call):
    if event == 'c_call' and call.__name__ in ('read', 'readinto', 'readall'):
        if getattr(call.__self__, 'name', None) == catalog:
            reads.append(call.__name__)

key = {'processor': 'nacha', 'api': 'ach', 'field': 'returnCode', 'code': 'R01'}
request = {'processor': 'nacha', 'operation': 'returnEntry', 'response': {'returnCode': 'R01'}}
sys.setprofile(observe)
assert lookup(key)['reason'] == 'insufficient_funds'
assert len(reads) == 1, reads
for _ in range(2):
    assert processors()
    assert inspect(request)['primary']['reason'] == 'insufficient_funds'
    assert lookup(key)['reason'] == 'insufficient_funds'
sys.setprofile(None)
assert len(reads) == 1, reads
request = {"processor": "authorize.net", "operation": "transaction",
           "response": {"transactionResponse": {"responseCode": "4", "avsResultCode": "Y"}}}
with patch.object(decline, "_catalog", wraps=decline._catalog) as load:
    assert decline.decide(request)["primaryDecision"]["usedContext"] == ["avs"]
    load.assert_called_once_with()
"""
        subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT, check=True, timeout=10)

    @unittest.skipUnless(hasattr(os, "fork"), "requires POSIX fork")
    def test_python_catalog_in_forked_worker(self):
        script = """import json, os, signal, sys
sys.path.insert(0, 'clients/python')
from decline import processors

load = json.load
def fork_during_load(source):
    json.load = load
    child = os.fork()
    if child == 0:
        signal.alarm(3)
        os._exit(0 if processors() else 1)
    _, status = os.waitpid(child, 0)
    assert status == 0, status
    return load(source)

json.load = fork_during_load
assert processors()
"""
        subprocess.run([sys.executable, "-B", "-c", script], cwd=ROOT, check=True, timeout=10)

    def test_javascript_authorizenet_status(self):
        script = """
import assert from "node:assert/strict";
import { decline, lookup } from "@pwngh/decline";

const { status } = decline.authorizeNet;
const scope = { processor: "authorize.net", api: "json", field: "transactionResponse.responseCode" };
for (const code of ["4", "04", 4]) {
  assert.deepEqual(status({ code }), lookup({ ...scope, code }));
}
const held = status({ code: "4" });
assert.equal(held.reason, "held_for_review");
assert.equal(held.baseAction, "check_status_first");
assert.ok(held.sources.length && held.dataVersion);
assert.deepEqual(status({ code: "04" }), { reason: "unknown", code: "04", dataVersion: held.dataVersion });
assert.deepEqual(status({ code: 4 }), { error: "invalid_input" });
for (const input of [null, {}, Object.create({ code: "4" }), { code: "4", extra: true }]) {
  assert.deepEqual(status(input), { error: "invalid_input" });
}
"""
        subprocess.run(["node", "--input-type=module", "-"], cwd=ROOT, input=script,
                       text=True, check=True, timeout=10)

    def test_clients(self):
        inputs = [case["input"] for case in CASES]
        for client, command in CLIENTS.items():
            with self.subTest(client=client):
                results = client_results(command, inputs, ROOT)
                self.assertEqual(len(results), len(CASES))
                for case, result in zip(CASES, results):
                    with self.subTest(case=case["name"]):
                        self.assertEqual(result, expected(case))

    def test_sitemap_matches_published_html_and_canonical_urls(self):
        docs = ROOT / "docs"
        site = "https://pwngh.github.io/decline/"
        paths = ["index.html", "usage.html", "reference.html"]
        paths.extend(p.relative_to(docs).as_posix() for folder in ("providers", "categories")
                     for p in (docs / folder).glob("*.html"))
        sitemap = ElementTree.parse(docs / "sitemap.xml")
        locations = sitemap.findall("{*}url/{*}loc")
        expected = [site if path == "index.html" else site + path for path in paths]
        self.assertCountEqual([loc.text for loc in locations], expected)
        for path, url in zip(paths, expected):
            with self.subTest(path=path):
                head = (docs / path).read_text(encoding="utf-8").split("</head>", 1)[0]
                self.assertIn(f'<link rel="canonical" href="{url}">', head)
                self.assertIn(f'<meta property="og:url" content="{url}">', head)

    def test_docs_build_reproducibility_and_repair(self):
        def run(root, seed, *args):
            return subprocess.run([sys.executable, "-B", "scripts/build_docs.py", *args], cwd=root,
                                  env={**os.environ, "PYTHONHASHSEED": seed}, capture_output=True,
                                  text=True, timeout=30)

        def snapshot(docs):
            return {p.relative_to(docs).as_posix(): sha256(p.read_bytes()).digest()
                    for p in docs.rglob("*") if p.is_file()}

        def clean_build(root, seed):
            docs = root / "docs"
            docs.mkdir(parents=True)
            shutil.copyfile(ROOT / "README.md", root / "README.md")
            for name in ("scripts", "clients", "contracts", "data", "examples", "skills"):
                shutil.copytree(ROOT / name, root / name)
            shutil.copytree(ROOT / "docs/examples", docs / "examples")
            shutil.copyfile(ROOT / "docs/merchant-test-vectors.json", docs / "merchant-test-vectors.json")
            for asset in (ROOT / "docs").iterdir():
                if asset.suffix in (".css", ".js", ".mjs", ".png", ".webp"):
                    shutil.copyfile(asset, docs / asset.name)
            for note in ("providers/guide.html", "inspect/notes.md", "examples/guide.mjs"):
                path = docs / note
                path.parent.mkdir(exist_ok=True)
                path.write_text("hand-authored", encoding="utf-8")
            build = run(root, seed)
            self.assertEqual(build.returncode, 0, build.stderr)
            return docs

        with TemporaryDirectory() as tmp:
            expected = snapshot(clean_build(Path(tmp) / "first", "1"))
            root = Path(tmp) / "second"
            docs = clean_build(root, "42")
            self.assertEqual(snapshot(docs), expected)
            (docs / "search-index.json").write_text("stale", encoding="utf-8")
            (docs / "sitemap.xml").unlink()
            empty_dir = docs / "inspect/empty.mjs"
            empty_dir.mkdir()
            shutil.copyfile(docs / "providers/stripe.html", docs / "providers/retired.html")
            shutil.copyfile(docs / "inspect/wire.mjs", docs / "inspect/retired.mjs")
            shutil.copyfile(docs / "inspect/data.json", docs / "inspect/retired.json")
            before_check = snapshot(docs)
            checked = run(root, "42", "--check")
            self.assertNotEqual(checked.returncode, 0)
            for name in ("search-index.json", "sitemap.xml", "providers/retired.html",
                         "inspect/retired.mjs", "inspect/retired.json"):
                self.assertIn(name, checked.stderr)
            self.assertEqual(snapshot(docs), before_check)

            unknown_files = ("inspect/custom.mjs", "inspect/custom.json")
            for name in unknown_files:
                (docs / name).write_text("hand-authored", encoding="utf-8")
            with_unknown = snapshot(docs)
            for args in (("--check",), ()):
                protected = run(root, "42", *args)
                self.assertNotEqual(protected.returncode, 0)
                for name in unknown_files:
                    self.assertIn(name, protected.stderr)
                self.assertEqual(snapshot(docs), with_unknown)
            for name in unknown_files:
                (docs / name).unlink()

            rebuilt = run(root, "42")
            self.assertEqual(rebuilt.returncode, 0, rebuilt.stderr)
            self.assertEqual(snapshot(docs), expected)
            self.assertTrue(empty_dir.is_dir())
            checked = run(root, "42", "--check")
            self.assertEqual(checked.returncode, 0, checked.stderr)

    def test_http_lists_every_lookup_key_under_its_processor_api_and_field(self):
        expected = defaultdict(lambda: defaultdict(lambda: defaultdict(list)))
        for processor, api, field, code in sorted(PUBLISHED):
            expected[processor][api][field].append(code)
        with local_api() as port:
            for processor, profiles in expected.items():
                path = "/v1/" + quote(processor, safe="") + "/codes"
                with self.subTest(processor=processor), urlopen(f"http://127.0.0.1:{port}{path}", timeout=5) as response:
                    self.assertEqual(response.status, 200)
                    listing = json.load(response)
                    self.assertEqual(listing["processor"], processor)
                    self.assertEqual(listing["dataVersion"], VERSION)
                    self.assertCountEqual(listing["profiles"], [
                        {"api": api, "fields": fields} for api, fields in profiles.items()
                    ])

    def test_http(self):
        with local_api() as port:
            url = f"http://127.0.0.1:{port}"
            with urlopen(url + "/v1/processors", timeout=5) as response:
                self.assertEqual(response.status, 200)
                self.assertEqual(json.load(response), CATALOG["processors"])
            for path in ("/", "/explorer.mjs", "/explorer.css", "/lookup.mjs", "/icon.png", "/wordmark.png"):
                with self.subTest(path=path):
                    with self.assertRaises(HTTPError) as caught:
                        urlopen(url + path, timeout=5)
                    with caught.exception as error:
                        self.assertEqual(error.code, 404)
                        self.assertEqual(error.headers.get_content_type(), "application/json")
                        self.assertEqual(error.headers["Access-Control-Allow-Origin"], "*")
                        self.assertEqual(json.load(error), {"error": "route_not_found"})
            for case in CASES:
                if not case.get("http", True):
                    continue
                with self.subTest(case=case["name"]):
                    parts = [case["input"][k] for k in ("processor", "api", "field", "code") if k in case["input"]]
                    path = "/v1/" + "/".join(quote(part, safe="") for part in parts)
                    try:
                        response = urlopen(url + path, timeout=5)
                    except HTTPError as error:
                        response = error
                    with response:
                        self.assertEqual(response.status, case["status"])
                        self.assertEqual(json.load(response), http_expected(expected(case)))
            with self.assertRaises(HTTPError) as caught:
                urlopen(url + "/v1/processors?extra=sample", timeout=5)
            with caught.exception as error:
                self.assertEqual(error.code, 400)
                self.assertNotIn("sample", error.read().decode())


if __name__ == "__main__":
    unittest.main()
