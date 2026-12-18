import {decodeBody} from './wire.mjs';

const missing = Symbol('missing');
const transactionStatus = 'transactionResponse.responseCode';
const apiMessages = 'messages.message[].code';
const apiResult = 'messages.resultCode';

function isRecord(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function own(value, key) {
  if (isRecord(value) && Object.hasOwn(value, key)) {
    return value[key];
  }
}

function invalidInput() {
  return {error: 'invalid_input'};
}

// Gateways send null or '' for a detail they did not return.
function isBlank(value) {
  return value === null || value === '';
}

// Keep missing slots so an index always identifies the same provider item.
// An optional field is also missing when anything on its path is blank.
function valuesAt(body, field, singletonLists, optional = false) {
  const absent = (value) => value === missing || (optional && isBlank(value));
  let values = [body];
  const parts = field.split('.');
  for (const [position, part] of parts.entries()) {
    const repeated = part.endsWith('[]');
    const key = repeated ? part.slice(0, -2) : part;
    const next = [];
    for (const value of values) {
      const record = isRecord(value);
      if (absent(value) || (record && !Object.hasOwn(value, key))) {
        next.push(missing);
      } else if (!record) {
        next.push(undefined);
      } else if (!repeated) {
        next.push(value[key]);
      } else if (Array.isArray(value[key])) {
        for (const item of value[key]) {
          next.push(item);
        }
      } else if (isRecord(value[key]) && singletonLists?.includes(parts.slice(0, position + 1).join('.'))) {
        next.push(value[key]);
      } else {
        next.push(absent(value[key]) ? missing : undefined);
      }
    }
    values = next;
  }
  return optional ? values.map((value) => absent(value) ? missing : value) : values;
}

function orderValues(order, field, strict = false) {
  if (field === 'status') {
    return valuesAt(order, field);
  }
  const path = field.replace('payment.', '');
  // Every field below status is optional, so inspection skips a blank section.
  const has = (record, key) => Object.hasOwn(record, key) && !(strict && isBlank(record[key]));
  const units = own(order, 'purchase_units');
  if (!Array.isArray(units)) {
    return strict && has(order, 'purchase_units') ? undefined : [];
  }

  const values = [];
  for (const unit of units) {
    if (strict && isBlank(unit)) {
      continue;
    }
    if (!isRecord(unit)) {
      return strict ? undefined : [undefined];
    }
    if (!has(unit, 'payments')) {
      continue;
    }
    const payments = unit.payments;
    if (!isRecord(payments)) {
      return strict ? undefined : [undefined];
    }

    for (const kind of ['authorizations', 'captures']) {
      if (!has(payments, kind)) {
        continue;
      }
      const group = payments[kind];
      if (!Array.isArray(group)) {
        return strict ? undefined : [undefined];
      }
      for (const payment of group) {
        values.push(...valuesAt(payment, path, undefined, strict));
      }
    }
  }
  return values;
}

function requestResult(body) {
  return own(own(body, 'messages'), 'resultCode');
}

function transactionFields(body) {
  const result = requestResult(body);
  const code = own(own(body, 'transactionResponse'), 'responseCode');
  if (code === '1' && result !== 'Ok') {
    return result === 'Error' ? [apiMessages, apiResult] : [];
  }
  if (result === 'Error') {
    return [transactionStatus, apiMessages, apiResult];
  }
  return [transactionStatus];
}

function bankFields(body) {
  switch (own(body, 'responseStatus')) {
    case 'DENIED':
      return ['responseCode', 'responseStatus'];
    case 'SUCCESS':
      return ['transactionState', 'responseStatus'];
    default:
      return ['responseStatus', 'transactionState'];
  }
}

const handlers = {
  'authorizeNet.transaction': {
    select: transactionFields,
    normalize(field, value, body) {
      const approved = field === transactionStatus && value === '1';
      if (approved && requestResult(body) !== 'Ok') {
        return undefined;
      }
      return value;
    },
  },
  'authorizeNet.getTransactionDetails': {
    prepare(body) {
      if (Object.hasOwn(body, 'messages') && requestResult(body) !== 'Ok') {
        return undefined;
      }
      return body;
    },
  },
  'affiniPay.charge': {
    select(body) {
      if (own(body, 'status') === 'FAILED') {
        return ['failure_code', 'status'];
      }
      return ['status', 'messages[].code', 'failure_code'];
    },
  },
  'braintree.transaction': {
    prepare: (body) =>
        Object.hasOwn(body, 'transaction') ? body.transaction : body,
  },
  'checkout.payment': {
    normalize(field, value) {
      // Numeric response codes are usable only if all five digits survived.
      if (field === 'response_code' && Number.isInteger(value) &&
          value >= 10000 && value <= 99999) {
        return String(value);
      }
      return value;
    },
  },
  'jpmorgan.payment': {select: bankFields},
  'nuvei.sale': {
    prepare(body) {
      if (Object.hasOwn(body, 'transactionType') &&
          body.transactionType !== 'Sale') {
        return undefined;
      }
      return body;
    },
  },
  'paypal.order': {read: orderValues},
  'stax.transaction': {
    select(body) {
      return own(body, 'message') === 'terminalservice.waiting' ?
          ['status', 'message'] : ['status', 'success'];
    },
    normalize(field, value) {
      if (field === 'success') {
        return typeof value === 'boolean' ? String(value) : undefined;
      }
      return value;
    },
  },
  'usaEpay.transaction': {
    normalize(field, value) {
      const errorCode = field === 'errorcode' || field === 'error_code';
      return errorCode && Number.isSafeInteger(value) ? String(value) : value;
    },
  },
};

function validOptions(options) {
  if (!isRecord(options)) {
    return false;
  }
  const keys = Reflect.ownKeys(options);
  if (keys.some((key) => key !== 'field' && key !== 'index')) {
    return false;
  }
  if (Object.hasOwn(options, 'index')) {
    return Number.isSafeInteger(options.index) && options.index >= 0;
  }
  return true;
}

function memberAt(body, path) {
  return path.split('.').reduce(own, body);
}

// A transaction status and AVS result must come from the same response. Read
// each bound property once, without invoking getters or visiting payment data.
function transactionSnapshot(body, binding) {
  const tree = Object.create(null);
  for (const field of [...binding.primary, ...(binding.extra ?? []), ...binding.requestEnvelope.fields]) {
    let branch = tree;
    for (const part of field.split('.')) {
      branch = branch[part] ??= Object.create(null);
    }
  }
  return projectFields(body, tree);
}

function dataValue(descriptor) {
  if (!descriptor) return undefined;
  if (!Object.hasOwn(descriptor, 'value')) throw new TypeError('Expected a data property');
  return descriptor.value;
}

function projectFields(record, tree) {
  if (!isRecord(record)) return record;
  const result = Object.create(null);
  for (const [part, branches] of Object.entries(tree)) {
    const repeated = part.endsWith('[]');
    const key = repeated ? part.slice(0, -2) : part;
    const descriptor = Object.getOwnPropertyDescriptor(record, key);
    if (!descriptor) continue;
    const value = dataValue(descriptor);
    if (repeated && Array.isArray(value)) {
      const items = [];
      const length = dataValue(Object.getOwnPropertyDescriptor(value, 'length'));
      for (let index = 0; index < length; index++) {
        items.push(projectFields(dataValue(Object.getOwnPropertyDescriptor(value, index)), branches));
      }
      result[key] = items;
    } else {
      result[key] = projectFields(value, branches);
    }
  }
  return result;
}

function unwrapInspection(body, wrappers, snapshot) {
  const wrapper = Object.keys(wrappers).find(key => Object.hasOwn(body, key));
  if (!wrapper) return snapshot ? snapshot(body) : body;
  const rule = wrappers[wrapper];
  if (!rule || Reflect.ownKeys(body).length !== 1) return;
  const nested = snapshot ? dataValue(Object.getOwnPropertyDescriptor(body, wrapper)) : body[wrapper];
  if (!isRecord(nested) || Object.keys(wrappers).some(key => Object.hasOwn(nested, key))) return;
  const value = snapshot ? snapshot(nested) : nested;
  if (rule !== true && !Object.entries(rule).every(([field, expected]) =>
    memberAt(value, field) === expected)) return;
  return value;
}

// Inspect only decoded data properties along the paths named in the manifest.
function dataAt(body, path, absent) {
  for (const key of path.split('.')) {
    if (!isRecord(body)) return;
    const descriptor = Object.getOwnPropertyDescriptor(body, key);
    if (!descriptor) return absent;
    if (!Object.hasOwn(descriptor, 'value')) return;
    body = descriptor.value;
  }
  return body;
}

// A null alternative also allows an absent property. Never coerce a number to a boolean.
export function fieldApplies(body, binding, field) {
  if (!binding.extraWhen || !binding.extra.includes(field)) return true;
  if (!Object.entries(binding.extraWhen).every(([path, allowed]) =>
    allowed.includes(dataAt(body, path, null)))) return false;
  if (field.startsWith('processing.')) {
    const processing = dataAt(body, 'processing');
    if (isBlank(processing) || (Array.isArray(processing) && !processing.length)) return false;
  }
  return true;
}

// An event and a direct charge must never supply competing outcomes.
export function inspectionEventPath(body, binding) {
  const rule = binding.inspectEvent;
  if (!rule || !isRecord(body)) return;
  const kind = dataAt(body, 'type');
  const data = dataAt(body, 'data');
  const matched = Object.entries(rule.data).every(([key, value]) => dataAt(data, key) === value);
  if (typeof kind !== 'string' || !kind.includes('.')) {
    // A charge may carry unrelated metadata in data. A nested failed charge needs its event type.
    return matched ? null : undefined;
  }

  const fields = [...binding.primary, ...(binding.extra ?? [])];
  if (fields.some(field => Object.hasOwn(body, field.split(/[.\[]/, 1)[0]))) return null;
  if (kind !== rule.type) return;
  return matched ? 'data' : null;
}

function ownErrorSource(body, sources) {
  const kind = dataAt(body, 'object');
  return typeof kind === 'string' && Object.hasOwn(sources, kind) ? sources[kind] : undefined;
}

// Another source's marker or tag means the body mixes two error sources.
function otherErrorSource(body, sources, source) {
  return Object.values(sources).some(other => other !== source &&
    (dataAt(body, other.marker) !== undefined ||
     Object.entries(other.when ?? {}).some(([path, value]) => dataAt(body, path) === value)));
}

export function inspectionErrorPath(body, sources) {
  if (!sources || !isRecord(body)) return;
  const source = ownErrorSource(body, sources);
  const apiError = Object.hasOwn(body, 'error');
  if (apiError && Object.hasOwn(body, 'object')) return null;
  if (!apiError && !source) return;
  if (otherErrorSource(body, sources, source)) return null;
  if (source && Object.entries(source.when ?? {}).every(([path, expected]) => dataAt(body, path) === expected)) {
    return source.path;
  }
}

// The top level of a body read as a resource must not also carry an API error or another error source.
export function competingErrorSource(body, sources = {}) {
  return Object.hasOwn(body, 'error') || otherErrorSource(body, sources, ownErrorSource(body, sources));
}

function projectedError(body, sources) {
  const path = inspectionErrorPath(body, sources);
  if (path === null) return;
  if (path === undefined) return body;
  const error = dataAt(body, path);
  if (error == null || (Array.isArray(error) && !error.length)) return {};
  if (isRecord(error)) return {error};
}

// A direct API error, a stored Item error and an Item webhook must never supply competing codes.
export function inspectionNestedPath(body, binding) {
  if (!binding.inspectNestedErrors || !isRecord(body)) return;
  const sources = binding.inspectNestedErrors.filter(({path, when}) => when ?
      Object.entries(when).every(([key, expected]) => dataAt(body, key) === expected) :
      Object.hasOwn(body, path.split('.', 1)[0]));
  const direct = binding.primary.some(field => Object.hasOwn(body, field.split(/[.\[]/, 1)[0]));
  if (sources.length + direct > 1) return null;
  return sources[0]?.path;
}

function nestedError(body, binding) {
  const path = inspectionNestedPath(body, binding);
  if (path === null) return;
  if (path === undefined) return body;
  const keys = path.split('.');
  const leaf = keys.pop();
  const parent = keys.length ? dataAt(body, keys.join('.')) : body;
  // The PHP client reads an empty list as an empty object. Match it.
  if (Array.isArray(parent) && !parent.length) return {};
  if (!isRecord(parent)) return;
  const error = Object.getOwnPropertyDescriptor(parent, leaf)?.value;
  if (error == null || (Array.isArray(error) && !error.length)) return {};
  if (isRecord(error)) return error;
}

function responseBody(input, binding, prepare, inspecting, snapshot) {
  let body = decodeBody(input, binding.format ?? 'json');
  if (!isRecord(body)) {
    return undefined;
  }

  // A code shared by several event families is read only from the declared family.
  if (binding.require &&
      !Object.entries(binding.require).every(([path, expected]) => dataAt(body, path) === expected)) {
    return undefined;
  }
  if (inspecting && binding.inspectNestedErrors) {
    return nestedError(body, binding);
  }
  if (inspecting && binding.inspectErrorSources) {
    return projectedError(body, binding.inspectErrorSources);
  }
  if (inspecting && binding.inspectEvent) {
    const path = inspectionEventPath(body, binding);
    if (path === null) return;
    if (path) body = dataAt(body, path);
  }
  const {wrapper} = binding;
  if (inspecting && binding.inspectWrappers) {
    try {
      body = unwrapInspection(body, binding.inspectWrappers, snapshot);
    } catch {
      return;
    }
    if (!body) return;
  } else if (wrapper && Object.hasOwn(body, wrapper)) {
    if (Reflect.ownKeys(body).length !== 1 || !isRecord(body[wrapper])) {
      return undefined;
    }
    body = body[wrapper];
  }
  const envelope = inspecting && binding.requestEnvelope;
  if (envelope?.useRequestOutcome) {
    const root = envelope.status.split('.')[0];
    const status = memberAt(body, envelope.status);
    if (Object.hasOwn(body, root) && status !== envelope.ok && status !== envelope.error) return;
    return body;
  }
  return prepare ? prepare(body) : body;
}

function multipleMatches(field, indices) {
  const result = {error: 'multiple_matches', field, count: indices.length};
  if (indices.some((sourceIndex, index) => sourceIndex !== index)) {
    result.indices = indices;
  }
  return result;
}

// Both the single-result helper and inspection read the same prepared response.
export function responseFields(name, binding, input, inspecting = false) {
  const {prepare, select, read, normalize} = handlers[name] ?? {};
  const snapshot = inspecting && name === 'authorizeNet.transaction' && typeof input !== 'string' ?
      body => transactionSnapshot(body, binding) : undefined;
  const body = responseBody(input, binding, prepare, inspecting, snapshot);
  if (!isRecord(body)) return;

  const envelope = inspecting && binding.requestEnvelope;
  const failedRequest = envelope && memberAt(body, envelope.status) === envelope.error;
  return {
    permitsPrimary(field, code) {
      return !failedRequest || field !== envelope.fields[0] || code.startsWith(envelope.errorPrefix);
    },
    priority() {
      if (failedRequest && envelope.useRequestOutcome) return envelope.fields;
      const fields = select ? select(body) : binding.primary;
      if (inspecting && name === 'braintree.transaction' &&
          ['gatewayRejectionReason', 'processorSettlementResponseCode', 'processorResponseType']
              .every(key => [undefined, null, ''].includes(own(body, key)))) {
        return [...fields, 'processorResponseCode'];
      }
      return fields;
    },
    values(field, strict = false) {
      if (!fieldApplies(body, binding, field)) return [];
      // A field that can decide the outcome stays visible when it is blank.
      const optional = strict && !binding.primary.includes(field) && !(failedRequest && envelope.fields.includes(field));
      if (binding.extraWhen && binding.extra.includes(field)) {
        const value = dataAt(body, field, missing);
        return [optional && isBlank(value) ? missing : value];
      }
      return read ? read(body, field, strict) :
          valuesAt(body, field, strict ? binding.singletonLists : undefined, optional);
    },
    code: (field, value) => normalize ? normalize(field, value, body) : value,
  };
}

export function presentIndices(values) {
  const indices = [];
  for (const [index, value] of values.entries()) {
    if (value !== missing) indices.push(index);
  }
  return indices;
}

function operation(lookup, name, binding) {
  const {processor, api, primary, extra = []} = binding;
  const {knownOnly = [], nullable = []} = binding;
  const allowedFields = new Set([...primary, ...extra]);

  return (input, options = {}) => {
    if (!validOptions(options)) {
      return invalidInput();
    }
    const explicit = Object.hasOwn(options, 'field');
    const selected = explicit ? options.field : undefined;
    const scoped = binding.extraWhen && extra.includes(selected);
    const response = responseFields(name, binding, input, scoped);
    if (!response) {
      return invalidInput();
    }

    const indexed = Object.hasOwn(options, 'index');
    const fields = explicit ? [selected] : response.priority();
    for (const field of fields) {
      if (!allowedFields.has(field)) {
        return invalidInput();
      }
      const values = response.values(field);
      const indices = presentIndices(values);
      if (indices.length === 0) {
        continue;
      }
      if (indices.length > 1 && !indexed) {
        return multipleMatches(field, indices);
      }
      const value = values[indexed ? options.index : indices[0]];
      if (!explicit && value === null && nullable.includes(field)) {
        continue;
      }
      const code = response.code(field, value);
      const result = lookup({processor, api, field, code});
      // A free-text field may contain the merchant's own message.
      if (knownOnly.includes(field) && !result.sources) {
        continue;
      }
      return result;
    }
    return invalidInput();
  };
}

function statusLookup(lookup, binding) {
  const {processor, api, primary: [field]} = binding;
  return (input) => {
    const keys = isRecord(input) ? Reflect.ownKeys(input) : [];
    const codeOnly = keys.length === 1 && keys[0] === 'code';
    const code = codeOnly ? input.code : undefined;
    return lookup({processor, api, field, code});
  };
}

export function responseHelpers(lookup, bindings) {
  const helpers = {};
  for (const [name, binding] of Object.entries(bindings)) {
    const [provider, method] = name.split('.');
    helpers[provider] ??= {};
    if (name === 'authorizeNet.status') {
      helpers[provider][method] = statusLookup(lookup, binding);
    } else {
      helpers[provider][method] = operation(lookup, name, binding);
    }
  }
  return helpers;
}
