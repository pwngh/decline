"""Replay the public fixtures from the consumer directory created by install-clients.sh."""

import json
import os
import subprocess
import sys

from contextlib import closing
from datetime import date
from http.client import HTTPConnection
from pathlib import Path
from threading import Timer
from urllib.parse import quote

from decline import inspect, lookup

# The installed-client test runs with python -I, which omits the script directory.
test_dir = Path(__file__).resolve().parent
sys.path[:0] = [str(test_dir), str(test_dir.parent / "scripts")]
from catalog_format import catalog_entries
from http_fixture import http_expected


JS = """import {inspect, lookup} from '@pwngh/decline';
import {readFileSync} from 'node:fs';
const {method, input} = JSON.parse(readFileSync(0, 'utf8'));
console.log(JSON.stringify(({inspect, lookup})[method](input)));"""

PHP = r"""require 'vendor/autoload.php' ;
$case = json_decode(stream_get_contents(STDIN), false, 512, JSON_THROW_ON_ERROR) ;
$result = $case->method === 'inspect' ? \Decline\inspect($case->input) : \Decline\lookup($case->input) ;
echo json_encode($result, JSON_THROW_ON_ERROR) ;"""


def consumer(command, case):
    run = subprocess.run(command, input=json.dumps(case), text=True,
                         stdout=subprocess.PIPE, check=True, timeout=15)
    return json.loads(run.stdout)


def compare(expected, actual, path, *, subset=False):
    assert type(actual) is type(expected), f"{path}: expected {type(expected).__name__}, got {actual!r}"
    if isinstance(expected, dict):
        if "error" in expected or expected.get("reason") == "unknown":
            subset = False
        if not subset:
            assert expected.keys() == actual.keys(), f"{path}: different object keys"
        for key, value in expected.items():
            assert key in actual, f"{path}: missing {key}"
            compare(value, actual[key], f"{path}.{key}", subset=subset)
    elif isinstance(expected, list):
        assert len(actual) == len(expected), f"{path}: different array lengths"
        for i, value in enumerate(expected):
            compare(value, actual[i], f"{path}[{i}]", subset=subset)
    else:
        assert actual == expected, f"{path}: expected {expected!r}, got {actual!r}"


def check_http(port, method, path, status, result, *, payload=None):
    with closing(HTTPConnection("127.0.0.1", port, timeout=5)) as connection:
        if method == "POST":
            connection.request(method, path, json.dumps(payload), {"Content-Type": "application/json"})
        else:
            connection.request(method, path)
        with connection.getresponse() as response:
            compare(status, response.status, "HTTP status")
            compare("application/json", response.headers.get_content_type(), "HTTP content type")
            compare(http_expected(result), json.load(response), "HTTP body")


def check_catalog_decision(entries, version, scope, expected, actual):
    compare(version, actual.get("dataVersion"), "dataVersion")
    if expected.get("reason") == "unknown":
        return

    code = expected["code"]
    stored_code = expected.get("codeRange", {}).get("first", code)
    row = entries[(*scope, stored_code)]
    compare({**row, "code": code, "dataVersion": version}, actual, f"catalog {scope} {code}")


def replay(case, entries, version, port):
    method, payload = case["method"], case["input"]
    result = {"inspect": inspect, "lookup": lookup}[method](payload)
    expected = case["expected"]
    compare(expected, result, "expected", subset=True)
    if method == "lookup" and "error" not in expected:
        scope = (payload["processor"], payload.get("api", result.get("api")), payload["field"])
        check_catalog_decision(entries, version, scope, expected, result)
    elif method == "inspect" and "signals" in expected:
        profile = (expected["processor"], expected["api"])
        if expected.get("primary") is not None:
            primary = expected["primary"]
            check_catalog_decision(entries, version, (*profile, primary["field"]), primary, result["primary"])
        for signal, actual in zip(expected["signals"], result["signals"]):
            if "error" not in signal["result"]:
                check_catalog_decision(entries, version, (*profile, signal["field"]), signal["result"], actual["result"])

    for name, command in (("JavaScript", ["node", "--input-type=module", "-e", JS]),
                          ("PHP", ["php", "-r", PHP])):
        compare(result, consumer(command, case), name)

    keys = ("processor", "api", "field", "code")
    if isinstance(payload, dict) and "api" not in payload:
        keys = ("processor", "field", "code")
    can_get = (method == "lookup" and isinstance(payload, dict) and set(payload) == set(keys)
               and all(isinstance(payload[k], str) for k in keys))
    assert can_get == ("httpStatus" in case), "httpStatus must identify every exact string lookup"
    if can_get:
        path = "/v1/" + "/".join(quote(payload[k], safe="") for k in keys)
        check_http(port, "GET", path, case["httpStatus"], result)
        return "GET"
    if method == "inspect":
        status = 400 if "error" in case["expected"] else 200
        check_http(port, "POST", "/v1/inspect", status, result, payload=payload)
        return "POST"


def check_installed_python(vectors):
    """Exercise the minimum runtimes without requiring a Node or PHP installation."""
    assert vectors["cases"], "empty merchant fixture corpus"
    for case in vectors["cases"]:
        method = {"lookup": lookup, "inspect": inspect}[case["method"]]
        compare(case["expected"], method(case["input"]), case["id"], subset=True)

    # The event envelope has a different field-selection path from a bare charge.
    report = inspect({
        "processor": "affinipay",
        "response": {
            "type": "transaction.failed",
            "data": {"type": "CHARGE", "status": "FAILED", "failure_code": "settlement_failed"},
        },
    })
    compare("settlement_failure", report["primary"]["reason"], "AffiniPay failure event")
    print(f"Passed {len(vectors['cases'])} merchant cases and the AffiniPay event.")


def main():
    vectors = json.loads(Path(sys.argv[1]).read_bytes())
    if sys.argv[2:] == ["--python-only"]:
        return check_installed_python(vectors)
    compare(1, vectors["formatVersion"], "formatVersion")
    catalog = json.loads(Path("node_modules/@pwngh/decline/data/catalog.json").read_bytes())
    compare(vectors["dataVersion"], catalog["dataVersion"], "bundled catalog version")
    entries = {(r["processor"], r["api"], r["field"], r["code"]): r for r in catalog_entries(catalog)}
    ids = set()
    assert vectors["cases"], "empty merchant fixture corpus"
    for case in vectors["cases"]:
        case_id = case["id"]
        assert isinstance(case_id, str) and case_id.strip() and case_id not in ids, f"invalid or duplicate id: {case_id}"
        ids.add(case_id)
        assert isinstance(case["expected"], dict) and case["expected"], f"{case_id}: missing expected fields"
        origin = case["provenance"]
        assert origin["kind"] in {"synthetic", "documented_excerpt", "sandbox_observation"}, f"{case_id}: unknown origin"
        assert origin["note"].strip(), f"{case_id}: missing provenance note"
        if origin["kind"] != "synthetic":
            assert origin["url"].startswith("https://"), f"{case_id}: missing evidence URL"
        if origin["kind"] == "sandbox_observation":
            assert origin["endpoint"].startswith("https://"), f"{case_id}: missing sandbox endpoint"
            assert date.fromisoformat(origin["observedAt"]).isoformat() == origin["observedAt"], case_id

    server = ["node", "node_modules/@pwngh/decline/api/server.mjs"]
    with subprocess.Popen(server, env={**os.environ, "PORT": "0"}, stdout=subprocess.PIPE, text=True) as api:
        deadline = Timer(10, api.kill)
        deadline.start()
        try:
            startup = api.stdout.readline().strip()
            deadline.cancel()
            prefix = "Local API at http://127.0.0.1:"
            assert startup.startswith(prefix), f"API startup failed: {startup!r}"
            port = int(startup[len(prefix):])
            requests = []
            for case in vectors["cases"]:
                try:
                    requests.append(replay(case, entries, vectors["dataVersion"], port))
                except Exception as error:
                    raise AssertionError(f"{case['id']}: {error}") from error
        finally:
            deadline.cancel()
            api.kill()

    print(f"Merchant vectors: {len(vectors['cases'])} each in installed JavaScript, Python and PHP; "
          f"{requests.count('GET')} GET and {requests.count('POST')} POST over HTTP.")


if __name__ == "__main__":
    main()
