import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {mkdtempSync, readFileSync, rmSync, writeFileSync} from 'node:fs';
import {request} from 'node:http';
import {tmpdir} from 'node:os';
import {join} from 'node:path';
import {after, before, test} from 'node:test';
import {fileURLToPath} from 'node:url';
import {createHash} from 'node:crypto';
import {decide, detectAndInspect, inspect, inspectBatch, lookup, processors} from '@pwngh/decline';
import {adviceReports, decision, detected, payload, report, unknown, unlisted} from './transport-fixture.mjs';
import {loadChangelogs} from '../api/catalog.mjs';
import entry from '../contracts/entry.schema.json' with {type: 'json'};
import bindings from '../clients/operations.json' with {type: 'json'};

let server;
let address;
let logs = '';
const marker = 'private-inspection-fixture';
const limit = 64 * 1024;
const jsonHeaders = {'content-type': 'application/json'};

before(async () => {
  const env = {...process.env, PORT: '0'};
  delete env.HOST;
  server = spawn(process.execPath, [fileURLToPath(new URL('../api/server.mjs', import.meta.url))], {
    env, stdio: ['ignore', 'pipe', 'pipe'],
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
  assert.doesNotMatch(logs, /4242424242424242|tok_private_test/u);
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
    }}}, 1],
    [200, {processor: 'stripe', response: {unrelated: marker}}],
    [400, {processor: 'authorize.net', response: {}}],
    [400, {processor: 'invalid', response: {}}],
    [400, null],
  ];
  for (const [status, input, unknownIndex] of cases) {
    const expected = inspect(input);
    if (unknownIndex !== undefined) expected.signals[unknownIndex].result = unknown;
    await assertReply(await post(JSON.stringify(input)), status, expected);
  }
});

test('HTTP detects both decline advice shapes and preserves their field order in a batch', async () => {
  const send = (path, value) => fetch(address + '/v1/inspect/' + path, {
    method: 'POST', headers: jsonHeaders, body: JSON.stringify(value),
  });
  for (const {input, detected} of adviceReports) {
    await assertReply(await send('detect', input.response), 200, detected);
  }
  await assertReply(await send('batch', adviceReports.map(item => item.input)), 200, adviceReports.map(item => item.report));
});

test('POST /v1/decide leads with the next step and keeps inspection errors and limits', async () => {
  const send = (body, path = '', options = {}) => fetch(address + '/v1/decide' + path, {
    method: 'POST', headers: jsonHeaders, body: JSON.stringify(body), ...options,
  });
  for (const {input, decision} of adviceReports) await assertReply(await send(input), 200, decision);

  const alone = {processor: 'braintree', response: {merchantAdviceCode: '03', note: marker}};
  const reply = await (await send(alone)).text();
  assert.match(reply, /^\{"primaryDecision":null,"stops":\[\{"signalIndex":0,"action":"stop"\}\],"report":\{/u);
  assert.deepEqual(JSON.parse(reply), decide(alone));
  for (const [input, body] of [
    [{processor: 'authorize.net', response: {}}, {error: 'operation_required', operations: ['transaction', 'getTransactionDetails', 'acceptJs']}],
    // A single code goes to GET. POST always reads a response.
    [{processor: 'nacha', code: 'R24'}, {error: 'invalid_input'}],
    [{processor: 'nacha', code: 'R24', response: {returnCode: 'R24'}}, {error: 'invalid_input'}],
    [null, {error: 'invalid_input'}], [[], {error: 'invalid_input'}], ['R24', {error: 'invalid_input'}],
  ]) await assertReply(await send(input), 400, body);
  await assertReply(await send(alone, '?processor=nacha&code=R24'), 400, {error: 'unexpected_query'});
  await assertReply(await send(alone, '', {headers: {'content-type': 'text/plain'}}), 415, {error: 'unsupported_media_type'});
  await assertReply(await send({...alone, pad: 'x'.repeat(limit)}), 413, {error: 'payload_too_large'});

  for (const method of ['PUT', 'DELETE']) {
    const refused = await fetch(address + '/v1/decide', {method});
    assert.equal(refused.headers.get('allow'), 'GET, POST');
    await assertReply(refused, 405, {error: 'method_not_allowed'});
  }
  const {paths, components} = await (await fetch(address + '/openapi.json')).json();
  const {get, post} = paths['/v1/decide'];
  assert.equal(post.requestBody.content['application/json'].schema.$ref, '#/components/schemas/InspectInput');
  assert.equal(post.responses[200].content['application/json'].schema.$ref, '#/components/schemas/ResponseDecision');
  assert.deepEqual(components.schemas.ResponseDecision.required, Object.keys(decide(alone)));
  for (const route of [get, post]) assert.equal(route.responses[405].headers.Allow.schema.const, 'GET, POST');
  assert.deepEqual(Object.keys(post.responses), ['200', '400', '405', '413', '415']);
});

test('HTTP omits unknown codes while the offline client retains them', async () => {
  assert.deepEqual(lookup(unlisted), {...unknown, code: unlisted.code});
  assert.equal(inspect(payload).signals[1].result.code, payload.response.error.code);
  const {processor, api, field, code} = unlisted;
  await assertReply(await fetch(address + `/v1/${processor}/${api}/${field}/${code}`), 404, unknown);
  for (const [path, body, expected] of [
    ['/v1/decide', payload, decision], ['/v1/inspect', payload, report],
    ['/v1/inspect/batch', [payload], [report]], ['/v1/inspect/detect', payload.response, detected],
  ]) {
    const reply = await fetch(address + path, {
      method: 'POST', headers: jsonHeaders, body: JSON.stringify(body),
    });
    await assertReply(reply, 200, expected);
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

test('successful GET representations have distinct validators and support weak conditional requests', async () => {
  const status = code => '/v1/authorize.net/json/transactionResponse.responseCode/' + code;
  const result = code => lookup({processor: 'authorize.net', api: 'json', field: 'transactionResponse.responseCode', code});
  const checks = [
    ['/healthz', {ok: true, dataVersion: result('4').dataVersion}],
    ['/v1/processors', processors()], [status('4'), result('4')], [status('2'), result('2')],
  ];
  const seen = new Set();
  for (const [path, expected] of checks) {
    const response = await fetch(address + path);
    assert.equal(response.status, 200);
    const raw = await response.text();
    const tag = '"' + createHash('sha256').update(raw).digest('base64url') + '"';
    assert.deepEqual(JSON.parse(raw), expected);
    assert.equal(response.headers.get('cache-control'), 'no-cache');
    assert.equal(response.headers.get('etag'), tag);
    assert.equal(seen.has(tag), false);
    seen.add(tag);
    for (const condition of [tag, 'W/' + tag, '"comma,inside", W/' + tag + ', "other"', '*']) {
      const cached = await fetch(address + path, {headers: {'if-none-match': condition}});
      assert.equal(cached.status, 304);
      assert.equal(cached.headers.get('etag'), tag);
      assert.equal(cached.headers.get('cache-control'), 'no-cache');
      assert.equal(await cached.text(), '');
    }
  }
  const stale = await fetch(address + status('2'), {headers: {'if-none-match': [...seen][2]}});
  assert.equal(stale.status, 200);
  assert.deepEqual(await stale.json(), result('2'));
});

test('unknown lookups return a non-storable 404 with or without a conditional request', async () => {
  const field = 'transactionResponse.responseCode';
  for (const path of ['/v1/authorize.net/json/', '/v1/authorize.net/']) {
    for (const headers of [{}, {'if-none-match': '*'}]) {
      const reply = await fetch(address + path + field + '/04', {headers});
      assert.equal(reply.status, 404);
      assert.equal(reply.headers.get('cache-control'), 'no-store');
      assert.equal(reply.headers.get('etag'), null);
      assert.deepEqual(await reply.json(), unknown);
    }
  }
});

test('discovery exposes schema vocabularies, serves conditional reads and rejects unknown processors', async () => {
  const schemaEnums = Object.entries(entry.properties).filter(([, property]) => property.enum);
  const expected = Object.fromEntries(schemaEnums.map(([name, property]) => [name, property.enum]));
  const {dataVersion} = await (await fetch(address + '/healthz')).json();
  const response = await fetch(address + '/v1/vocabulary');
  assert.equal(response.status, 200);
  assert.deepEqual(await response.json(), {dataVersion, vocabulary: expected});
  const spec = await (await fetch(address + '/openapi.json')).json();
  const vocab = spec.components.schemas.Vocabulary.properties.vocabulary;
  assert.deepEqual([...vocab.required].sort(), Object.keys(expected).sort());
  for (const [name, values] of Object.entries(expected)) assert.deepEqual(vocab.properties[name].items, {enum: values});

  for (const path of ['/v1/authorize%2Enet/codes', '/v1/vocabulary']) {
    const found = await fetch(address + path);
    assert.equal(found.status, 200);
    assert.equal(found.headers.get('cache-control'), 'no-cache');
    const tag = found.headers.get('etag');
    assert.ok(tag);
    const cached = await fetch(address + path, {headers: {'if-none-match': tag}});
    assert.equal(cached.status, 304);
    assert.equal(await cached.text(), '');
    const withQuery = await fetch(address + path + '?extra=1');
    assert.equal(withQuery.status, 400);
    assert.deepEqual(await withQuery.json(), {error: 'unexpected_query'});
  }
  const unknown = await fetch(address + '/v1/nosuchprocessor/codes', {headers: {'if-none-match': '*'}});
  await assertReply(unknown, 404, {error: 'unknown_processor'});
  for (const path of ['/v1//codes', '/v1/%GG/codes']) {
    const invalid = await fetch(address + path);
    assert.equal(invalid.status, 400);
    assert.deepEqual(await invalid.json(), {error: 'invalid_input'});
  }
});

test('the version link opens the bundled changelog for the exact catalog bytes', async () => {
  const bytes = readFileSync(new URL('../data/catalog.json', import.meta.url));
  const {dataVersion} = JSON.parse(bytes);
  const version = await fetch(address + '/v1/version');
  const rawVersion = await version.text();
  assert.equal(version.status, 200);
  const metadata = JSON.parse(rawVersion);
  assert.deepEqual(metadata, {dataVersion, changelog: 'changelogs/' + encodeURIComponent(dataVersion) + '.json'});
  const target = new URL(metadata.changelog, version.url);
  assert.equal(new URL(metadata.changelog, address + '/mounted/v1/version').pathname, '/mounted' + target.pathname);
  const report = await fetch(target);
  assert.equal(report.status, 200);
  const rawReport = Buffer.from(await report.arrayBuffer());
  assert.deepEqual(rawReport, readFileSync(new URL('../api/changelogs/' + dataVersion + '.json', import.meta.url)));
  const {after} = JSON.parse(rawReport);
  assert.deepEqual(after, {dataVersion, sha256: createHash('sha256').update(bytes).digest('hex')});

  for (const [response, body] of [[version, rawVersion], [report, rawReport]]) {
    const tag = '"' + createHash('sha256').update(body).digest('base64url') + '"';
    assert.equal(response.headers.get('etag'), tag);
    assert.equal(response.headers.get('cache-control'), 'no-cache');
    assert.equal(response.headers.get('access-control-allow-origin'), '*');
    const cached = await fetch(response.url, {headers: {'if-none-match': 'W/' + tag}});
    assert.equal(cached.status, 304);
    assert.equal(cached.headers.get('etag'), tag);
    assert.equal(await cached.text(), '');
    const query = await fetch(response.url + '?extra=1');
    assert.equal(query.status, 400);
    assert.deepEqual(await query.json(), {error: 'unexpected_query'});
    const post = await fetch(response.url, {method: 'POST'});
    assert.equal(post.status, 405);
    assert.equal(post.headers.get('allow'), 'GET');
  }
  for (const file of ['unavailable.json', 'codes', '..%2F..%2Fpackage.json']) {
    const missing = await fetch(address + '/v1/changelogs/' + file, {headers: {'if-none-match': '*'}});
    await assertReply(missing, 404, {error: 'unknown_changelog'});
  }
  const qualified = await fetch(address + '/v1/changelogs/json/field/1');
  assert.equal(qualified.status, 400);
  assert.deepEqual(await qualified.json(), {error: 'invalid_input'});
});

test('loading changelogs retains older reports and rejects missing, mislabeled or stale current reports', t => {
  const directory = mkdtempSync(join(tmpdir(), 'decline-changelog-'));
  t.after(() => rmSync(directory, {recursive: true, force: true}));
  const catalog = Buffer.from('{"dataVersion":"2"}\n');
  const sha256 = createHash('sha256').update(catalog).digest('hex');
  const save = (file, dataVersion) => writeFileSync(join(directory, file), JSON.stringify({after: {dataVersion, sha256}}));
  save('1.json', '1');
  assert.throws(() => loadChangelogs(directory, '2', catalog), /Missing changelog/);
  save('2.json', '1');
  assert.throws(() => loadChangelogs(directory, '2', catalog), /filename/);
  save('2.json', '2');
  assert.deepEqual([...loadChangelogs(directory, '2', catalog).keys()].sort(), ['1.json', '2.json']);
  assert.throws(() => loadChangelogs(directory, '2', catalog.subarray(0, -1)), /SHA-256/);
});

test('the Nacha inspection schema describes decoded returns and type-99 records', async () => {
  const spec = await (await fetch(address + '/openapi.json')).json();
  const choice = spec.components.schemas.InspectInput.oneOf.find(s => s.properties.processor.const === 'nacha');
  const {oneOf} = choice.properties.response;
  const decoded = oneOf.find(s => s.type === 'object');
  const record = oneOf.find(s => s.type === 'string');
  assert.deepEqual(decoded.required, ['returnCode']);
  assert.equal(decoded.properties.returnCode.type, 'string');
  assert.equal(decoded.properties.returnCode.maxLength, 3);
  assert.notEqual(decoded.additionalProperties, false);
  assert.deepEqual(record.anyOf.map(s => s.maxLength), [94, 95, 96]);

  const line = '799R01' + ' '.repeat(88);
  const cases = [
    [{returnCode: 'R01', traceNumber: '123'}, 200], [{returnCode: 'R00'}, 200],
    [{returnCode: 'R01\n'}, 400], [{code: 'R01'}, 400], [{returnCode: 1}, 400],
    [line, 200], [line + '\n', 200], [line + '\r\n', 200], ['R01', 400],
    [line.slice(1), 400], [line + ' ', 400], [line + '\r', 400], [line + '\n\n', 400],
    [line.replace('R01', 'X01'), 400], [line.replace(' ', 'é'), 400],
  ];
  for (const [response, status] of cases) {
    let accepted;
    if (typeof response === 'string') {
      accepted = new RegExp(record.pattern, 'u').test(response) && record.anyOf.some(
        s => response.length <= s.maxLength && (!s.pattern || new RegExp(s.pattern, 'u').test(response)));
    } else {
      const code = decoded.properties.returnCode;
      accepted = typeof response.returnCode === 'string' && response.returnCode.length <= code.maxLength &&
        new RegExp(code.pattern, 'u').test(response.returnCode);
    }
    assert.equal(accepted, status === 200, JSON.stringify(response));
    const input = {processor: 'nacha', response};
    const expected = inspect(input);
    if (response.returnCode === 'R00') expected.signals[0].result = unknown;
    await assertReply(await post(JSON.stringify(input)), status, expected);
  }
});

test('OpenAPI describes exact lookup fields, processor operation choices and inspection responses', async () => {
  const response = await fetch(address + '/openapi.json');
  assert.equal(response.status, 200);
  const spec = await response.json();
  assert.equal(spec.openapi, '3.1.1');
  const route = '/v1/{processor}/{api}/{field}/{code}';
  assert.deepEqual(Object.keys(spec.paths).sort(), [
    '/healthz', '/openapi.json', '/v1/decide', '/v1/inspect', '/v1/inspect/batch', '/v1/inspect/detect', '/v1/processors', '/v1/vocabulary', '/v1/version', '/v1/changelogs/{file}',
    '/v1/{processor}/codes', route, '/v1/{processor}/{field}/{code}',
  ].sort());
  assert.deepEqual(spec.paths[route].get.parameters.filter(p => p.in === 'path').map(p => p.name),
      ['processor', 'api', 'field', 'code']);
  for (const path of [route, '/v1/{processor}/{field}/{code}', '/v1/{processor}/codes']) {
    assert.equal(spec.paths[path].get.responses[404].headers['Cache-Control'].schema.const, 'no-store');
  }
  const shapes = spec.components.schemas;
  assert.deepEqual(shapes.Unknown.required, ['reason', 'dataVersion']);
  assert.equal(shapes.Unknown.additionalProperties, false);
  assert.equal(Object.hasOwn(shapes.Unknown.properties, 'code'), false);
  assert.equal(shapes.Version.properties.changelog.format, 'uri-reference');
  assert.deepEqual(shapes.Changelog.required, ['before', 'after', 'entries', 'fields']);
  assert.equal(spec.paths['/v1/changelogs/{file}'].get.responses[404].headers['Cache-Control'].schema.const, 'no-store');
  assert.deepEqual(shapes.Matched.required, [...entry.required, 'dataVersion']);
  for (const [key, field] of Object.entries(entry.properties)) {
    if (field.enum) assert.deepEqual(shapes.Matched.properties[key].enum, field.enum);
  }
  const choices = shapes.InspectInput.oneOf;
  const actual = choices.map(s => [s.properties.processor.const, s.properties.operation.const]);
  const expected = Object.entries(bindings).filter(([name]) => name !== 'authorizeNet.status')
      .map(([name, binding]) => [binding.processor, name.split('.')[1]]);
  assert.deepEqual(actual.sort(), expected.sort());
  for (const choice of choices) {
    const {processor, operation} = choice.properties;
    const names = Object.keys(bindings).filter(name => bindings[name].processor === processor.const && name !== 'authorizeNet.status');
    const binding = bindings[names.find(name => name.split('.')[1] === operation.const)];
    // Plaid reads authError when the input names no operation.
    assert.equal(choice.required.includes('operation'), names.length > 1 && !binding.defaultOperation);
  }
  const elavon = choices.find(s => s.properties.processor.const === 'elavon');
  assert.equal(elavon.properties.response.type, 'string');
  for (const [body, expectedStatus] of [[{ssl_result: '0'}, 400], ['<txn><ssl_result>0</ssl_result></txn>', 200]]) {
    const input = {processor: 'elavon', response: body};
    await assertReply(await post(JSON.stringify(input)), expectedStatus, inspect(input));
  }
  for (const response of Object.values(spec.paths['/v1/inspect'].post.responses)) {
    assert.equal(response.headers['Cache-Control'].schema.const, 'no-store');
  }
  assert.equal(spec.paths['/v1/inspect'].post.responses[405].headers.Allow.schema.const, 'POST');
  assert.equal(spec.paths['/healthz'].get.responses[405].headers.Allow.schema.const, 'GET');
  function checkRefs(node) {
    if (!node || typeof node !== 'object') return;
    if (node.$ref) {
      assert.match(node.$ref, /^#\/components\/schemas\//);
      assert.ok(Object.hasOwn(shapes, node.$ref.split('/').at(-1)));
    }
    Object.values(node).forEach(checkRefs);
  }
  checkRefs(spec);
  assert.deepEqual(Object.keys(spec.paths['/v1/inspect'].post.responses), ['200', '400', '405', '413', '415']);
  assert.match(spec.paths['/v1/inspect'].post.requestBody.description, /65536/);
  const cached = await fetch(address + '/openapi.json', {headers: {'if-none-match': response.headers.get('etag')}});
  assert.equal(cached.status, 304);
  const badMethod = await fetch(address + '/healthz', {method: 'POST'});
  assert.equal(badMethod.status, 405);
  assert.equal(badMethod.headers.get('allow'), 'GET');
  const query = await fetch(address + '/openapi.json?x=1');
  assert.equal(query.status, 400);
  assert.deepEqual(await query.json(), {error: 'unexpected_query'});
});

for (const host of ['', '::1']) {
  test('loopback binding with HOST=' + JSON.stringify(host), async t => {
    const child = spawn(process.execPath, [fileURLToPath(new URL('../api/server.mjs', import.meta.url))], {
      env: {...process.env, HOST: host, PORT: '0'}, stdio: ['ignore', 'pipe', 'pipe'],
    });
    let errors = '';
    child.stderr.on('data', chunk => { errors += chunk.toString(); });
    const closed = once(child, 'close');
    try {
      const first = await Promise.race([
        once(child.stdout, 'data', {signal: AbortSignal.timeout(5000)}).then(([b]) => b.toString()),
        closed.then(() => null),
      ]);
      if (host === '::1' && first === null && /EAFNOSUPPORT|EADDRNOTAVAIL/.test(errors)) return t.skip('IPv6 loopback unavailable');
      const expectedHost = host ? '[::1]' : '127.0.0.1';
      assert.equal(new URL(first.trim().split(' ').at(-1)).hostname, expectedHost);
      const service = first.trim().split(' ').at(-1);
      const health = await fetch(service + '/healthz');
      assert.equal(health.status, 200);
      assert.equal((await health.json()).ok, true);
    } finally {
      child.kill();
      await closed;
    }
  });
}

test('batch and detection use the public clients with bounded, non-cacheable JSON bodies', async () => {
  const response = {transactionResponse: {responseCode: '4'}};
  const items = [{processor: 'authorize.net', operation: 'transaction', response}, null];
  const cases = [
    ['batch', items, 200, inspectBatch(items)],
    ['batch', {items}, 400, {error: 'invalid_input'}],
    ['batch', Array(1001).fill(null), 413, {error: 'invalid_input'}],
    ['detect', response, 200, detectAndInspect(response)],
    ['detect', {...response, error: {decline_code: 'insufficient_funds'}}, 400,
      {error: 'ambiguous_operation', candidates: ['authorizeNet.transaction', 'stripe.error']}],
    ['detect', {status: 'declined'}, 400, {error: 'unrecognized_operation'}],
  ];
  for (const [path, input, status, result] of cases) {
    const reply = await fetch(address + '/v1/inspect/' + path, {
      method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(input),
    });
    await assertReply(reply, status, result);
  }
  const spec = await (await fetch(address + '/openapi.json')).json();
  for (const path of ['batch', 'detect']) {
    const {responses} = spec.paths['/v1/inspect/' + path].post;
    assert.equal(responses[200].headers['Cache-Control'].schema.const, 'no-store');
    assert.deepEqual(Object.keys(responses), ['200', '400', '405', '413', '415']);
  }
});
