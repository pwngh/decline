import policy from '../customer-text.json' with {type: 'json'};

const requestKeys = new Set(['processor', 'operation', 'response']);
const fields = ['decline_code', 'code', 'type'];
const errorKeys = new Set([...fields, ...policy.diagnosticFields]);

function recordWithKeys(value, allowed) {
  return value !== null && typeof value === 'object' && !Array.isArray(value) &&
      Reflect.ownKeys(value).every(key => allowed.has(key));
}

// The host supplies parsed data properties. Never invoke getters on an error.
function dataField(record, key) {
  return Object.getOwnPropertyDescriptor(record, key)?.value;
}

export function customerTextFor(inspect, input) {
  if (!recordWithKeys(input, requestKeys) || dataField(input, 'processor') !== 'stripe' ||
      (Object.hasOwn(input, 'operation') && dataField(input, 'operation') !== 'error')) {
    return null;
  }

  const body = dataField(input, 'response');
  if (!recordWithKeys(body, new Set(['error']))) return null;
  const error = dataField(body, 'error');
  if (!recordWithKeys(error, errorKeys)) return null;

  for (const key of policy.diagnosticFields) {
    if (!Object.hasOwn(error, key)) continue;
    const value = dataField(error, key);
    if (value !== null && typeof value !== 'string') return null;
  }

  const codes = {};
  for (const key of fields) {
    const value = dataField(error, key);
    if (typeof value !== 'string') return null;
    codes[key] = value;
  }
  if (codes.type !== 'card_error' || (codes.code !== 'card_declined' && codes.code !== codes.decline_code)) {
    return null;
  }
  const {primary, signals} = inspect({processor: 'stripe', response: {error: codes}});
  if (primary?.field !== 'error.decline_code' || signals.length !== 3 ||
      !signals.every(signal => signal.result.sources?.length) || !Object.hasOwn(policy.declines, primary.code)) {
    return null;
  }
  return policy.messages[policy.declines[primary.code]];
}
