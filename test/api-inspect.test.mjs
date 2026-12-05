import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {request} from 'node:http';
import {after, before, test} from 'node:test';
import {fileURLToPath} from 'node:url';
import {inspect} from 'decline';

let server;
let address;
let logs = '';
const marker = 'private-inspection-fixture';
const limit = 64 * 1024;
const jsonHeaders = {'content-type': 'application/json'};

before(async () => {
  server = spawn(process.execPath, [fileURLToPath(new URL('../api/server.mjs', import.meta.url))], {
    env: {...process.env, PORT: '0'}, stdio: ['ignore', 'pipe', 'pipe'],
  });
  server.stdout.setEncoding('utf8');
  server.stdout.on('data', text => { logs += text; });
  server.stderr.on('data', bytes => { logs += bytes.toString(); });
  const [startup] = await once(server.stdout, 'data', {signal: AbortSignal.timeout(5000)});
  const match = /^Local API at (http:\/\/127\.0\.0\.1:\d+)$/m.exec(startup);
  assert.ok(match, startup);
  address = match[1];
});

after(async () => {
  if (server && server.exitCode === null && server.signalCode === null) {
    const exited = once(server, 'close');
    server.kill();
    await exited;
  }
  assert.equal(logs.includes(marker), false);
});

async function post(body, headers = jsonHeaders) {
  return fetch(address + '/v1/inspect', {method: 'POST', headers, body});
}

async function assertReply(reply, status, body) {
  assert.equal(reply.status, status);
  assert.equal(reply.headers.get('cache-control'), 'no-store');
  assert.equal(reply.headers.get('content-type'), 'application/json; charset=utf-8');
  assert.deepEqual(await reply.json(), body);
}

test('POST returns complete public inspection results for recognized, unknown and invalid inputs', async () => {
  const cases = [
    [200, {processor: 'authorize.net', operation: 'getTransactionDetails', response: {
      ErrorResponse: {messages: {resultCode: 'Error', message: {code: 'E00007', text: marker}}},
    }}],
    [200, {processor: 'authorize.net', operation: 'transaction', response: {transactionResponse: {
      responseCode: '2', errors: [{errorCode: '9999'}, {errorCode: '27'}],
    }}}],
    [200, {processor: 'stripe', response: {unrelated: marker}}],
    [400, {processor: 'authorize.net', response: {}}],
    [400, {processor: 'invalid', response: {}}],
    [400, null],
  ];
  for (const [status, input] of cases) {
    await assertReply(await post(JSON.stringify(input)), status, inspect(input));
  }
});

test('inspection requires UTF-8 JSON and rejects unsupported media and encodings', async () => {
  const input = {processor: 'stripe', response: {}};
  await assertReply(await post(JSON.stringify(input), {'content-type': 'Application/JSON; Charset="UTF-8"'}),
      200, inspect(input));
  for (const headers of [{}, {'content-type': 'text/plain'}, {'content-type': 'application/json; charset=latin1'},
    {...jsonHeaders, 'content-encoding': 'gzip'}]) {
    await assertReply(await post(Buffer.from('{}'), headers), 415, {error: 'unsupported_media_type'});
  }
  for (const bytes of [Buffer.from('{'), Buffer.alloc(0), Buffer.concat([
    Buffer.from('{"processor":"stripe","response":{"x":"'), Buffer.from([0xff]), Buffer.from('"}}'),
  ])]) {
    await assertReply(await post(bytes), 400, {error: 'invalid_input'});
  }
});

test('the byte limit accepts 65,536 bytes and rejects oversized declared or streaming bodies early', async () => {
  const input = {processor: 'stripe', response: {ignored: 'é'}};
  const prefix = Buffer.from(JSON.stringify(input));
  for (const size of [limit - 1, limit]) {
    const body = Buffer.concat([prefix, Buffer.alloc(size - prefix.length, 0x20)]);
    await assertReply(await post(body), 200, inspect(input));
  }

  for (const headers of [{'content-length': limit + 1}, {'transfer-encoding': 'chunked'}]) {
    const req = request(address + '/v1/inspect', {
      method: 'POST', headers: {...jsonHeaders, ...headers}, signal: AbortSignal.timeout(5000),
    });
    const received = once(req, 'response');
    try {
      req.flushHeaders();
      if (headers['transfer-encoding']) {
        req.write(Buffer.alloc(limit, 0x20));
        req.write(' ');
      }
      // Withhold the end of the body until the service responds.
      const [reply] = await received;
      assert.equal(reply.statusCode, 413);
      assert.equal(reply.headers['cache-control'], 'no-store');
      let body = '';
      for await (const bytes of reply) body += bytes;
      assert.deepEqual(JSON.parse(body), {error: 'payload_too_large'});
    } finally {
      req.destroy();
    }
  }
  await assertReply(await post(prefix), 200, inspect(input));
});

test('inspection method and query errors leave the existing GET endpoints intact', async () => {
  const reply = await fetch(address + '/v1/inspect');
  assert.equal(reply.headers.get('allow'), 'POST');
  await assertReply(reply, 405, {error: 'method_not_allowed'});
  await assertReply(await fetch(address + '/v1/inspect?q=4', {
    method: 'POST', headers: jsonHeaders, body: '{}',
  }), 400, {error: 'unexpected_query'});
  const existing = await fetch(address + '/v1/processors', {method: 'POST'});
  assert.equal(existing.status, 405);
  assert.equal(existing.headers.get('allow'), 'GET');
  assert.deepEqual(await existing.json(), {error: 'method_not_allowed'});
});
