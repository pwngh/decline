import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { tmpdir } from "node:os";
import { fileURLToPath } from "node:url";
import test from "node:test";
import { decline, lookup, processors } from "decline";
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
