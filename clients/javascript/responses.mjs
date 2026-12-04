import bindings from "../operations.json" with { type: "json" };
import { decodeBody } from "./wire.mjs";

const missing = Symbol("missing");
const invalid = () => ({ error: "invalid_input" });
const record = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
const own = (value, key) => (record(value) && Object.hasOwn(value, key) ? value[key] : undefined);

// A repeated field selects an item in provider order. Preserve missing slots so
// selecting an index cannot accidentally read the next payment's code.
function valuesAt(body, field) {
  let values = [body];
  for (const part of field.split(".")) {
    const many = part.endsWith("[]");
    const key = many ? part.slice(0, -2) : part;
    const next = [];
    for (const value of values) {
      if (value === missing || (record(value) && !Object.hasOwn(value, key))) {
        next.push(missing);
      } else if (!record(value)) {
        next.push(undefined);
      } else if (many) {
        if (Array.isArray(value[key])) {
          for (const item of value[key]) {
            next.push(item);
          }
        } else {
          next.push(undefined);
        }
      } else {
        next.push(value[key]);
      }
    }
    values = next;
  }
  return values;
}

function orderValues(order, field) {
  if (field === "status") {
    return valuesAt(order, field);
  }
  const units = own(order, "purchase_units");
  if (!Array.isArray(units)) {
    return [];
  }
  const values = [];
  for (const unit of units) {
    if (!record(unit)) {
      return [undefined];
    }
    if (!Object.hasOwn(unit, "payments")) {
      continue;
    }
    if (!record(unit.payments)) {
      return [undefined];
    }
    for (const kind of ["authorizations", "captures"]) {
      if (!Object.hasOwn(unit.payments, kind)) {
        continue;
      }
      if (!Array.isArray(unit.payments[kind])) {
        return [undefined];
      }
      for (const payment of unit.payments[kind]) {
        values.push(...valuesAt(payment, field));
      }
    }
  }
  return values;
}

// Checkout.com publishes the same approval as "10000" in its schema examples
// and as 10000 in its operation example. Shorter numerals lose field width.
function checkoutCode(field, value) {
  if (field === "response_code" && Number.isInteger(value) && value >= 10000 && value <= 99999) {
    return String(value);
  }
  return value;
}

function usaEpayCode(field, value) {
  if ((field === "errorcode" || field === "error_code") && Number.isSafeInteger(value)) {
    return String(value);
  }
  return value;
}

export function responseHelpers(lookup) {
  function operation(binding, { prepare, select, read = valuesAt, normalize } = {}) {
    const {
      processor,
      api,
      primary,
      extra = [],
      format = "json",
      knownOnly = [],
      nullable = [],
    } = binding;
    const fields = new Set([...primary, ...extra]);
    return (input, options = {}) => {
      if (
        !record(options) ||
        Reflect.ownKeys(options).some((k) => k !== "field" && k !== "index")
      ) {
        return invalid();
      }
      const indexed = Object.hasOwn(options, "index");
      if (indexed && (!Number.isSafeInteger(options.index) || options.index < 0)) {
        return invalid();
      }
      let body = decodeBody(input, format);
      if (!record(body)) {
        return invalid();
      }
      if (binding.wrapper && Object.hasOwn(body, binding.wrapper)) {
        if (Reflect.ownKeys(body).length !== 1 || !record(body[binding.wrapper])) {
          return invalid();
        }
        body = body[binding.wrapper];
      }
      if (prepare) {
        body = prepare(body);
      }
      if (!record(body)) {
        return invalid();
      }
      const explicit = Object.hasOwn(options, "field");
      const candidates = explicit ? [options.field] : select ? select(body) : primary;
      for (const field of candidates) {
        if (!fields.has(field)) {
          return invalid();
        }
        const values = read(body, field);
        const indices = [];
        for (let i = 0; i < values.length; i++) {
          if (values[i] !== missing) {
            indices.push(i);
          }
        }
        if (!indices.length) {
          continue;
        }
        if (indices.length > 1 && !indexed) {
          const result = { error: "multiple_matches", field, count: indices.length };
          if (indices.some((sourceIndex, i) => sourceIndex !== i)) {
            result.indices = indices;
          }
          return result;
        }
        const value = values[indexed ? options.index : indices[0]];
        if (!explicit && value === null && nullable.includes(field)) {
          continue;
        }
        const code = normalize ? normalize(field, value, body) : value;
        const result = lookup({ processor, api, field, code });
        // Some gateway fields can contain arbitrary merchant-supplied prose.
        if (knownOnly.includes(field) && !result.sources) {
          continue;
        }
        return result;
      }
      return invalid();
    };
  }

  const status = "transactionResponse.responseCode";
  const apiMessages = "messages.message[].code";
  const apiResult = "messages.resultCode";
  function requestResult(body) {
    return own(own(body, "messages"), "resultCode");
  }
  function transactionFields(body) {
    const result = requestResult(body);
    if (own(own(body, "transactionResponse"), "responseCode") === "1" && result !== "Ok") {
      return result === "Error" ? [apiMessages, apiResult] : [];
    }
    return result === "Error" ? [status, apiMessages, apiResult] : [status];
  }
  function bankFields(body) {
    const status = own(body, "responseStatus");
    if (status === "DENIED") {
      return ["responseCode", "responseStatus"];
    }
    if (status === "SUCCESS") {
      return ["transactionState", "responseStatus"];
    }
    return ["responseStatus", "transactionState"];
  }
  const handlers = {
    "authorizeNet.transaction": {
      select: transactionFields,
      normalize: (field, value, body) =>
        field === status && value === "1" && requestResult(body) !== "Ok" ? undefined : value,
    },
    "authorizeNet.getTransactionDetails": {
      prepare: (body) =>
        !Object.hasOwn(body, "messages") || requestResult(body) === "Ok" ? body : undefined,
    },
    "affiniPay.charge": {
      select: (body) =>
        own(body, "status") === "FAILED"
          ? ["failure_code", "status"]
          : ["status", "messages[].code", "failure_code"],
    },
    "braintree.transaction": {
      prepare: (body) => (Object.hasOwn(body, "transaction") ? body.transaction : body),
    },
    "checkout.payment": { normalize: checkoutCode },
    "jpmorgan.payment": { select: bankFields },
    "nuvei.sale": {
      prepare: (body) =>
        !Object.hasOwn(body, "transactionType") || body.transactionType === "Sale"
          ? body
          : undefined,
    },
    "paypal.order": { read: orderValues },
    "stax.transaction": {
      select: (body) =>
        own(body, "message") === "terminalservice.waiting"
          ? ["status", "message"]
          : ["status", "success"],
      normalize: (field, value) =>
        field === "success" ? (typeof value === "boolean" ? String(value) : undefined) : value,
    },
    "usaEpay.transaction": { normalize: usaEpayCode },
  };

  const helpers = {};
  for (const [name, binding] of Object.entries(bindings)) {
    const [provider, method] = name.split(".");
    helpers[provider] ??= {};
    if (name === "authorizeNet.status") {
      helpers[provider][method] = (input) => {
        const keys = record(input) ? Reflect.ownKeys(input) : [];
        const code = keys.length === 1 && keys[0] === "code" ? input.code : undefined;
        return lookup({
          processor: binding.processor,
          api: binding.api,
          field: binding.primary[0],
          code,
        });
      };
    } else {
      helpers[provider][method] = operation(binding, handlers[name]);
    }
  }
  return helpers;
}
