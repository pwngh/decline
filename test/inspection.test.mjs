import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import {createHash} from 'node:crypto';
import {readFileSync} from 'node:fs';
import test from 'node:test';
import {fileURLToPath} from 'node:url';
import {decline, detectAndInspect, inspect, inspectBatch, lookup} from '@pwngh/decline';
import bindings from '../clients/operations.json' with {type: 'json'};
import fixtures from './provider-responses.json' with {type: 'json'};

const field = 'transactionResponse.responseCode';
const auth = response => ({processor: 'authorize.net', operation: 'transaction', response});
const braintree = advice => ({
  processor: 'braintree', response: {transaction: {processorResponseCode: '2001', merchantAdviceCode: advice}},
});
const stripe = {processor: 'stripe', response: {error: {
  decline_code: 'insufficient_funds', code: 'card_declined', type: 'card_error', network_decline_code: '51',
}}};
const repeated = {processor: 'square', response: {
  errors: [{}, {code: 'CARD_DECLINED'}, {code: 'INSUFFICIENT_FUNDS'}],
}};
const rejectedApproval = {processor: 'braintree', response: {
  processorResponseCode: '1000', gatewayRejectionReason: 'fraud',
}};
const noStatus = {processor: 'affinipay', response: {
  failure_code: 'settlement_failed', messages: [{code: 'card_expired'}],
}};
const capture = code => ({payments: {captures: [{processor_response: {response_code: code}}]}});
const malformedOrder = {processor: 'paypal', operation: 'order', response: {
  status: 'COMPLETED', purchase_units: [capture('5120'), {payments: {authorizations: false}}, capture('0000')],
}};

test('Braintree retains both the transaction outcome and the separately scoped merchant advice', () => {
  for (const [code, action] of [['03', 'stop'], ['21', 'stop_recurring']]) {
    const input = braintree(code);
    const result = decline.inspect(input);
    const at = (field, code) => lookup({processor: 'braintree', api: 'node', field, code});
    const outcome = at('processorResponseCode', '2001');
    const advice = at('merchantAdviceCode', code);
    assert.equal(outcome.reason, 'insufficient_funds');
    assert.equal(advice.baseAction, action);
    assert.deepEqual(result, {
      processor: 'braintree', api: 'node', operation: 'transaction', primary: outcome,
      signals: [{field: outcome.field, result: outcome}, {field: advice.field, result: advice}],
    });
    assert.deepEqual(inspect(input), result);
  }
});

test('Stripe keeps the decline code ahead of both wrappers and omits unbound response fields', () => {
  const result = inspect(stripe);
  const fields = ['error.decline_code', 'error.code', 'error.type'];
  assert.deepEqual(result.signals.map(s => s.field), fields);
  assert.equal(result.primary.reason, 'insufficient_funds');
  assert.deepEqual(result.signals.map(s => s.result), fields.map(field =>
    lookup({processor: 'stripe', api: 'v1', field, code: stripe.response.error[field.split('.')[1]]})));
});

test('incomplete and contradictory responses retain the source of each decision', () => {
  const rejected = inspect(rejectedApproval);
  assert.equal(rejected.primary, null);
  assert.deepEqual(rejected.signals.map(s => s.result.code), ['1000', 'fraud']);
  const affiniPay = inspect(noStatus);
  assert.equal(affiniPay.primary.field, 'messages[].code');
  assert.equal(affiniPay.primary.baseAction, 'ask_new_card');
  assert.deepEqual(inspect(malformedOrder), {error: 'invalid_input'});
  assert.equal(decline.paypal.order(malformedOrder.response).code, 'COMPLETED');
});

test('PHP associative decoding preserves PayPal indices across empty records', () => {
  const input = {processor: 'paypal', operation: 'order', response: {
    status: 'COMPLETED', purchase_units: [{}, {payments: {}}, capture('5120')],
  }};
  const php = fileURLToPath(new URL('../clients/php/decline.php', import.meta.url));
  const script = String.raw`require $argv[1];
    echo json_encode(\Decline\inspect(json_decode(stream_get_contents(STDIN), true)), JSON_THROW_ON_ERROR);`;
  const run = spawnSync('php', ['-r', script, php], {input: JSON.stringify(input), encoding: 'utf8'});
  assert.equal(run.status, 0, run.stderr);
  assert.deepEqual(JSON.parse(run.stdout), inspect(input));
  assert.equal(inspect(input).signals[1].index, 0);
});

test('approval guards, invalid inputs, repeated fields and leading zeros survive inspection', () => {
  const guarded = inspect(auth({
    messages: {resultCode: 'Error', message: [{code: 'E00027'}]}, transactionResponse: {responseCode: '1'},
  }));
  assert.equal(guarded.primary.code, 'E00027');
  assert.deepEqual(guarded.signals.find(s => s.field === field).result, {error: 'invalid_input'});

  for (const [code, reason] of [['4', 'held_for_review'], ['04', 'unknown'], [4, undefined]]) {
    const result = inspect(auth({transactionResponse: {responseCode: code}}));
    assert.equal(result.signals[0].result.reason, reason);
    assert.deepEqual(result.signals[0].result, decline.authorizeNet.status({code}));
    assert.deepEqual(result.primary, code === '4' ? result.signals[0].result : null);
  }
  const many = inspect(repeated);
  assert.equal(many.primary, null);
  assert.deepEqual(many.signals.map(s => s.index), [1, 2]);
  assert.deepEqual(inspect({processor: 'authorize.net', response: {}}), {
    error: 'operation_required', operations: ['transaction', 'getTransactionDetails', 'acceptJs'],
  });
  assert.deepEqual(inspect({...auth({}), operation: 'status'}), {error: 'invalid_input'});
  assert.deepEqual(inspect({processor: 'stripe', response: {unrelated: 'private'}}).signals, []);
  for (const input of [null, {}, {...stripe, operation: null}, {...stripe, extra: true}]) {
    assert.deepEqual(inspect(input), {error: 'invalid_input'});
  }
});

test('all three public clients agree on every response operation, wire fixture and signal', () => {
  const inputs = fixtures.filter(f => f.provider + '.' + f.method !== 'authorizeNet.status').map(f => ({
    processor: bindings[f.provider + '.' + f.method].processor, operation: f.method, response: f.body,
  }));
  inputs.push(braintree('03'), braintree('21'), stripe, repeated, auth({}), {processor: 'paypal', response: {}});
  inputs.push(rejectedApproval, noStatus, malformedOrder);
  const expected = inputs.map(inspect);
  const sourced = new Set();
  for (const r of expected) {
    if (r.signals?.some(s => s.result.sources?.length)) sourced.add(r.processor + '/' + r.operation);
  }
  const eligible = Object.entries(bindings).filter(([n]) => n !== 'authorizeNet.status');
  assert.deepEqual(sourced, new Set(eligible.map(([name, b]) => b.processor + '/' + name.split('.')[1])));
  const php = fileURLToPath(new URL('../clients/php/decline.php', import.meta.url));
  const processes = [
    ['python3', ['-B', '-c', 'import sys,json; from decline import inspect; print(json.dumps([inspect(x) for x in json.load(sys.stdin)]))']],
    ['php', ['-r', String.raw`require $argv[1]; echo json_encode(array_map('Decline\\inspect', json_decode(stream_get_contents(STDIN))), JSON_THROW_ON_ERROR);`, php]],
  ];
  for (const [cmd, args] of processes) {
    const result = spawnSync(cmd, args, {
      input: JSON.stringify(inputs), encoding: 'utf8', maxBuffer: 8 * 1024 * 1024,
      env: {...process.env, PYTHONPATH: fileURLToPath(new URL('../clients/python', import.meta.url))},
    });
    assert.ifError(result.error);
    assert.equal(result.status, 0, result.stderr);
    const actual = JSON.parse(result.stdout);
    assert.equal(actual.length, expected.length);
    actual.forEach((r, i) => assert.deepEqual(r, expected[i], cmd + ': ' + JSON.stringify(inputs[i])));
  }
});

test('reporting inspection accepts a wire integer while exact lookup keeps the original code type', () => {
  const processor = 'authorize.net';
  const field = 'transaction.responseReasonCode';
  const operation = 'getTransactionDetails';
  for (const [wire, code] of [[8, '8'], ['08', '08']]) {
    const response = {transaction: {responseReasonCode: wire}};
    const decision = lookup({processor, api: 'json', field, code});
    assert.deepEqual(decline.inspect({processor, operation, response}).signals, [{field, result: decision}]);
  }
  assert.deepEqual(lookup({processor, api: 'json', field, code: 8}), {error: 'invalid_input'});
});

test('a failed transaction details request reports its own error in one inspection', () => {
  const messages = {resultCode: 'Error', message: {code: 'E00007'}};
  const transaction = {transactionStatus: 'settledSuccessfully'};
  const input = {processor: 'authorize.net', operation: 'getTransactionDetails'};
  const result = inspect({...input, response: {getTransactionDetailsResponse: {messages, transaction}}});
  assert.deepEqual(result.primary, lookup({
    processor: input.processor, api: 'json', field: 'messages.message[].code', code: 'E00007',
  }));
  assert.deepEqual(result.signals.map(signal => signal.result.code), ['E00007', 'Error', 'settledSuccessfully']);
});

test('Authorize.net inspection refines a decline and retains each original signal', () => {
  const response = {transactionResponse: {
    responseCode: '2', errors: [{errorCode: '2'}, {errorCode: '27'}],
  }};
  const detail = 'transactionResponse.errors[].errorCode';
  const at = (field, code) => lookup({processor: 'authorize.net', api: 'json', field, code});
  const {primary, signals} = inspect(auth(response));
  assert.deepEqual(primary, at(detail, '27'));
  assert.deepEqual(signals, [
    {field, result: at(field, '2')},
    {field: detail, index: 0, result: at(detail, '2')},
    {field: detail, index: 1, result: at(detail, '27')},
  ]);
  assert.deepEqual(decline.authorizeNet.transaction(response), at(field, '2'));
});

test('batch size and hostile data properties fail without invoking accessors', () => {
  const valid = auth({transactionResponse: {responseCode: '4'}});
  const invalid = {error: 'invalid_input'};
  assert.equal(inspectBatch(Array(1000).fill(null)).length, 1000);
  assert.deepEqual(inspectBatch(Array(1001)), invalid);

  const hostile = {transactionResponse: {get responseCode() { assert.fail('accessor ran'); }}};
  const requests = [valid, auth(hostile), valid];
  Object.defineProperty(requests, '2', {get() { assert.fail('slot accessor ran'); }});
  assert.deepEqual(inspectBatch(requests), [inspect(valid), invalid, invalid]);
  assert.deepEqual(detectAndInspect(hostile), invalid);
  const inherited = Object.create({transactionResponse: {responseCode: '4'}});
  assert.deepEqual(detectAndInspect(inherited), {error: 'unrecognized_operation'});
  for (const key of ['__proto__', 'constructor', 'prototype']) {
    const injected = {...valid.response, metadata: {[key]: {}}};
    assert.deepEqual(detectAndInspect(injected), invalid);
    assert.deepEqual(inspectBatch([auth(injected), valid]), [invalid, inspect(valid)]);
  }
});

test('catalog integrity requires every configured pin and rejects accessor options', t => {
  const bytes = readFileSync(new URL('../data/catalog.json', import.meta.url));
  const sha256 = createHash('sha256').update(bytes).digest('hex');
  const sha384 = createHash('sha384').update(bytes).digest('hex');
  const input = auth({transactionResponse: {responseCode: '4'}});
  const expected = inspect(input);
  const failed = {error: 'catalog_integrity_failed'};
  assert.deepEqual(inspect(input, {expectedCatalogSha256: sha256.toUpperCase()}), expected);
  assert.deepEqual(inspectBatch([], {expectedCatalogSha256: '0'.repeat(64)}), failed);
  assert.deepEqual(detectAndInspect({}, {expectedCatalogSha256: null}), failed);
  assert.deepEqual(inspect(input, {get expectedCatalogSha256() { assert.fail('pin getter ran'); }}), failed);

  const previous = [process.env.DECLINE_CATALOG_SHA256, process.env.DECLINE_CATALOG_SHA384];
  t.after(() => {
    for (const [index, key] of ['DECLINE_CATALOG_SHA256', 'DECLINE_CATALOG_SHA384'].entries()) {
      if (previous[index] === undefined) delete process.env[key];
      else process.env[key] = previous[index];
    }
  });
  process.env.DECLINE_CATALOG_SHA256 = sha256;
  process.env.DECLINE_CATALOG_SHA384 = sha384;
  assert.deepEqual(inspect(input), expected);
  process.env.DECLINE_CATALOG_SHA384 = 'bad';
  assert.deepEqual(inspect(input, {expectedCatalogSha256: sha256}), failed);
});
