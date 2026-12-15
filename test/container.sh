#!/usr/bin/env bash
# Build the shipping image and probe it through its published loopback port.
set -euo pipefail
cd "$(dirname "$0")/.."
scratch=$(mktemp -d)
tag="decline-container-test:${scratch##*.}"
container=
cleanup() {
  if [[ -n "$container" ]]; then docker rm -f "$container" >/dev/null; fi
  docker image rm "$tag" >/dev/null 2>&1 || true
  rmdir "$scratch"
}
trap cleanup EXIT
docker build --tag "$tag" .
container=$(docker run --detach --read-only --publish 127.0.0.1::3000 "$tag")
port=$(docker port "$container" 3000/tcp)
address="http://$port"
if ! curl --fail --silent --retry 7 --retry-all-errors --retry-delay 1 --max-time 2 \
    "$address/healthz" >/dev/null; then
  docker logs "$container" >&2
  exit 1
fi
uid=$(docker exec "$container" awk '/^Uid:/ {print $3}' /proc/1/status)
[[ "$uid" =~ ^[1-9][0-9]*$ ]]

DECLINE_CONTAINER_URL="$address" node --input-type=module <<'JS'
import assert from 'node:assert/strict';
import {inspect, lookup} from '@pwngh/decline';
const address = process.env.DECLINE_CONTAINER_URL;
const key = {processor: 'authorize.net', api: 'json', field: 'transactionResponse.responseCode', code: '4'};
const held = lookup(key);
const health = await fetch(address + '/healthz');
assert.equal(health.status, 200);
assert.deepEqual(await health.json(), {ok: true, dataVersion: held.dataVersion});
const version = await fetch(address + '/v1/version');
assert.equal(version.status, 200);
const {dataVersion, changelog} = await version.json();
assert.equal(dataVersion, held.dataVersion);
const changes = await fetch(new URL(changelog, version.url));
assert.equal(changes.status, 200);
assert.equal((await changes.json()).after.dataVersion, dataVersion);
const codes = await (await fetch(address + '/v1/authorize.net/codes')).json();
assert.equal(codes.dataVersion, held.dataVersion);
assert.ok(codes.profiles.find(p => p.api === key.api).fields[key.field].includes(key.code));
const {vocabulary} = await (await fetch(address + '/v1/vocabulary')).json();
assert.ok(vocabulary.baseAction.includes(held.baseAction));
const path = '/v1/authorize.net/json/transactionResponse.responseCode/4';
const result = await fetch(address + path);
assert.equal(result.status, 200);
assert.deepEqual(await result.json(), held);
assert.equal(result.headers.get('cache-control'), 'no-cache');
const cached = await fetch(address + path, {headers: {'if-none-match': result.headers.get('etag')}});
assert.equal(cached.status, 304);
assert.equal(await cached.text(), '');
for (const [code, expectedStatus] of [['invalid', 400], ['04', 404]]) {
  const reply = await fetch(address + path.replace(/4$/, code));
  assert.equal(reply.status, expectedStatus);
  if (expectedStatus === 404) assert.equal(reply.headers.get('cache-control'), 'no-store');
  assert.deepEqual(await reply.json(), expectedStatus === 404 ?
    {reason: 'unknown', dataVersion} : {error: 'invalid_input'});
}
const wrongMethod = await fetch(address + '/v1/inspect');
assert.equal(wrongMethod.status, 405);
assert.equal(wrongMethod.headers.get('allow'), 'POST');
assert.deepEqual(await wrongMethod.json(), {error: 'method_not_allowed'});
const input = {processor: 'authorize.net', operation: 'getTransactionDetails', response: {
  ErrorResponse: {messages: {resultCode: 'Error', message: {code: 'E00007'}}},
}};
const report = await fetch(address + '/v1/inspect', {
  method: 'POST', headers: {'content-type': 'application/json'}, body: JSON.stringify(input),
});
assert.equal(report.status, 200);
assert.equal(report.headers.get('cache-control'), 'no-store');
assert.deepEqual(await report.json(), inspect(input));
const reference = await fetch(address + '/openapi.json');
assert.equal(reference.status, 200);
const spec = await reference.json();
assert.equal(spec.openapi, '3.1.1');
assert.equal(spec['x-dataVersion'], held.dataVersion);
assert.ok(spec.paths['/v1/inspect'].post.requestBody.required);
assert.ok(spec.paths['/v1/decide'].get);
const decision = await fetch(address + '/v1/decide?processor=nacha&code=R24');
assert.equal(decision.status, 200);
const next = await decision.json();
assert.equal(next.reason, 'duplicate');
assert.equal(next.action, 'check_status_first');
assert.equal(next.dataVersion, held.dataVersion);
console.log('Container health, catalog discovery, lookup, inspection, OpenAPI and HTTP 200/304/400/404/405 passed.');
JS
echo "Container PID 1 runs as UID $uid."
