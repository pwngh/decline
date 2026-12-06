import assert from 'node:assert/strict';
import {spawnSync} from 'node:child_process';
import test from 'node:test';
import {fileURLToPath} from 'node:url';

import {customerText, decline} from '@pwngh/decline';

const neutral = 'Your payment could not be completed.';
const securityCode = 'Please check your card’s security code.';

function checkout(code, extra = {}) {
  return {processor: 'stripe', response: {error: {
    type: 'card_error', code: 'card_declined', decline_code: code, ...extra,
  }}};
}

const inputs = [
  [checkout('fraudulent'), neutral],
  [checkout('lost_card'), neutral],
  [checkout('stolen_card', {message: 'private issuer detail', charge: 'private ID'}), neutral],
  [checkout('incorrect_cvc', {code: 'incorrect_cvc'}), securityCode],
  [checkout('expired_card'), 'Please update the payment method for this payment.'],
  [checkout('authentication_required'), 'Please complete the verification step for this payment.'],
  [{...checkout('incorrect_cvc'), operation: 'error'}, securityCode],
  [{processor: 'stripe', response: JSON.stringify(checkout('incorrect_cvc').response)}, null],
  [{processor: 'stripe', response: '{"error":{"type":"card_error","code":"expired_card","code":"card_declined","decline_code":"incorrect_cvc"}}'}, null],
  [checkout('incorrect_cvc', {charge: {status: 'succeeded', paid: true}}), null],
  [checkout('incorrect_cvc', {charge: null, param: null}), securityCode],
  [checkout('incorrect_cvc', {code: 'expired_card'}), null],
  [checkout('expired_card', {type: 'api_error'}), null],
  [checkout('lost_card', {network_decline_code: '05'}), null],
  [checkout('expired_card', {payment_intent: {status: 'succeeded'}}), null],
  [{...checkout('lost_card'), response: {...checkout('lost_card').response, status: 'pending'}}, null],
  [checkout('insufficient_funds'), null],
  [checkout('04'), null],
  [checkout(4), null],
  [checkout('constructor'), null],
  [checkout('expired_card', {code: null}), null],
  [{processor: 'stripe', response: {error: {decline_code: 'lost_card'}}}, null],
  [{...checkout('lost_card'), operation: 'paymentIntent'}, null],
  [{...checkout('lost_card'), primary: {reason: 'lost_or_stolen_card'}}, null],
  [{processor: 'stripe', response: {primary: {reason: 'expired_card'}, signals: []}}, null],
  [{processor: 'stripe', response: '{"error":'}, null],
  [{processor: 'stripe', response: []}, null],
  [{processor: 'authorize.net', operation: 'transaction', response: {transactionResponse: {responseCode: '4', cvvResultCode: 'N'}}}, null],
  [{processor: 'authorize.net', operation: 'transaction', response: {messages: {message: [{code: 'E00007'}]}}}, null],
  [{processor: 'iso8583', response: {fields: {'39': '10'}}}, null],
  [{processor: 'braintree', response: {processorResponseCode: '2001', merchantAdviceCode: '21'}}, null],
  [{processor: 'square', response: {errors: [{code: 'CARD_DECLINED'}, {code: 'BAD_EXPIRATION'}]}}, null],
  [null, null],
];

test('customer guidance returns only the expected checkout text in all three languages', () => {
  const requests = inputs.map(([input]) => input);
  const expected = inputs.map(([, output]) => output);
  assert.equal(decline.customerText, customerText);
  assert.deepEqual(requests.map(customerText), expected);

  const python = 'import sys,json; from decline import customer_text; print(json.dumps([customer_text(x) for x in json.load(sys.stdin)]))';
  const php = String.raw`require $argv[1]; echo json_encode(array_map('Decline\\customerText', json_decode(stream_get_contents(STDIN))), JSON_THROW_ON_ERROR);`;
  const phpFile = fileURLToPath(new URL('../clients/php/decline.php', import.meta.url));
  for (const [cmd, args] of [['python3', ['-B', '-c', python]], ['php', ['-r', php, phpFile]]]) {
    const run = spawnSync(cmd, args, {
      input: JSON.stringify(requests), encoding: 'utf8',
      env: {...process.env, PYTHONPATH: fileURLToPath(new URL('../clients/python', import.meta.url))},
    });
    assert.ifError(run.error);
    assert.equal(run.status, 0, run.stderr);
    assert.deepEqual(JSON.parse(run.stdout), expected, cmd);
  }
});

test('accessors and inherited data cannot establish a checkout message', () => {
  const input = checkout('incorrect_cvc');
  Object.defineProperty(input.response.error, 'message', {get() { throw Error('private'); }});
  assert.equal(customerText(input), null);
  assert.equal(customerText(Object.create(input)), null);
  assert.equal(customerText({...input, response: {error: Object.create(input.response.error)}}), null);
});

test('malformed PHP object properties cannot hide unexpected transaction context', () => {
  const phpFile = fileURLToPath(new URL('../clients/php/decline.php', import.meta.url));
  const script = String.raw`require $argv[1];
    $input = json_decode(stream_get_contents(STDIN));
    $input->response->error = (object) (["\0status" => "succeeded"] + (array) $input->response->error);
    echo json_encode(\Decline\customerText($input), JSON_THROW_ON_ERROR);`;
  const run = spawnSync('php', ['-r', script, phpFile], {input: JSON.stringify(checkout('incorrect_cvc')), encoding: 'utf8'});
  assert.equal(run.status, 0, run.stderr);
  assert.equal(run.stdout, 'null');
});
