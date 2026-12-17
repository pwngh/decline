import {decide, lookup} from '@pwngh/decline';

// Synthetic values that pass their fields' grammar but have no catalog entry.
export const unlisted = {
  processor: 'authorize.net', api: 'webhook-fraud-held', field: 'payload.responseCode', code: '4242424242424242',
};
export const payload = {
  processor: 'stripe', response: {error: {decline_code: 'lost_card', code: 'tok_private_test'}},
};
const {dataVersion} = lookup(unlisted);
export const unknown = {reason: 'unknown', dataVersion};
const match = lookup({processor: 'stripe', api: 'v1', field: 'error.decline_code', code: 'lost_card'});
export const report = {
  processor: 'stripe', api: 'v1', operation: 'error', primary: match,
  signals: [{field: 'error.decline_code', result: match}, {field: 'error.code', result: unknown}],
};
export const detected = {...report, detectedOperation: 'stripe.error'};
// Every transport returns the offline decision around the redacted report.
export const decision = {...decide(payload), report};

// Keep expected signal order and unknown-code redaction independent of inspect().
function adviceCase(operation, processor, api, response, codes) {
  const name = operation.split('.')[1];
  const signals = codes.map(([field, code, expected]) => ({
    field, result: expected ?? lookup({processor, api, field, code}),
  }));
  const report = {processor, api, operation: name, primary: signals[0].result, signals};
  const [field, code] = codes.at(-1);
  const input = {processor, operation: name, response};
  return {
    input,
    decision: {...decide(input), report},
    query: {processor, api, field, code},
    answer: signals.at(-1).result,
    report,
    detected: {...report, detectedOperation: operation},
  };
}

export const advice = [
  adviceCase('stripe.error', 'stripe', 'v1',
    {error: {type: 'card_error', advice_code: 'do_not_try_again', message: 'private-inspection-fixture'}},
    [['error.type', 'card_error'], ['error.advice_code', 'do_not_try_again']]),
  adviceCase('checkout.payment', 'checkout.com', 'payments-201',
    {approved: false, status: 'Declined', response_code: '20051',
      processing: {recommendation_code: '03', partner_merchant_advice_code: '21'}},
    [['response_code', '20051'], ['status', 'Declined'], ['processing.recommendation_code', '03'],
      ['processing.partner_merchant_advice_code', '21']]),
];

const privateAdvice = adviceCase('stripe.error', 'stripe', 'v1',
  {error: {type: 'card_error', advice_code: 'tok_private_test'}},
  [['error.type', 'card_error'], ['error.advice_code', 'tok_private_test', unknown]]);

export const adviceReports = [...advice, privateAdvice];
