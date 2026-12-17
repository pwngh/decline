import {fieldApplies, presentIndices, responseFields} from './responses.mjs';
import {decodeBody, readRequest, unreadable} from './wire.mjs';

function readSignals(name, binding, response, field, values, lookup) {
  const indexed = field.includes('[]') || (name === 'paypal.order' && field !== 'status');
  const signals = [];
  for (const index of presentIndices(values)) {
    const value = values[index];
    if (value === null && binding.nullable?.includes(field)) continue;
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
  const explicit = Object.hasOwn(input, 'operation');
  const fallback = candidates.find(([, spec]) => spec.defaultOperation)?.[0].split('.')[1];
  if (operations.length > 1 && !explicit) {
    if (fallback === undefined) return {error: 'operation_required', operations};
    // A tagged webhook must not fall through to the default API error reader.
    input.response = decodeBody(input.response, 'json');
    if (candidates.some(([, spec]) =>
      !spec.defaultOperation && spec.require && detectionMatch(input.response, spec.require))) {
      return {error: 'operation_required', operations};
    }
  }
  const operation = explicit ? input.operation : fallback ?? operations[0];
  const candidate = candidates[operations.indexOf(operation)];
  if (!candidate) return {error: 'invalid_input'};

  const [name, binding] = candidate;
  try {
    return inspectFields(name, binding, input.response, lookup, processor, operation);
  } catch {
    // An unreadable native response property must not expose its exception.
    return {error: 'invalid_input'};
  }
}

function inspectFields(name, binding, body, lookup, processor, operation) {
  const response = responseFields(name, binding, body, true);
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
      const refusal = detailRule?.refusal;
      if (refusal) {
        // PayPal completes an order even when it refuses a payment. The order status is then no outcome.
        const refused = response.values(refusal.field, true)?.some(status => refusal.codes.includes(status));
        if (refused) primary = null;
        else detailRule = null;
      }
    }
    for (const item of items) signals.push(item);
  }
  primary = detailPrimary(detailRule, primary, signals);
  return {processor, api: binding.api, operation, primary, signals};
}

export const maxBatchItems = 1000;

const blockedKeys = new Set(['__proto__', 'constructor', 'prototype']);
const invalid = {error: 'invalid_input'};

// Take an own-data snapshot before handing an object to existing response adapters.
function snapshot(value, depth = 0) {
  if (depth > 128) throw new TypeError('Response nesting limit exceeded');
  if (value === null || typeof value !== 'object') {
    if (typeof value === 'function') throw new TypeError('Expected data');
    return value;
  }
  if (Object.getPrototypeOf(value) === URLSearchParams.prototype) {
    // Invoke the native method directly, bypassing any custom instance methods.
    return URLSearchParams.prototype.toString.call(value);
  }
  const result = Array.isArray(value) ? [] : Object.create(null);
  for (const key of Reflect.ownKeys(value)) {
    const descriptor = Object.getOwnPropertyDescriptor(value, key);
    if (blockedKeys.has(key) || !descriptor || !Object.hasOwn(descriptor, 'value')) {
      throw new TypeError('Expected an own data property');
    }
    if (key === 'length' && Array.isArray(result)) {
      result.length = descriptor.value;
    } else {
      Object.defineProperty(result, key, {
        value: snapshot(descriptor.value, depth + 1), enumerable: descriptor.enumerable,
        configurable: true, writable: true,
      });
    }
  }
  return result;
}

export function inspectBatchResponse(bindings, lookup, items) {
  let length;
  try {
    if (!Array.isArray(items)) return {...invalid};
    length = Object.getOwnPropertyDescriptor(items, 'length')?.value;
    if (!Number.isSafeInteger(length) || length > maxBatchItems ||
        Reflect.ownKeys(items).some(key => blockedKeys.has(key))) return {...invalid};
  } catch {
    return {...invalid};
  }
  return Array.from({length}, (_, index) => {
    let item;
    try {
      const slot = Object.getOwnPropertyDescriptor(items, index);
      if (slot && !Object.hasOwn(slot, 'value')) return {...invalid};
      item = snapshot(slot?.value);
    } catch {
      return {...invalid};
    }
    return inspectResponse(bindings, lookup, item);
  });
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

function detectionMatch(input, conditions, binding) {
  return Object.entries(conditions).every(([path, expected]) => {
    if (binding && !fieldApplies(input, binding, path)) return false;
    const value = detectionValue(input, path);
    return expected === true ? value !== undefined && value !== null : value === expected;
  });
}

function detectsOperation(input, spec) {
  if (spec.detect?.some(rule => detectionMatch(input, rule, spec))) return true;
  const wrappers = spec.inspectWrappers ?? (spec.wrapper ? {[spec.wrapper]: true} : {});
  for (const [name, rule] of Object.entries(wrappers)) {
    const wrapped = detectionValue(input, name);
    if (rule && readRequest(wrapped) && (rule === true || detectionMatch(wrapped, rule))) return true;
  }
  if (spec.inspectEvent) {
    const {type, data} = spec.inspectEvent;
    if (detectionValue(input, 'type') === type && detectionMatch(detectionValue(input, 'data'), data)) return true;
  }
  return [...Object.values(spec.inspectErrorSources ?? {}), ...(spec.inspectNestedErrors ?? [])].some(source => {
    const error = readRequest(detectionValue(input, source.path));
    if (!error || !detectionMatch(input, source.when ?? {})) return false;
    // Empty or diagnostic-only errors cannot distinguish operations. Unknown and invalid values can.
    const body = spec.inspectErrorSources ? {error} : error;
    return spec.primary.some(field => {
      const value = detectionValue(body, field);
      return value !== undefined && (value !== null || !spec.nullable?.includes(field));
    });
  });
}

export function detectOperationAndInspect(bindings, inspect, input) {
  try {
    if (input === null || typeof input !== 'object' || Array.isArray(input) ||
        Object.getPrototypeOf(input) === URLSearchParams.prototype) {
      return {error: 'unrecognized_operation'};
    }
    input = snapshot(input);
  } catch {
    return {...invalid};
  }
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
