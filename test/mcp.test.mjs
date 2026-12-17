import assert from 'node:assert/strict';
import {PassThrough, Readable, Writable} from 'node:stream';
import test from 'node:test';
import {decide, detectAndInspect, inspect, inspectBatch, lookup} from '@pwngh/decline';
import {adviceReports, decision, detected, payload, report, unknown, unlisted} from './transport-fixture.mjs';
import {openApi} from '../api/openapi.mjs';
import {serveMcp} from '../clients/javascript/mcp.mjs';

const versionKey = 'io.modelcontextprotocol/protocolVersion';
const capsKey = 'io.modelcontextprotocol/clientCapabilities';
const meta = {[versionKey]: '2026-07-28', [capsKey]: {}};

async function exchange(chunks) {
  let output = '';
  const sink = new Writable({
    write(chunk, encoding, callback) {
      output += chunk;
      callback();
    },
  });
  await serveMcp(Readable.from(chunks), sink);
  return output.trimEnd().split('\n').filter(Boolean).map(line => JSON.parse(line));
}

function request(id, method, params) {
  return JSON.stringify({jsonrpc: '2.0', id, method, params}) + '\n';
}

test('modern requests are independent and return the full public lookup and inspection', async () => {
  const exact = {processor: 'authorize.net', api: 'json', field: 'transactionResponse.responseCode', code: '4'};
  const payload = {
    processor: 'authorize.net', operation: 'transaction', response: {
      transactionResponse: {responseCode: '4'}, privateNote: 'receipt-private-marker',
    },
  };
  const cases = [
    ...adviceReports.flatMap(({input, query, answer, decision, report, detected}) => [
      ['lookup', query, answer],
      ['decide', input, decision],
      ['inspect', input, report],
      ['detect_and_inspect', {response: input.response}, detected],
    ]),
    ['inspect_batch', {items: adviceReports.map(item => item.input)}, {results: adviceReports.map(item => item.report)}],
    ['lookup', exact, lookup(exact)],
    ['lookup', {...exact, code: '04'}, unknown],
    ['lookup', {...exact, code: 4}, {error: 'invalid_input'}],
    ['decide', payload, decide(payload)],
    // A single code belongs to lookup. Never answer it from the whole-response tool.
    ['decide', {processor: 'nacha', code: 'R24'}, {error: 'invalid_input'}],
    ['decide', {...exact, response: payload.response}, {error: 'invalid_input'}],
    ['decide', {processor: 'plaid', response: {webhook_type: 'AUTH', webhook_code: 'AUTOMATICALLY_VERIFIED'}},
      {error: 'operation_required', operations: ['authError', 'authWebhook']}],
    ['inspect', payload, inspect(payload)],
    ['inspect_batch', {items: [payload, null]}, {results: inspectBatch([payload, null])}],
    ['inspect_batch', {items: {}}, {error: 'invalid_input'}],
    ['inspect_batch', {items: Array(1001).fill(null)}, {error: 'invalid_input'}],
    ['detect_and_inspect', {response: payload.response}, detectAndInspect(payload.response)],
    ['detect_and_inspect', {response: {last_payment_error: {decline_code: 'lost_card'}}},
      {error: 'unrecognized_operation'}],
    ['inspect', {processor: 'plaid', response: {webhook_type: 'AUTH', webhook_code: 'AUTOMATICALLY_VERIFIED'}},
      {error: 'operation_required', operations: ['authError', 'authWebhook']}],
    ['detect_and_inspect', {response: {status: 'declined'}}, {error: 'unrecognized_operation'}],
    ['inspect', {processor: 'authorize.net', response: {}}, inspect({processor: 'authorize.net', response: {}})],
  ];
  const results = await exchange(cases.map(([name, args], id) =>
    request(id, 'tools/call', {_meta: meta, name, arguments: args})));
  assert.equal(results.length, cases.length);
  results.forEach(({id, result}, index) => {
    const expected = cases[index][2];
    assert.equal(id, index);
    assert.equal(result.resultType, 'complete');
    assert.deepEqual(result.structuredContent, expected);
    assert.deepEqual(JSON.parse(result.content[0].text), expected);
    assert.equal(result.isError, Boolean(expected.error));
    assert.equal(result.cacheScope, undefined);
    assert.ok(!JSON.stringify(result).includes('receipt-private-marker'));
    assert.doesNotMatch(JSON.stringify(result), /private-inspection-fixture|tok_private_test/u);
  });
});

test('unknown codes stay out of MCP text and structured content', async () => {
  const cases = [
    ['lookup', unlisted, unknown],
    ['decide', payload, decision],
    ['inspect', payload, report],
    ['inspect_batch', {items: [payload]}, {results: [report]}],
    ['detect_and_inspect', {response: payload.response}, detected],
  ];
  const replies = await exchange(cases.map(([name, args], id) =>
    request(id, 'tools/call', {_meta: meta, name, arguments: args})));
  assert.equal(replies.length, cases.length);
  replies.forEach(({result}, index) => {
    assert.deepEqual(result.structuredContent, cases[index][2]);
    assert.deepEqual(JSON.parse(result.content[0].text), cases[index][2]);
    assert.doesNotMatch(JSON.stringify(result), /4242424242424242|tok_private_test/u);
  });
});

test('handshake clients and modern metadata select the right protocol on each request', async () => {
  const results = await exchange([
    request(1, 'tools/list'),
    request(2, 'initialize', {protocolVersion: '2025-11-25', clientInfo: {name: 'test', version: '1'}, capabilities: {}}),
    request(undefined, 'notifications/initialized'),
    request(3, 'tools/list'),
    request(4, 'server/discover', {_meta: meta}),
    request(5, 'tools/list', {_meta: {...meta, [versionKey]: '2099-01-01'}}),
    request(6, 'tools/list', {_meta: {[versionKey]: '2026-07-28'}}),
    request(7, 'tools/call', {_meta: meta, name: 'unavailable', arguments: {}}),
    request(8, 'unavailable', {_meta: meta}),
    request(9, 'tools/list', {_meta: meta, cursor: 'unavailable'}),
    request(10, 'server/discover', {_meta: {...meta, 'io.modelcontextprotocol/clientInfo': {name: 'incomplete'}}}),
  ]);
  assert.deepEqual(results.map(({id}) => id), [1, 2, 3, 4, 5, 6, 7, 8, 9, 10]);
  assert.equal(results[0].error.code, -32602);
  assert.equal(results[1].result.protocolVersion, '2025-11-25');
  assert.deepEqual(results[2].result.tools.map(tool => tool.name),
      ['lookup', 'decide', 'inspect', 'inspect_batch', 'detect_and_inspect']);
  assert.equal(results[2].result.resultType, undefined);
  assert.deepEqual(results[3].result.supportedVersions, ['2026-07-28', '2025-11-25']);
  assert.equal(results[3].result.cacheScope, 'public');
  assert.deepEqual(results[4].error, {
    code: -32022, message: 'Unsupported protocol version',
    data: {supported: ['2026-07-28', '2025-11-25'], requested: '2099-01-01'},
  });
  assert.deepEqual(results.slice(5).map(({error}) => error.code), [-32602, -32602, -32601, -32602, -32602]);
});

test('MCP names its input fields and describes every bound processor and operation', async () => {
  const [{result}] = await exchange([request(1, 'tools/list', {_meta: meta})]);
  const {inputSchema: schema} = result.tools.find(tool => tool.name === 'inspect');
  assert.deepEqual(result.tools.find(tool => tool.name === 'decide').inputSchema, schema);
  assert.equal(schema.type, 'object');
  assert.deepEqual(Object.keys(schema.properties), ['processor', 'operation', 'response']);
  assert.deepEqual(schema.required, ['processor', 'response']);
  assert.equal(schema.additionalProperties, false);
  for (const key of ['oneOf', 'allOf', 'anyOf']) assert.ok(!Object.hasOwn(schema, key));
  const {processor, operation, response} = schema.properties;
  const choices = openApi('test', 65536).components.schemas.InspectInput.oneOf;
  assert.deepEqual(processor.enum, [...new Set(choices.map(s => s.properties.processor.const))]);
  assert.deepEqual(operation.enum, [...new Set(choices.map(s => s.properties.operation.const))]);
  for (const name of processor.enum) {
    const required = choices.filter(s => s.properties.processor.const === name && s.required.includes('operation'));
    if (required.length) {
      assert.ok(operation.description.includes(name + ' (' + required.map(s => s.properties.operation.const).join(', ') + ')'));
    }
  }
  assert.deepEqual(response.type, ['object', 'string']);
  assert.match(response.description, /Elavon requires original Converge XML/u);
});

test('MCP advertises frame and batch limits and calls out secondary stops', async () => {
  const [{result}] = await exchange([request(1, 'tools/list', {_meta: meta})]);
  for (const tool of result.tools) {
    assert.match(tool.description, /65536 UTF-8 bytes/u);
    assert.match(tool.description, /Unmapped results omit the code/u);
    if (tool.name === 'decide') assert.match(tool.description, /every stops\[\]\.action .* even if primaryDecision is null/u);
    else if (tool.name !== 'lookup') assert.match(tool.description, /stop and stop_recurring on secondary signals/u);
  }
  const batch = result.tools.find(tool => tool.name === 'inspect_batch');
  assert.equal(batch.inputSchema.properties.items.maxItems, 1000);
  assert.match(batch.description, /1000/u);
});

test('lookup choices stay within the processor and selected API without echoing inputs', async () => {
  const invalid = {error: 'invalid_input'};
  const bad = {processor: 'plaid', field: 'private-field', code: 'private-code'};
  const cases = [
    [{...bad, api: 'auth-get-2020-09-14'}, {...invalid, choices: [
      {api: 'auth-get-2020-09-14', fields: ['error_code']},
    ]}],
    [{...bad, processor: 'authorize.net', field: 'payload.responseCode'}, {...invalid, choices: [
      {api: 'webhook-authcapture-created', fields: ['payload.responseCode']},
      {api: 'webhook-fraud-held', fields: ['payload.responseCode']},
      {api: 'webhook-fraud-approved', fields: ['payload.responseCode']},
    ]}],
    [{...bad, processor: 'private-processor'}, invalid],
    [{...bad, api: 'private-api'}, invalid],
    [{...bad, field: 'error_code', code: 42}, invalid],
  ];
  const replies = await exchange(cases.map(([args], id) =>
    request(id, 'tools/call', {_meta: meta, name: 'lookup', arguments: args})));
  assert.equal(replies.length, cases.length);
  replies.forEach(({result}, index) => {
    assert.equal(result.isError, true);
    assert.deepEqual(result.structuredContent, cases[index][1]);
    assert.deepEqual(JSON.parse(result.content[0].text), cases[index][1]);
  });
  assert.doesNotMatch(JSON.stringify(replies), /private-/u);
});

test('unsolicited modern continuation parameters yield invalid params without echoing data', async () => {
  const params = {_meta: meta, name: 'inspect', arguments: {processor: 'elavon', response: '<txn/>'}};
  const replies = await exchange([
    request(1, 'tools/call', {...params, requestState: 'private-marker'}),
    request(2, 'tools/call', {...params, inputResponses: {field: 'private-marker'}}),
  ]);
  for (const reply of replies) assert.deepEqual(reply.error, {code: -32602, message: 'Invalid params'});
  assert.ok(!JSON.stringify(replies).includes('private-marker'));
});

test('framing handles fragmented UTF-8, full-size messages and recovery on the next line', async () => {
  const valid = Buffer.from(request('café', 'server/discover', {_meta: meta}));
  const split = valid.indexOf(0xc3) + 1;
  const max = 64 * 1024;
  const results = await exchange([
    valid.subarray(0, split), valid.subarray(split),
    Buffer.alloc(max - valid.length + 1, 32), valid,
    Buffer.alloc(max, 32), Buffer.from('x\n'),
    Buffer.from([0xff, 10]),
    Buffer.from('{"private-note":\n'),
    Buffer.from('null\n'),
    valid,
  ]);
  assert.deepEqual(results.map(row => row.id ?? row.error.code), [
    'café', 'café', -32600, -32700, -32700, -32600, 'café',
  ]);
  for (const error of results.slice(2, -1)) assert.equal(Object.hasOwn(error, 'id'), false);
  assert.ok(!JSON.stringify(results).includes('private-note'));
});

test('only the terminating LF is outside the request byte limit', async () => {
  const json = request(12, 'ping').trimEnd().padEnd(65536);
  const [lf, crlf, shorter] = await exchange([json + '\n', json + '\r\n', json.slice(0, -1) + '\r\n']);
  assert.deepEqual(lf, {jsonrpc: '2.0', id: 12, result: {}});
  assert.equal(crlf.id, 12);
  assert.equal(crlf.error.code, -32600);
  assert.deepEqual(shorter, lf);
});

test('oversized calls recover only outer ids, skip notifications and resume at LF', async () => {
  const params = {_meta: meta, name: 'inspect', arguments: {
    id: 'private-nested', response: [{message: 'é'.repeat(70000) + '"}, "id": "private-fake", "x": "{\\'}],
  }};
  const last = Buffer.from(JSON.stringify({jsonrpc: '2.0', method: 'tools/call', params, id: 'café'}) + '\n');
  const escape = last.indexOf('\\"') + 1;
  const utf8 = last.lastIndexOf(0xc3) + 1;
  const results = await exchange([
    request(0, 'tools/call', params),
    last.subarray(0, 65536), last.subarray(65536, escape), last.subarray(escape, utf8), last.subarray(utf8),
    request(undefined, 'notifications/cancelled', params),
    ' '.repeat(65536) + request(9, 'ping'),
    request(10, 'ping'),
  ]);
  assert.deepEqual(results.map(row => row.id), [0, 'café', 9, 10]);
  for (const reply of results.slice(0, -1)) {
    assert.equal(reply.error.code, -32600);
    assert.match(reply.error.message, /65536 UTF-8 bytes.*Split/u);
  }
  assert.doesNotMatch(JSON.stringify(results), /private-/u);
  assert.deepEqual(results.at(-1).result, {});
});

test('malformed or oversized outer envelopes cannot supply a trusted request id', async () => {
  const large = 'private-marker'.repeat(5000);
  const results = await exchange([
    request(large, 'ping'),
    '{"jsonrpc":"2.0","id":"private-id","method":"ping","params":{"x":"' + large + '"]}\n',
    request(11, 'ping'),
  ]);
  for (const reply of results.slice(0, 2)) {
    assert.equal(reply.error.code, -32600);
    assert.equal(Object.hasOwn(reply, 'id'), false);
  }
  assert.doesNotMatch(JSON.stringify(results), /private-/u);
  assert.deepEqual(results[2], {jsonrpc: '2.0', id: 11, result: {}});
});

test('closing stdout releases a server still listening on stdin', {timeout: 2000}, async () => {
  const input = new PassThrough();
  const output = new PassThrough();
  const done = serveMcp(input, output);
  output.destroy();
  await assert.rejects(done, {code: 'ERR_STREAM_PREMATURE_CLOSE'});
  assert.equal(input.destroyed, true);
});
