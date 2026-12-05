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


JS = """import {inspect, lookup} from 'decline';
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


def replay(case, version, port):
    method, payload = case["method"], case["input"]
    result = {"inspect": inspect, "lookup": lookup}[method](payload)
    compare(case["expected"], result, "expected", subset=True)
    for name, command in (("JavaScript", ["node", "--input-type=module", "-e", JS]),
                          ("PHP", ["php", "-r", PHP])):
        compare(result, consumer(command, case), name)

    # Every matched or well-formed unknown lookup carries the public artifact's data version.
    decisions = [result] if method == "lookup" else [
        result.get("primary"), *(signal["result"] for signal in result.get("signals", []))]
    for decision in decisions:
        if decision is not None and "reason" in decision:
            compare(version, decision.get("dataVersion"), "dataVersion")

    keys = ("processor", "api", "field", "code")
    if isinstance(payload, dict) and "api" not in payload:
        keys = ("processor", "field", "code")
    can_get = (method == "lookup" and isinstance(payload, dict) and set(payload) == set(keys)
               and all(isinstance(payload[k], str) for k in keys))
    assert can_get == ("httpStatus" in case), "httpStatus must identify every exact string lookup"
    if can_get:
        path = "/v1/" + "/".join(quote(payload[k], safe="") for k in keys)
        with closing(HTTPConnection("127.0.0.1", port, timeout=5)) as connection:
            connection.request("GET", path)
            with connection.getresponse() as response:
                compare(case["httpStatus"], response.status, "HTTP status")
                compare(result, json.load(response), "HTTP body")
    return can_get


def main():
    vectors = json.loads(Path(sys.argv[1]).read_bytes())
    compare(1, vectors["formatVersion"], "formatVersion")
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

    server = ["node", "node_modules/decline/api/server.mjs"]
    with subprocess.Popen(server, env={**os.environ, "PORT": "0"}, stdout=subprocess.PIPE, text=True) as api:
        deadline = Timer(10, api.kill)
        deadline.start()
        try:
            startup = api.stdout.readline().strip()
            deadline.cancel()
            prefix = "Local API at http://127.0.0.1:"
            assert startup.startswith(prefix), f"API startup failed: {startup!r}"
            port = int(startup[len(prefix):])
            http_count = 0
            for case in vectors["cases"]:
                try:
                    http_count += replay(case, vectors["dataVersion"], port)
                except Exception as error:
                    raise AssertionError(f"{case['id']}: {error}") from error
        finally:
            deadline.cancel()
            api.kill()

    print(f"Merchant vectors: {len(vectors['cases'])} each in installed JavaScript, Python and PHP; "
          f"{http_count} over HTTP.")


if __name__ == "__main__":
    main()
