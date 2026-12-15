import {lookup} from '@pwngh/decline';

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
