import {presentIndices, responseFields} from './responses.mjs';
import {readRequest, unreadable} from './wire.mjs';

function readSignals(name, binding, response, field, values, lookup) {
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

export function inspectResponse(bindings, lookup, request) {
  const input = readRequest(request);
  if (!input ||
      !Object.hasOwn(input, 'processor') || !Object.hasOwn(input, 'response') ||
      Reflect.ownKeys(input).some(key => !['processor', 'operation', 'response'].includes(key) || input[key] === unreadable)) {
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
  let detailRule;
  for (const field of fields) {
    const values = response.values(field, true);
    if (!values) return {error: 'invalid_input'};
    const items = readSignals(name, binding, response, field, values, lookup);
    if (field === detailRule?.field && items.length !== values.length) detailRule = null;
    if (!signals.length && priority.includes(field) && items.length === 1 && items[0].result.sources &&
        response.permitsPrimary(field, items[0].result.code)) {
      primary = items[0].result;
      detailRule = primaryRule(binding, primary);
    }
    for (const item of items) signals.push(item);
  }
  primary = detailPrimary(detailRule, primary, signals);
  return {processor, api: binding.api, operation, primary, signals};
}

export function inspectBatchResponse(bindings, lookup, items) {
  let slots;
  try {
    if (!Array.isArray(items)) return {error: 'invalid_input'};
    slots = Object.getOwnPropertyDescriptors(items);
  } catch {
    return {error: 'invalid_input'};
  }
  return Array.from({length: slots.length.value}, (_, index) =>
    inspectResponse(bindings, lookup, slots[index]?.value));
}

function detectionValue(input, path) {
  try {
    for (const key of path.split('.')) {
      if (input === null || typeof input !== 'object') return undefined;
      input = Object.getOwnPropertyDescriptor(input, key)?.value;
    }
    return input;
  } catch {
    return undefined;
  }
}

function detectionMatch(input, conditions) {
  return Object.entries(conditions).every(([path, expected]) => {
    const value = detectionValue(input, path);
    return expected === true ? value !== undefined && value !== null : value === expected;
  });
}

function detectsOperation(input, spec) {
  if (spec.detect?.some(rule => detectionMatch(input, rule))) return true;
  const wrappers = spec.inspectWrappers ?? (spec.wrapper ? {[spec.wrapper]: true} : {});
  for (const [name, rule] of Object.entries(wrappers)) {
    const wrapped = detectionValue(input, name);
    if (rule && readRequest(wrapped) && (rule === true || detectionMatch(wrapped, rule))) return true;
  }
  if (spec.inspectEvent) {
    const {type, data} = spec.inspectEvent;
    if (detectionValue(input, 'type') === type && detectionMatch(detectionValue(input, 'data'), data)) return true;
  }
  return Object.values(spec.inspectErrorSources ?? {}).some(source =>
    readRequest(detectionValue(input, source.path)) &&
    detectionMatch(input, source.when ?? {}));
}

export function detectOperationAndInspect(bindings, inspect, input) {
  if (!readRequest(input)) return {error: 'unrecognized_operation'};
  const candidates = Object.keys(bindings)
    .filter(name => name !== 'authorizeNet.status' && detectsOperation(input, bindings[name]))
    .sort();
  if (candidates.length === 0) return {error: 'unrecognized_operation'};
  if (candidates.length > 1) return {error: 'ambiguous_operation', candidates};
  const [name] = candidates;
  const {processor} = bindings[name];
  return {...inspect({processor, operation: name.split('.')[1], response: input}), detectedOperation: name};
}

function primaryRule(binding, primary) {
  const rule = binding.detailPrimary;
  if (rule?.whenField === primary.field && rule.whenCodes.includes(primary.code)) return rule;
  const stages = binding.stageDetails?.[primary.field];
  if (stages && Object.hasOwn(stages, primary.code)) return stages[primary.code];
}

function detailPrimary(rule, primary, signals) {
  if (!rule) return primary;
  let detail = null;
  for (const {field, result} of signals) {
    if (field === rule.unless?.field && result.code === rule.unless.code) return primary;
    if (field !== rule.field) continue;
    if (!result.sources || (rule.codePrefix && !result.code.startsWith(rule.codePrefix))) return primary;
    if (rule.conflictingReasons?.includes(result.reason)) return primary;
    if (rule.genericReasons?.includes(result.reason)) continue;
    if (detail && detail.code !== result.code) return primary;
    detail = result;
  }
  return detail ?? primary;
}
