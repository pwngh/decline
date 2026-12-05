import {presentIndices, responseFields} from './responses.mjs';

function readSignals(name, binding, response, field, lookup) {
  const values = response.values(field, true);
  if (!values) return;
  const indexed = field.includes('[]') || (name === 'paypal.order' && field !== 'status');
  const signals = [];
  for (const index of presentIndices(values)) {
    const value = values[index];
    if (value === null && binding.nullable?.includes(field)) continue;
    if (value === '' && binding.ignoreEmptyString?.includes(field)) continue;
    const code = binding.integerFields?.includes(field) && Number.isSafeInteger(value) ?
        String(value) : response.code(field, value);
    const result = lookup({
      processor: binding.processor, api: binding.api, field, code,
    });
    if (binding.knownOnly?.includes(field) && !result.sources) continue;
    signals.push(indexed ? {field, index, result} : {field, result});
  }
  return signals;
}

export function inspectResponse(bindings, lookup, input) {
  if (!input || typeof input !== 'object' || Array.isArray(input) ||
      !Object.hasOwn(input, 'processor') || !Object.hasOwn(input, 'response') ||
      Reflect.ownKeys(input).some(key => !['processor', 'operation', 'response'].includes(key))) {
    return {error: 'invalid_input'};
  }
  const {processor} = input;
  const candidates = Object.entries(bindings).filter(([name, spec]) =>
    spec.processor === processor && name !== 'authorizeNet.status');
  const operations = candidates.map(([name]) => name.split('.')[1]);
  if (operations.length > 1 && !Object.hasOwn(input, 'operation')) {
    return {error: 'operation_required', operations};
  }
  const operation = Object.hasOwn(input, 'operation') ? input.operation : operations[0];
  const candidate = candidates[operations.indexOf(operation)];
  if (!candidate) return {error: 'invalid_input'};

  const [name, binding] = candidate;
  const response = responseFields(name, binding, input.response, true);
  if (!response) return {error: 'invalid_input'};
  const priority = response.priority();
  const fields = new Set([...priority, ...binding.primary, ...(binding.extra ?? []),
    ...(binding.requestEnvelope?.fields ?? [])]);
  const signals = [];
  let primary = null;
  for (const field of fields) {
    const items = readSignals(name, binding, response, field, lookup);
    if (!items) return {error: 'invalid_input'};
    if (!signals.length && priority.includes(field) && items.length === 1 && items[0].result.sources &&
        response.permitsPrimary(field, items[0].result.code)) {
      primary = items[0].result;
    }
    for (const item of items) signals.push(item);
  }
  return {processor, api: binding.api, operation, primary, signals};
}
