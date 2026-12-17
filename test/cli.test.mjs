import assert from 'node:assert/strict';
import {spawn, spawnSync} from 'node:child_process';
import {once} from 'node:events';
import {createInterface} from 'node:readline';
import test from 'node:test';
import {fileURLToPath} from 'node:url';
import {decide, detectAndInspect, inspect, inspectBatch, lookup} from '@pwngh/decline';
import {adviceReports, decision, detected, payload, report, unknown, unlisted} from './transport-fixture.mjs';

const cli = fileURLToPath(new URL('../bin/decline.mjs', import.meta.url));
const scope = {processor: 'authorize.net', api: 'json', field: 'transactionResponse.responseCode'};
const inspectArgs = ['inspect', '--processor', scope.processor, '--operation', 'transaction'];

function run(args, input = '') {
  const result = spawnSync(process.execPath, [cli, ...args], {input, encoding: 'utf8', timeout: 5000});
  assert.ifError(result.error);
  return result;
}

test('lookup distinguishes leading zeros from numeric input', () => {
  for (const code of ['4', '04', 4]) {
    const request = {...scope, code};
    const result = run(['lookup'], JSON.stringify(request, null, 2));
    assert.deepEqual(JSON.parse(result.stdout), code === '04' ? unknown : lookup(request));
    assert.equal(result.status, code === 4 ? 1 : 0);
    assert.equal(result.stderr, code === 4 ? 'input: invalid_input\n' : '');
  }
});

test('scoped inspect retains matched and unmapped signals and operation errors', () => {
  const response = {transactionResponse: {responseCode: '4', errors: [{errorCode: '9999'}]}};
  const result = run(inspectArgs, JSON.stringify(response));
  const expected = inspect({processor: scope.processor, operation: 'transaction', response});
  assert.equal(expected.signals[1].result.code, '9999');
  expected.signals[1].result = unknown;
  assert.deepEqual(JSON.parse(result.stdout), expected);
  assert.equal(result.status, 0);
  assert.equal(result.stderr, '');
  const unspecified = run(['inspect', '--processor', scope.processor], JSON.stringify(response));
  assert.deepEqual(JSON.parse(unspecified.stdout), inspect({processor: scope.processor, response}));
  assert.equal(unspecified.status, 1);
  assert.equal(unspecified.stderr, 'input: operation_required\n');
});

test('decide leads with the next step and every stop, and takes the same flags as inspect', () => {
  const response = {status: 'processor_declined', processorResponseCode: '2001', merchantAdviceCode: '21'};
  for (const flags of [[], ['--operation', 'transaction']]) {
    const result = run(['decide', '--processor', 'braintree', ...flags], JSON.stringify(response));
    assert.deepEqual([result.status, result.stderr], [0, '']);
    const value = JSON.parse(result.stdout);
    assert.deepEqual(Object.keys(value), ['primaryDecision', 'stops', 'report']);
    assert.equal(value.primaryDecision.action, 'contact_customer');
    assert.deepEqual(value.stops, [{signalIndex: 2, action: 'stop_recurring'}]);
    assert.deepEqual(value, decide({processor: 'braintree', operation: 'transaction', response}));
  }
  const alone = run(['decide', '--processor', 'braintree', '--ndjson'],
      JSON.stringify({merchantAdviceCode: '03'}) + '\nnot json\n');
  const [first, second] = alone.stdout.trim().split('\n').map(line => JSON.parse(line));
  assert.deepEqual([first.primaryDecision, first.stops], [null, [{signalIndex: 0, action: 'stop'}]]);
  assert.deepEqual([alone.status, second, alone.stderr], [1, {error: 'invalid_json'}, 'line 2: invalid JSON\n']);
});

test('response routing errors survive CLI detection and inspection', () => {
  const hook = {webhook_type: 'AUTH', webhook_code: 'AUTOMATICALLY_VERIFIED'};
  const error = {last_payment_error: {decline_code: 'lost_card'}};
  for (const [args, input, expected] of [
    [['detect-and-inspect'], error, {error: 'unrecognized_operation'}],
    [['inspect', '--processor', 'plaid'], hook, {error: 'operation_required', operations: ['authError', 'authWebhook']}],
    [['decide', '--processor', 'plaid'], hook, {error: 'operation_required', operations: ['authError', 'authWebhook']}],
    [['decide', '--processor', 'stripe'], null, {error: 'invalid_input'}],
  ]) {
    const result = run(args, JSON.stringify(input));
    assert.equal(result.status, 1);
    assert.deepEqual(JSON.parse(result.stdout), expected);
    assert.equal(result.stderr, 'input: ' + expected.error + '\n');
  }
});

test('advice keeps its field order and unknown codes stay out of stdout and stderr', () => {
  for (const [args, input, expected] of [
    ...adviceReports.flatMap(({input, query, answer, decision, report, detected}) => [
      [['lookup'], query, answer],
      [['decide', '--processor', input.processor], input.response, decision],
      [['inspect', '--processor', input.processor], input.response, report],
      [['detect-and-inspect'], input.response, detected],
    ]),
    [['inspect-batch'], adviceReports.map(item => item.input), adviceReports.map(item => item.report)],
    [['lookup'], unlisted, unknown],
    [['decide', '--processor', 'stripe'], payload.response, decision],
    [['inspect', '--processor', 'stripe'], payload.response, report],
    [['inspect-batch'], [payload], [report]],
    [['detect-and-inspect', '--ndjson'], payload.response, detected],
  ]) {
    const result = run(args, JSON.stringify(input));
    assert.equal(result.status, 0);
    assert.equal(result.stderr, '');
    assert.deepEqual(JSON.parse(result.stdout), expected);
    assert.doesNotMatch(result.stdout, /4242424242424242|tok_private_test/u);
  }
});

test('NDJSON continues past bad records and counts physical input lines', () => {
  const input = [JSON.stringify({...scope, code: '4'}), '', '{"private":"DO_NOT_ECHO",',
    JSON.stringify({...scope, code: 4}), JSON.stringify({...scope, code: '04'})].join('\r\n');
  const runBatch = run(['lookup', '--ndjson'], input);
  assert.equal(runBatch.status, 1);
  assert.equal(runBatch.stderr, 'line 3: invalid JSON\nline 4: invalid_input\n');
  assert.deepEqual(runBatch.stdout.trimEnd().split('\n').map(line => JSON.parse(line)), [
    lookup({...scope, code: '4'}), {error: 'invalid_json'}, {error: 'invalid_input'}, unknown,
  ]);
  const malformed = run(inspectArgs, '{"private":"DO_NOT_ECHO",');
  assert.equal(malformed.status, 1);
  assert.deepEqual(JSON.parse(malformed.stdout), {error: 'invalid_json'});
  assert.equal(malformed.stderr, 'input: invalid JSON\n');
});

test('NDJSON emits a result while stdin is still open', {timeout: 6000}, async t => {
  const child = spawn(process.execPath, [cli, ...inspectArgs, '--ndjson'], {stdio: ['pipe', 'pipe', 'pipe']});
  t.after(() => child.kill());
  const closed = once(child, 'close');
  const lines = createInterface({input: child.stdout})[Symbol.asyncIterator]();
  child.stdin.write('{"transactionResponse":{"responseCode":"4"}}\n');
  const first = await lines.next();
  assert.equal(JSON.parse(first.value).primary.reason, 'held_for_review');
  child.stdin.end('\n');
  assert.deepEqual(await closed, [0, null]);
  assert.equal((await lines.next()).done, true);
});

test('bad options fail before reading input and empty NDJSON is a successful empty batch', () => {
  for (const args of [[], ['inspect'], ['decide'], ['lookup', '--processor', 'private-value'],
    ['decide', '--processor', 'private-value'], ['decide', '--processor', 'stripe', '--operation', 'private-value'],
    ['--mcp', '--ndjson'], ['--mcp', '--mcp'], ['--mcp', 'private-value', '--help'],
    ['inspect', '--processor', 'stripe', '--processor', 'other'], ['inspect', '--operation'],
    ['inspect', '--processor', 'private-value', '--ndjson'],
    ['inspect', '--processor', 'stripe', '--operation', 'private-value', '--ndjson'],
    ['inspect', '--processor', 'authorize.net', '--operation', 'status', '--ndjson']]) {
    const result = run(args);
    assert.equal(result.status, 2);
    assert.equal(result.stdout, '');
    assert.match(result.stderr, /^Usage: decline lookup /u);
    assert.doesNotMatch(result.stderr, /private-value/u);
  }
  const empty = run(['lookup', '--ndjson'], '\n \n');
  assert.deepEqual([empty.status, empty.stdout, empty.stderr], [0, '', '']);
});

test('closing the output pipe ends a streaming lookup with stdin open', {timeout: 5000}, async t => {
  const child = spawn(process.execPath, [cli, 'lookup', '--ndjson']);
  t.after(() => child.kill());
  const closed = once(child, 'close');
  const row = JSON.stringify({...scope, code: '4'}) + '\n';
  child.stdin.write(row);
  await once(child.stdout, 'data');
  child.stdout.destroy();
  child.stdin.write(row);
  assert.deepEqual(await closed, [0, null]);
});

test('MCP help is explicit and an early client disconnect releases stdin', {timeout: 5000}, async t => {
  const help = run(['--mcp', '--help']);
  assert.equal(help.status, 0);
  assert.match(help.stdout, /decline --mcp/u);
  const child = spawn(process.execPath, [cli, '--mcp']);
  t.after(() => child.kill());
  const closed = once(child, 'close');
  const ping = id => JSON.stringify({jsonrpc: '2.0', method: 'ping', id}) + '\n';
  child.stdin.write(ping(1));
  assert.deepEqual(JSON.parse((await once(child.stdout, 'data'))[0]), {jsonrpc: '2.0', id: 1, result: {}});
  child.stdout.destroy();
  child.stdin.write(ping(2));
  assert.deepEqual(await closed, [0, null]);
});

test('batch and automatic inspection mirror public results and CLI exit behavior', () => {
  const response = {transactionResponse: {responseCode: '4'}};
  const items = [{...scope, operation: 'transaction', response}, null];
  const batch = run(['inspect-batch'], JSON.stringify(items));
  assert.equal(batch.status, 0);
  assert.deepEqual(JSON.parse(batch.stdout), inspectBatch(items));
  assert.equal(batch.stderr, '');

  const badBatch = run(['inspect-batch'], '{}');
  assert.equal(badBatch.status, 1);
  assert.deepEqual(JSON.parse(badBatch.stdout), {error: 'invalid_input'});

  const routed = run(['detect-and-inspect', '--ndjson'], JSON.stringify(response) + '\n{"status":"declined"}\n');
  assert.equal(routed.status, 1);
  assert.deepEqual(routed.stdout.trim().split('\n').map(line => JSON.parse(line)),
    [detectAndInspect(response), {error: 'unrecognized_operation'}]);
});
