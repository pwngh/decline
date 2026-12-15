import assert from 'node:assert/strict';
import {PassThrough, Readable, Writable} from 'node:stream';
import test from 'node:test';
import {detectAndInspect, inspect, inspectBatch, lookup} from '@pwngh/decline';
import {detected, payload, report, unknown, unlisted} from './transport-fixture.mjs';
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
    ['lookup', exact, lookup(exact)],
    ['lookup', {...exact, code: '04'}, unknown],
    ['lookup', {...exact, code: 4}, {error: 'invalid_input'}],
    ['inspect', payload, inspect(payload)],
    ['inspect_batch', {items: [payload, null]}, {results: inspectBatch([payload, null])}],
    ['inspect_batch', {items: {}}, {error: 'invalid_input'}],
    ['detect_and_inspect', {response: payload.response}, detectAndInspect(payload.response)],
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
  });
});

test('unknown codes stay out of MCP text and structured content', async () => {
  const cases = [
    ['lookup', unlisted, unknown],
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
  assert.deepEqual(results[2].result.tools.map(tool => tool.name), ['lookup', 'inspect', 'inspect_batch', 'detect_and_inspect']);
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

test('closing stdout releases a server still listening on stdin', {timeout: 2000}, async () => {
  const input = new PassThrough();
  const output = new PassThrough();
  const done = serveMcp(input, output);
  output.destroy();
  await assert.rejects(done, {code: 'ERR_STREAM_PREMATURE_CLOSE'});
  assert.equal(input.destroyed, true);
});
