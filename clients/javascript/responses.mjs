import { decodeBody } from "./wire.mjs";

const missing = Symbol("missing");
const invalid = () => ({ error: "invalid_input" });
const record = value => value !== null && typeof value === "object" && !Array.isArray(value);
const own = (value, key) => record(value) && Object.hasOwn(value, key) ? value[key] : undefined;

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
          for (const item of value[key]) next.push(item);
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
  if (field === "status") return valuesAt(order, field);
  const units = own(order, "purchase_units");
  if (!Array.isArray(units)) return [];
  const values = [];
  for (const unit of units) {
    if (!record(unit)) return [undefined];
    if (!Object.hasOwn(unit, "payments")) continue;
    if (!record(unit.payments)) return [undefined];
    for (const kind of ["authorizations", "captures"]) {
      if (!Object.hasOwn(unit.payments, kind)) continue;
      if (!Array.isArray(unit.payments[kind])) return [undefined];
      for (const payment of unit.payments[kind]) values.push(...valuesAt(payment, field));
    }
  }
  return values;
}

// Checkout.com publishes the same approval as "10000" in its schema examples
// and as 10000 in its operation example. Shorter numerals lose field width.
function checkoutCode(field, value) {
  if (field === "response_code" && Number.isInteger(value) && value >= 10000 && value <= 99999) return String(value);
  return value;
}

function usaEpayCode(field, value) {
  if ((field === "errorcode" || field === "error_code") && Number.isSafeInteger(value)) return String(value);
  return value;
}

export function responseHelpers(lookup) {
  function operation(processor, api, primary, {
    extra = [], format = "json", prepare, select, read = valuesAt, normalize, knownOnly = [], nullable = [],
  } = {}) {
    const fields = new Set([...primary, ...extra]);
    return (input, options = {}) => {
      if (!record(options) || Reflect.ownKeys(options).some(k => k !== "field" && k !== "index")) return invalid();
      const indexed = Object.hasOwn(options, "index");
      if (indexed && (!Number.isSafeInteger(options.index) || options.index < 0)) return invalid();
      let body = decodeBody(input, format);
      if (!record(body)) return invalid();
      if (prepare) body = prepare(body);
      if (!record(body)) return invalid();
      const explicit = Object.hasOwn(options, "field");
      const candidates = explicit ? [options.field] : select ? select(body) : primary;
      for (const field of candidates) {
        if (!fields.has(field)) return invalid();
        const values = read(body, field);
        const indices = [];
        for (let i = 0; i < values.length; i++) {
          if (values[i] !== missing) indices.push(i);
        }
        if (!indices.length) continue;
        if (indices.length > 1 && !indexed) {
          const result = { error: "multiple_matches", field, count: indices.length };
          if (indices.some((sourceIndex, i) => sourceIndex !== i)) result.indices = indices;
          return result;
        }
        const value = values[indexed ? options.index : indices[0]];
        if (!explicit && value === null && nullable.includes(field)) continue;
        const code = normalize ? normalize(field, value, body) : value;
        const result = lookup({ processor, api, field, code });
        // Some gateway fields can contain arbitrary merchant-supplied prose.
        if (knownOnly.includes(field) && !result.sources) continue;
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
    if (status === "DENIED") return ["responseCode", "responseStatus"];
    if (status === "SUCCESS") return ["transactionState", "responseStatus"];
    return ["responseStatus", "transactionState"];
  }
  const authorization = operation("authorize.net", "json", [status, apiMessages, apiResult], {
    extra: ["transactionResponse.errors[].errorCode", "transactionResponse.messages[].code",
      "transactionResponse.avsResultCode", "transactionResponse.cvvResultCode", "transactionResponse.cavvResultCode"],
    select: transactionFields,
    normalize: (field, value, body) => field === status && value === "1" && requestResult(body) !== "Ok" ? undefined : value,
  });
  return {
    authorizeNet: {
      transaction: authorization,
      getTransactionDetails: operation("authorize.net", "json", ["transaction.transactionStatus"], {
        extra: ["transaction.responseReasonCode"],
        prepare: body => !Object.hasOwn(body, "messages") || requestResult(body) === "Ok" ? body : undefined,
      }),
      acceptJs: operation("authorize.net", "accept-js", [apiResult], { extra: [apiMessages] }),
      status(input) {
        const keys = record(input) ? Reflect.ownKeys(input) : [];
        const code = keys.length === 1 && keys[0] === "code" ? input.code : undefined;
        return lookup({ processor: "authorize.net", api: "json", field: status, code });
      },
    },
    affiniPay: { charge: operation("affinipay", "chargeio-v1", ["status", "failure_code", "messages[].code"], {
      extra: ["messages[].sub_code", "avs_result", "cvv_result"],
      select: body => own(body, "status") === "FAILED" ? ["failure_code", "status"] : ["status", "messages[].code", "failure_code"],
    }) },
    adyen: { payment: operation("adyen", "checkout-v72-payments", ["resultCode"], { extra: ["refusalReasonCode"] }) },
    braintree: { transaction: operation("braintree", "node", ["status"], {
      prepare: body => Object.hasOwn(body, "transaction") ? body.transaction : body,
      extra: ["processorResponseCode", "processorResponseType", "gatewayRejectionReason", "processorSettlementResponseCode",
        "avsPostalCodeResponseCode", "avsStreetAddressResponseCode", "avsErrorResponseCode", "cvvResponseCode", "merchantAdviceCode"],
    }) },
    checkout: { payment: operation("checkout.com", "payments-201", ["response_code", "status"], { normalize: checkoutCode }) },
    clover: { chargeError: operation("clover", "ecommerce-v1", ["error.code", "error.type"]) },
    dwolla: {
      transfer: operation("dwolla", "ach-transfers", ["status"]),
      failure: operation("dwolla", "ach-transfers", ["code"]),
      event: operation("dwolla", "ach-failure-events", ["topic"]),
    },
    elavon: { sale: operation("elavon", "converge-xml-v1", ["errorCode", "ssl_result_message", "ssl_result"], {
      format: "elavon", extra: ["ssl_issuer_response"], knownOnly: ["ssl_result_message"],
    }) },
    fiserv: { payment: operation("fiserv", "ipg-rest-v2", ["transactionResult", "transactionState"]) },
    heartland: { gateway: operation("heartland", "portico-soap-v1", ["Header.GatewayRspCode"], {
      format: "heartland", extra: ["CheckQuery.TransactionStatus"],
    }) },
    jpmorgan: { payment: operation("jpmorgan", "online-payments-v2", ["responseStatus", "transactionState", "responseCode"], {
      select: bankFields,
    }) },
    nmi: { payment: operation("nmi", "direct-post", ["response_code", "response"], {
      format: "form", extra: ["avsresponse", "cvvresponse"],
    }) },
    nuvei: { sale: operation("nuvei", "rest-v2-card-sale", ["result.status"], {
      extra: ["result.errors.code"],
      prepare: body => !Object.hasOwn(body, "transactionType") || body.transactionType === "Sale" ? body : undefined,
    }) },
    paypal: {
      order: operation("paypal", "orders-v2", ["status"], { read: orderValues,
        extra: ["processor_response.response_code", "processor_response.avs_code", "processor_response.cvv_code", "processor_response.payment_advice_code"],
      }),
      captureError: operation("paypal", "orders-v2-capture", ["details[].issue"]),
    },
    plaid: { authError: operation("plaid", "auth-get-2020-09-14", ["error_code"]) },
    quickbooks: { error: operation("quickbooks", "payments-v4", ["errors[].code"]) },
    square: { error: operation("square", "v2", ["errors[].code"], { extra: ["errors[].category"] }) },
    stax: { transaction: operation("stax", "stax-pay", ["status", "success", "message"], {
      select: body => own(body, "message") === "terminalservice.waiting" ? ["status", "message"] : ["status", "success"],
      normalize: (field, value) => field === "success" ? (typeof value === "boolean" ? String(value) : undefined) : value,
    }) },
    stripe: { error: operation("stripe", "v1", ["error.decline_code", "error.code", "error.type"], { nullable: ["error.decline_code", "error.code"] }) },
    usaEpay: { transaction: operation("usaepay", "rest-v2", ["result_code", "errorcode", "error_code", "status_code"], {
      extra: ["avs.result_code", "cvc.result_code"], normalize: usaEpayCode,
    }) },
    worldpay: { payment: operation("worldpay", "access-card-payments-v7", ["outcome"], {
      extra: ["advice.code", "riskFactors[].type", "riskFactors[].risk", "riskFactors[].detail"],
    }) },
    nacha: { returnEntry: operation("nacha", "ach", ["returnCode"], { format: "nacha" }) },
    iso8583: { response1987: operation("iso8583", "iso8583tool-spec87ascii", ["39"], { format: "iso" }) },
  };
}
