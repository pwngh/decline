import {competingErrorSource, fieldApplies, presentIndices, responseFields} from './responses.mjs';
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
  const resource = resourceError(binding, body);
  if (resource === null) return {error: 'invalid_input'};
  if (resource) {
    // The resource's own field conditions replace the API error conditions.
    binding = {...binding, extraWhen: undefined, inspectErrorSources: undefined};
    body = resource;
  }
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
    if (expected !== null && typeof expected === 'object') {
      // A pattern must match the whole string, anchored like the catalog's code patterns.
      return typeof value === 'string' && new RegExp(`^(?:${expected.pattern})$`, 'u').test(value);
    }
    return expected === true ? value !== undefined && value !== null : value === expected;
  });
}

// true requires a present, non-null value. A list allows its values, and null in it also allows absence.
function fieldConditions(resource, conditions = {}) {
  return Object.entries(conditions).every(([path, allowed]) => {
    const value = detectionValue(resource, path);
    return allowed === true ? value !== undefined && value !== null : allowed.includes(value ?? null);
  });
}

// Each whenObjects path must hold a non-empty object. Associative PHP decoding cannot tell {} from [].
function resourceMatch(value, rule) {
  return detectionMatch(value, rule.when) && (rule.whenObjects ?? []).every(path => {
    const object = detectionValue(value, path);
    return object !== null && typeof object === 'object' && !Array.isArray(object) &&
      Reflect.ownKeys(object).length > 0;
  });
}

function resourceTarget(body, rule) {
  if (resourceMatch(body, rule)) return body;
  if (rule.event && detectionMatch(body, rule.event.when)) {
    const resource = detectionValue(body, rule.event.path);
    if (resourceMatch(resource, rule)) return resource;
  }
}

// Copy only the declared fields, under the catalog field names they carry.
function projectResource(resource, rule) {
  const error = {};
  for (const [field, path] of Object.entries(rule.fields)) {
    if (!fieldConditions(resource, rule.fieldsWhen?.[field])) continue;
    const value = detectionValue(resource, path);
    if (value !== undefined) error[field.slice('error.'.length)] = value;
  }
  return {error};
}

// Map each input path of a recognized resource to the catalog field it can supply.
export function inspectionResourceFields(body, binding) {
  const rule = binding.inspectResource;
  const resource = rule && resourceTarget(body, rule);
  if (!resource) return;
  const prefix = resource === body ? '' : rule.event.path + '.';
  return new Map(Object.entries(rule.fields).map(([field, path]) => [prefix + path, field]));
}

// Returns undefined for another shape, null for a resource mixed with another error source, or the projection.
function resourceError(binding, input) {
  const rule = binding.inspectResource;
  if (!rule) return;
  const body = decodeBody(input, binding.format ?? 'json');
  const resource = body && resourceTarget(body, rule);
  if (!resource) return;
  if (competingErrorSource(body, binding.inspectErrorSources)) return null;
  return projectResource(resource, rule);
}

// Empty or diagnostic-only errors cannot distinguish operations. Unknown and invalid values can.
function usablePrimary(spec, body) {
  return spec.primary.some(field => {
    const value = detectionValue(body, field);
    return value !== undefined && (value !== null || !spec.nullable?.includes(field));
  });
}

function detectsOperation(input, spec) {
  if (spec.detect?.some(rule => detectionMatch(input, rule, spec))) return true;
  const resource = spec.inspectResource && resourceTarget(input, spec.inspectResource);
  if (resource && usablePrimary(spec, projectResource(resource, spec.inspectResource))) return true;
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
    return usablePrimary(spec, spec.inspectErrorSources ? {error} : error);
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
