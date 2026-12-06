import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { decline, lookup, processors } from "@pwngh/decline";
import operations from "../clients/operations.json" with { type: "json" };
import cases from "./provider-responses.json" with { type: "json" };

const answers = cases.map(example => example.lookup ? lookup(example.lookup) : example.expected);
const fixtures = JSON.stringify(cases);

function checkResults(results) {
  assert.equal(results.length, cases.length);
  for (const [i, result] of results.entries()) {
    assert.deepEqual(result, answers[i], cases[i].name);
  }
}

function run(command, args, env = {}) {
  const result = spawnSync(command, args, {
    input: fixtures, encoding: "utf8", cwd: tmpdir(), env: { ...process.env, ...env },
  });
  if (result.error) throw result.error;
  assert.equal(result.status, 0, result.stderr);
  return JSON.parse(result.stdout);
}

test("Every public operation has an example that resolves to a sourced catalog entry", () => {
  const profiles = processors();
  for (const { processor, api, primary, extra = [] } of Object.values(operations)) {
    const profile = profiles.find(row => row.processor === processor && row.api === api);
    for (const field of [...primary, ...extra]) assert.ok(Object.hasOwn(profile.fields, field), field);
  }
  const proven = new Set(cases.filter((row, i) => row.lookup && answers[i].sources?.length)
    .map(row => `${row.provider}.${row.method}`));
  assert.deepEqual(proven, new Set(Object.keys(operations)));
});

test("JavaScript reads the shared provider responses", () => {
  checkResults(cases.map(({ provider, method, body, options }) => decline[provider][method](body, options)));
});

test("JavaScript validates the code actually used for matching", () => {
  for (const replacement of [4, Symbol("4")]) {
    let firstRead = true;
    const result = lookup({
      processor: "authorize.net",
      api: "json",
      field: "transactionResponse.responseCode",
      get code() {
        if (firstRead) {
          firstRead = false;
          return "4";
        }
        return replacement;
      },
    });
    assert.deepEqual(result, { error: "invalid_input" });
  }
});

test("Python reads the shared provider responses", () => {
  const command = `
import json, re, sys
from decline import decline

def snake(name):
    return re.sub(r"(?<!^)(?=[A-Z])", "_", name).lower()

results = []
for example in json.load(sys.stdin):
    provider = getattr(decline, snake(example["provider"]))
    method = getattr(provider, snake(example["method"]))
    results.append(method(example["body"], **example.get("options", {})))
print(json.dumps(results))`;
  checkResults(run("python3", ["-B", "-c", command], {
    PYTHONPATH: fileURLToPath(new URL("../clients/python/", import.meta.url)),
  }));
});

test("Python reads provider fields through a dict subclass's item access", () => {
  const script = `
import json
from decline import decline

class SquareError(dict):
    def __getitem__(self, key):
        value = super().__getitem__(key)
        return value.upper() if key == "code" else value

body = {"errors": [SquareError(code="card_declined")]}
print(json.dumps(decline.square.error(body)))`;
  const result = run("python3", ["-B", "-c", script], {
    PYTHONPATH: fileURLToPath(new URL("../clients/python/", import.meta.url)),
  });
  assert.deepEqual(result, lookup({
    processor: "square", api: "v2", field: "errors[].code", code: "CARD_DECLINED",
  }));
});

test("PHP reads the shared provider responses", () => {
  const command = String.raw`
require $argv[1];
$results = [];
foreach (json_decode(stream_get_contents(STDIN), false, 512, JSON_THROW_ON_ERROR) as $example) {
    $provider = \Decline\decline()->{$example->provider};
    $options = isset($example->options) ? [(array) $example->options] : [];
    $results[] = $provider->{$example->method}($example->body, ...$options);
}
echo json_encode($results, JSON_THROW_ON_ERROR);`;
  checkResults(run("php", ["-r", command, fileURLToPath(new URL("../clients/php/decline.php", import.meta.url))]));
});

test("PHP treats uninitialized fields as missing and preserves the app’s XML diagnostics", () => {
  const script = String.raw`
require $argv[1];
$client = \Decline\decline();
$record = new class extends \stdClass { public string $resultCode; };
$invalid = ['error' => 'invalid_input'];
if ($client->adyen->payment($record) !== $invalid) throw new Exception('Uninitialized field');
if (function_exists('iconv')) {
    $xml = '<?xml version="1.0" encoding="UTF-16"?><txn><ssl_result>0</ssl_result></txn>';
    $plain = $client->elavon->sale('<txn><ssl_result>0</ssl_result></txn>');
    foreach (['UTF-16LE' => "\xFF\xFE", 'UTF-16BE' => "\xFE\xFF"] as $encoding => $bom) {
        $bytes = iconv('UTF-8', $encoding, $xml);
        if ($client->elavon->sale($bom . $bytes) !== $plain) throw new Exception('UTF-16 response');
    }
}
if (!class_exists(\DOMDocument::class)) { echo 'true'; return; }
libxml_use_internal_errors(true);
(new \DOMDocument())->loadXML('<previous>');
$before = libxml_get_errors();
if (!$before) throw new Exception('Missing control error');
if ($client->elavon->sale('<txn>') !== $invalid) throw new Exception('Malformed XML');
if (!libxml_use_internal_errors() || libxml_get_errors() != $before) throw new Exception('Changed diagnostics');
echo 'true';`;
  assert.equal(run("php", ["-r", script, fileURLToPath(new URL("../clients/php/decline.php", import.meta.url))]), true);
});
