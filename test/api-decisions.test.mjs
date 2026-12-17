import { hydrateEntry, storedEntries } from "../clients/javascript/catalog-format.mjs";
import assert from 'node:assert/strict';
import {spawn} from 'node:child_process';
import {once} from 'node:events';
import {after, before, test} from 'node:test';
import {fileURLToPath} from 'node:url';
import {isDeepStrictEqual} from 'node:util';
import {runInNewContext} from 'node:vm';

import {decide, inspect, lookup} from '@pwngh/decline';
import {advice} from './transport-fixture.mjs';
import {decideIn} from '../clients/javascript/decision.mjs';
import catalog from '../data/catalog.json' with {type: 'json'};

const status = {processor: 'authorize.net', api: 'json', field: 'transactionResponse.responseCode'};
const leaf = {...status, field: 'transactionResponse.errors[].errorCode', code: '27'};
const avsHint = [{field: 'avs', changes: ['staffText', 'sources']}];
const privateMarker = 'PRIVATE_PAYMENT_FIXTURE';
let server;
let address;
let logs = '';

test('offline decisions read data properties and reject unreadable records', () => {
  const expected = {error: 'invalid_input', issue: 'invalid_parameters'};
  const otherRealm = runInNewContext(`JSON.parse('{"processor":"nacha","code":"R24"}')`);
  assert.deepEqual(decide(otherRealm), decide({processor: 'nacha', code: 'R24'}));
  const accessor = {processor: 'nacha', get code() { throw new Error('Unexpected access'); }};
  assert.deepEqual(decide(accessor), expected);
  const {proxy, revoke} = Proxy.revocable({processor: 'nacha', code: 'R24'}, {});
  revoke();
  assert.deepEqual(decide(proxy), expected);
});

test('Authorize.net inspection reads only stable transaction data', () => {
  const transaction = response => ({processor: 'authorize.net', operation: 'transaction', response});
  const invalid = {error: 'invalid_input'};
  const first = {responseCode: '4', avsResultCode: 'Y'};
  const second = {responseCode: '2', avsResultCode: 'N'};
  let reads = 0;
  const alternating = {get transactionResponse() { return ++reads <= 2 ? first : second; }};
  const throwing = () => { throw new Error('An accessor was invoked'); };
  const accessor = (key, value = {}) => Object.defineProperty(value, key, {get: throwing});
  const revoked = Proxy.revocable({}, {});
  revoked.revoke();
  const data = {transactionResponse: accessor('accountNumber', {...first})};
  const expected = transaction({transactionResponse: first});
  for (const read of [inspect, decide]) {
    for (const body of [alternating, {createTransactionResponse: alternating},
      accessor('createTransactionResponse'), {transactionResponse: accessor('responseCode')},
      {transactionResponse: {errors: accessor('0', [{}])}}, revoked.proxy]) {
      assert.deepEqual(read(transaction(body)), invalid);
    }
    assert.deepEqual(read(accessor('response', {processor: 'authorize.net', operation: 'transaction'})), invalid);
    assert.deepEqual(read(transaction(accessor('payment', data))), read(expected));
    assert.deepEqual(read(transaction({createTransactionResponse: data})), read(expected));
  }
  assert.equal(reads, 0);
  assert.deepEqual(inspect(revoked.proxy), invalid);
});

before(async () => {
  server = spawn(process.execPath, [fileURLToPath(new URL('../api/server.mjs', import.meta.url))], {
    env: {...process.env, HOST: '127.0.0.1', PORT: '0'}, stdio: ['ignore', 'pipe', 'pipe'],
  });
  server.stdout.setEncoding('utf8');
  server.stdout.on('data', chunk => { logs += chunk; });
  server.stderr.on('data', chunk => { logs += chunk; });
  const [startup] = await once(server.stdout, 'data', {signal: AbortSignal.timeout(5000)});
  const match = /^Local API at (http:\/\/127\.0\.0\.1:\d+)$/m.exec(startup);
  assert.ok(match, startup);
  address = match[1];
});

after(async () => {
  if (server && server.exitCode === null && server.signalCode === null) {
    const closed = once(server, 'close', {signal: AbortSignal.timeout(5000)});
    server.kill('SIGKILL');
    await closed;
  }
  assert.ok(!logs.includes(privateMarker), 'the API logged a caller-supplied value');
});

function get(input, options = {}) {
  const query = typeof input === 'string' ? input : new URLSearchParams(input).toString();
  return fetch(address + '/v1/decide?' + query, {signal: AbortSignal.timeout(5000), ...options});
}

function expected(row) {
  const {processor, api, field, code, reason, errorKind, audience, cardStatus, sources} = row;
  return {
    processor, api, field, code, reason, errorKind, audience, cardStatus, sources,
    action: row.baseAction, usedContext: [], wouldChangeWith: [],
    staffText: row.processorText, dataVersion: catalog.dataVersion,
    ...(row.processorDeclineType ? {processorDeclineType: row.processorDeclineType} : {}),
    ...(row.networkDeclineCategory ? {networkDeclineCategory: row.networkDeclineCategory} : {}),
    ...(row.tested ? {tested: row.tested} : {}),
  };
}

async function expectError(input, statusCode, body, options) {
  const res = await get(input, options);
  assert.equal(res.status, statusCode);
  assert.equal(res.headers.get('cache-control'), 'no-store');
  assert.equal(res.headers.get('access-control-allow-origin'), '*');
  assert.deepEqual(await res.json(), body);
  return res;
}

test('decisions preserve field-level advice and citations across every processor', async () => {
  const rows = new Map();
  const entries = [...storedEntries(catalog)].map(row => hydrateEntry(catalog, row));
  for (const row of entries) {
    if (!rows.has(row.processor)) rows.set(row.processor, row);
  }
  const samples = [...rows.values(), entries.find(row => row.tested),
    lookup({processor: 'braintree', api: 'node', field: 'processorResponseCode', code: '2500'})];
  for (const row of samples) {
    const {processor, api, field, code} = row;
    const res = await get({processor, api, field, code});
    assert.equal(res.status, 200, [processor, api, field, code].join('/'));
    assert.equal(res.headers.get('access-control-allow-origin'), '*');
    assert.deepEqual(await res.json(), expected(row));
  }
});

test('response decisions expose every explicit stop without changing the primary action', () => {
  const braintree = response => decide({processor: 'braintree', response});
  const result = braintree({status: 'processor_declined', processorResponseCode: '2001',
    processorResponseType: 'hard_declined', merchantAdviceCode: '21'});
  assert.equal(result.primaryDecision.action, 'contact_customer');
  assert.equal(result.primaryDecision.processorDeclineType, 'soft');
  assert.deepEqual(result.stops, [{signalIndex: 2, action: 'stop'}, {signalIndex: 3, action: 'stop_recurring'}]);
  assert.deepEqual(result.stops.map(stop => result.report.signals[stop.signalIndex].field),
      ['processorResponseType', 'merchantAdviceCode']);

  const alone = braintree({merchantAdviceCode: '03'});
  assert.equal(alone.primaryDecision, null);
  assert.deepEqual(alone.stops, [{signalIndex: 0, action: 'stop'}]);
  assert.deepEqual(braintree({processorResponseCode: '2001', merchantAdviceCode: '99'}).stops, []);
});

test('qualified advice adds stop positions while the original outcome stays primary', async () => {
  for (const {input, query, answer, report} of advice) {
    assert.equal(answer.baseAction, 'stop');
    const res = await get(query);
    assert.equal(res.status, 200);
    assert.deepEqual(await res.json(), expected(answer));
    const decision = decide(input);
    assert.deepEqual(decision.report, report);
    assert.deepEqual(decision.primaryDecision, expected(report.primary));
    const indices = input.processor === 'stripe' ? [1] : [2, 3];
    assert.deepEqual(decision.stops, indices.map(signalIndex => ({signalIndex, action: 'stop'})));
  }
});

test('customer pauses and card retirement retain their separate scopes', () => {
  const suspended = decide({processor: 'dwolla', operation: 'event', response: {topic: 'customer_suspended'}});
  assert.equal(suspended.primaryDecision.action, 'pause_customer_transfers');
  assert.deepEqual(suspended.stops, []);

  const lost = decide({processor: 'stripe', response: {error: {decline_code: 'lost_card'}}});
  assert.equal(lost.primaryDecision.action, 'ask_new_card');
  assert.equal(lost.primaryDecision.cardStatus, 'retire');
  assert.deepEqual(lost.stops, []);
});

test('an inherited action on an unknown result cannot create a stop', () => {
  const unknown = Object.assign(Object.create({baseAction: 'stop'}), {reason: 'unknown', code: '99'});
  const report = {primary: null, signals: [{field: 'merchantAdviceCode', result: unknown}]};
  assert.deepEqual(decideIn(catalog, {processor: 'braintree', response: {}}, () => report).stops, []);
});

test('only a single-field processor can omit field, even when an API or code narrows the answer', async () => {
  for (const [processor, code] of [
    ['nacha', 'R01'], ['iso8583', '00'], ['quickbooks', 'PMT-1000'],
  ]) {
    const row = [...storedEntries(catalog)].find(row => row.processor === processor && row.code === code);
    assert.deepEqual(await (await get({processor, code})).json(), expected(hydrateEntry(catalog, row)));
  }
  for (const input of [{processor: 'stripe', code: 'insufficient_funds'}, {processor: 'plaid', code: 'ITEM_LOGIN_REQUIRED'},
    {processor: 'authorize.net', api: 'sim-hosted', code: '8'}]) {
    await expectError(input, 400, {error: 'invalid_input', issue: 'field_required'});
  }
  const event = {processor: 'authorize.net', field: 'payload.responseCode', code: '4'};
  await expectError(event, 400, {error: 'invalid_input', issue: 'api_required'});
  const qualified = {...event, api: 'webhook-fraud-held'};
  assert.deepEqual(await (await get(qualified)).json(), expected(lookup(qualified)));
});

test('a scoped AVS observation changes the staff explanation and cites both original fields', async () => {
  const eligible = [...['2', '3', '4'].map(code => ({...status, code})), leaf];
  for (const input of eligible) {
    const primary = lookup(input);
    const baseline = expected(primary);
    assert.deepEqual(await (await get(input)).json(), {...baseline, wouldChangeWith: avsHint});
    for (const avs of ['A', 'B', 'E', 'G', 'N', 'P', 'R', 'S', 'U', 'W', 'X', 'Y', 'Z']) {
      const detail = lookup({...status, field: 'transactionResponse.avsResultCode', code: avs});
      const res = await get({...input, avs});
      assert.equal(res.status, 200);
      const {staffText, sources, ...rest} = await res.json();
      assert.ok(staffText.includes(primary.processorText));
      assert.ok(staffText.includes(detail.processorText));
      assert.ok(staffText.includes('AVS returned ' + avs + '.'));
      const discrepancy = input.field === leaf.field && ['X', 'Y', 'P'].includes(avs);
      assert.equal(staffText.includes('two fields disagree'), discrepancy);
      const citations = [...primary.sources];
      for (const source of detail.sources) {
        if (!citations.some(other => isDeepStrictEqual(other, source))) citations.push(source);
      }
      assert.deepEqual(sources, citations);
      assert.deepEqual({...rest, staffText: baseline.staffText, sources: baseline.sources},
          {...baseline, usedContext: ['avs']});
    }
  }
});

test('a field decision reports the code while inspection uses the complete operation', async () => {
  const field = await (await get({...status, code: '1'})).json();
  assert.deepEqual([field.reason, field.action], ['approved', 'no_action']);
  for (const [resultCode, expectedReason] of [['Error', 'request_error'], ['Ok', 'approved'], [null, null]]) {
    const response = {transactionResponse: {responseCode: '1'}};
    if (resultCode) response.messages = {resultCode};
    const report = await fetch(address + '/v1/inspect', {
      method: 'POST', headers: {'content-type': 'application/json'}, signal: AbortSignal.timeout(5000),
      body: JSON.stringify({processor: 'authorize.net', operation: 'transaction', response}),
    });
    assert.equal(report.status, 200);
    const {primary} = await report.json();
    assert.equal(primary?.reason ?? null, expectedReason);
  }
});

test('query validation preserves leading zeros and keeps unknown values out of responses and logs', async () => {
  const unknown = {reason: 'unknown', dataVersion: catalog.dataVersion};
  for (const input of [{...status, code: '04'}, {processor: 'plaid', field: 'error_code', code: privateMarker}]) {
    await expectError(input, 404, unknown, {headers: {'if-none-match': '*'}});
  }
  const query = 'processor=nacha&code=R01';
  for (const raw of ['', 'processor=nacha', 'code=R01', query + '&%63ode=R02', query + '&%FF=x', 'processor=nacha&code=%GG',
    query + '&email=' + privateMarker, query + '&' + privateMarker + '=x',
    query + '&cvv=123', query + '&amount=5', query + '&rawResponse=' + privateMarker,
    'processor=nacha&response=R24', 'processor=elavon&operation=sale&response=' + privateMarker]) {
    await expectError(raw, 400, {error: 'invalid_input', issue: 'invalid_parameters'});
  }
  await expectError({...status, field: 'transactionResponse.errors.errorCode', code: '27'}, 400,
      {error: 'invalid_input', issue: 'invalid_lookup'});
  for (const input of [{processor: 'nacha', code: 'R01', avs: 'N'}, {...status, code: '1', avs: 'N'}]) {
    await expectError(input, 400, {error: 'invalid_input', issue: 'unsupported_context'});
  }
  for (const avs of ['Q', 'a', '123', privateMarker]) {
    await expectError({...status, code: '4', avs}, 400, {error: 'invalid_input', issue: 'invalid_avs'});
  }
  await expectError({processor: 'nacha', code: 'R99', avs: '123'}, 400,
      {error: 'invalid_input', issue: 'invalid_avs'});
});

test('GET revalidates the exact decision representation and other methods receive Allow', async () => {
  const query = {...status, code: '4'};
  const res = await get(query);
  const tag = res.headers.get('etag');
  assert.ok(tag);
  assert.equal(res.headers.get('cache-control'), 'no-cache');
  await res.text();
  const cached = await get(query, {headers: {'if-none-match': tag}});
  assert.equal(cached.status, 304);
  assert.equal(await cached.text(), '');
  const changed = await get({...query, avs: 'N'}, {headers: {'if-none-match': tag}});
  assert.equal(changed.status, 200);
  assert.notEqual(changed.headers.get('etag'), tag);
  await changed.text();
  const wrongMethod = await expectError(query, 405, {error: 'method_not_allowed'}, {method: 'PUT'});
  assert.equal(wrongMethod.headers.get('allow'), 'GET, POST');
});

test('a future context rule or retry cannot silently become a context-free decision', () => {
  const input = {...status, code: '4'};
  const row = [...storedEntries(catalog)].find(row => row.processor === input.processor && row.api === input.api &&
      row.field === input.field && row.code === input.code);
  const rule = {id: 'fixture-only', effectiveFrom: '2026-01-01'};
  const observation = [...storedEntries(catalog)].find(row => row.api === input.api && row.processor === input.processor &&
      row.field === 'transactionResponse.avsResultCode' && row.code === 'A');
  for (const change of [{rules: [rule]}, {baseAction: 'retry'}]) {
    const snapshot = replacingEntry(catalog, row, change);
    assert.deepEqual(decideIn(snapshot, input), {error: 'decision_unavailable'});
    const scoped = replacingEntry(catalog, observation, change);
    assert.deepEqual(decideIn(scoped, {...input, avs: 'A'}), {error: 'decision_unavailable'});
  }
});

function replacingEntry(catalog, row, change) {
  const key = [row.processor, row.api, row.field].join("|");
  const scope = catalog.entriesByScope[key];
  return {...catalog, entriesByScope: {...catalog.entriesByScope,
    [key]: {...scope, exact: {...scope.exact, [row.code]: {...row, ...change}}}}};
}
