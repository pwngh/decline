// Use the recipe for the SDK call you made. Keep the original response local.
import { isProxy } from "node:util/types";
import { decide } from "@pwngh/decline";

function review() {
  return { incomplete: true, primary: null, signals: [], stops: [] };
}

/** @param {unknown} value @returns {value is object} */
function record(value) {
  return value !== null && typeof value === "object" && !isProxy(value);
}

/** @param {unknown} value @param {string} key @returns {unknown} */
function own(value, key) {
  if (record(value)) {
    return Object.getOwnPropertyDescriptor(value, key)?.value;
  }
}

/** @param {import("@pwngh/decline").ResponseDecisionInput} request */
function summarize(request, incomplete = false) {
  const decision = decide(request);
  if ("error" in decision) {
    return review();
  }

  // Offline unknowns can echo input. Keep the signal's place, never its value.
  const signals = decision.report.signals.map(({ field, index, result }) => {
    if (!("baseAction" in result)) {
      return { field, index, unmapped: true };
    }
    return {
      field,
      index,
      reason: result.reason,
      baseAction: result.baseAction,
      cardStatus: result.cardStatus,
      processorDeclineType: result.processorDeclineType,
      networkDeclineCategory: result.networkDeclineCategory,
      sources: result.sources,
      dataVersion: result.dataVersion,
    };
  });
  const matched = decision.primaryDecision;
  const primary =
    matched && "action" in matched
      ? { reason: matched.reason, action: matched.action }
      : null;

  // Check every stop, even when the primary is missing or unmapped.
  return {
    incomplete: incomplete || !primary || signals.some((s) => s.unmapped),
    primary,
    signals,
    stops: decision.stops,
  };
}

/**
 * Pass the Stripe import used to make the request.
 * @param {unknown} error
 * @param {{ errors: { StripeCardError: Function } }} Stripe
 */
export function stripeCard(error, Stripe) {
  if (isProxy(error) || !(error instanceof Stripe.errors.StripeCardError)) {
    return review();
  }
  const raw = own(error, "raw");
  const type = own(raw, "type");
  const code = own(raw, "code");
  const declineCode = own(raw, "decline_code");
  if (!record(raw) || type !== "card_error") {
    return review();
  }

  const details = { type };
  const hasCode = Object.hasOwn(raw, "code") && code !== null;
  if (hasCode) {
    if (typeof code !== "string" || !code) {
      return review();
    }
    Object.assign(details, { code });
  }
  let incomplete = false;
  if (Object.hasOwn(raw, "decline_code") && declineCode !== null) {
    if (typeof declineCode === "string" && declineCode) {
      Object.assign(details, { decline_code: declineCode });
    } else {
      incomplete = true;
    }
  }

  const advice = own(raw, "advice_code");
  const hasAdvice = Object.hasOwn(raw, "advice_code") && advice !== null;
  if (!hasCode && !hasAdvice) {
    return review();
  }
  if (hasAdvice && typeof advice === "string") {
    Object.assign(details, { advice_code: advice });
  }

  // Raw network codes use a different vocabulary.
  const network = ["network_advice_code", "network_decline_code"];
  const summary = summarize(
    { processor: "stripe", operation: "error", response: { error: details } },
    incomplete ||
      network.some((key) => Object.hasOwn(raw, key) && own(raw, key) !== null),
  );
  // Earlier clients ignore advice. A conflicting error code can also leave it unclassified.
  if (
    hasAdvice &&
    !summary.signals.some((s) => s.field === "error.advice_code")
  ) {
    summary.incomplete = true;
  }
  return summary;
}

/**
 * Copy just the transaction fields for local batch inspection or detection.
 * A spread can carry a symbol pointing back to the gateway.
 * @param {unknown} sale
 */
export function braintreeFields(sale) {
  const transaction = own(sale, "transaction");
  if (!record(transaction) || typeof own(transaction, "status") !== "string") {
    return null;
  }
  const fields = [
    "status",
    "processorResponseCode",
    "processorResponseType",
    "gatewayRejectionReason",
    "processorSettlementResponseCode",
    "avsPostalCodeResponseCode",
    "avsStreetAddressResponseCode",
    "avsErrorResponseCode",
    "cvvResponseCode",
    "merchantAdviceCode",
    "achReturnCode",
  ];
  /** @type {Record<string, string>} */
  const response = {};
  for (const field of fields) {
    const value = own(transaction, field);
    if (typeof value === "string") {
      response[field] = value;
    } else if (value !== null && Object.hasOwn(transaction, field)) {
      return null;
    }
  }
  return response;
}

/** @param {unknown} sale */
export function braintreeSale(sale) {
  return summarize({
    processor: "braintree",
    operation: "transaction",
    response: braintreeFields(sale),
  });
}

/** @param {unknown} payment */
export function adyenPayment(payment) {
  // Review the raw MAC separately until the provider confirms its wire format.
  if (typeof payment === "string") {
    try {
      payment = JSON.parse(payment.replace(/^\uFEFF/u, ""));
    } catch {
      return review();
    }
  }
  if (!record(payment)) {
    return review();
  }

  const data = own(payment, "additionalData");
  const needsReview =
    Object.hasOwn(payment, "additionalData") &&
    (!record(data) ||
      Array.isArray(data) ||
      Object.hasOwn(data, "merchantAdviceCode"));
  return summarize(
    { processor: "adyen", operation: "payment", response: payment },
    needsReview,
  );
}

/** @param {unknown} error */
export function squareError(error) {
  return summarize({
    processor: "square",
    operation: "error",
    response: own(error, "body"),
  });
}

/** @param {unknown} response */
export function authorizeTransaction(response) {
  return summarize({
    processor: "authorize.net",
    operation: "transaction",
    response,
  });
}

// PayPal's typed result renames fields. Read the original JSON instead.
/** @param {unknown} reply @param {number} status */
function paypalBody(reply, status) {
  const body = own(reply, "body");
  if (own(reply, "statusCode") !== status || typeof body !== "string") {
    return null;
  }
  try {
    return JSON.parse(body);
  } catch {
    return null;
  }
}

/** @param {unknown} reply */
export function paypalOrder(reply) {
  const response = paypalBody(reply, 200);
  const units = response?.purchase_units;
  if (!Array.isArray(units) || !units.length) {
    return review();
  }

  let incomplete =
    typeof response.status !== "string" ||
    Object.hasOwn(response, "purchaseUnits");
  for (const unit of units) {
    for (const kind of ["authorizations", "captures"]) {
      const group = unit?.payments?.[kind];
      if (group === undefined) {
        continue;
      }
      if (!Array.isArray(group)) {
        return review();
      }
      for (const payment of group) {
        const detail = payment?.processor_response;
        if (
          !detail ||
          payment.processorResponse ||
          !detail.response_code ||
          ["paymentAdviceCode", "avsCode", "cvvCode", "responseCode"].some(
            (key) => Object.hasOwn(detail, key),
          )
        ) {
          incomplete = true;
        }
      }
    }
  }
  return summarize(
    { processor: "paypal", operation: "order", response },
    incomplete,
  );
}

/** @param {unknown} error */
export function paypalCaptureError(error) {
  const response = paypalBody(error, 422);
  const issues = response?.details;
  if (response?.name !== "UNPROCESSABLE_ENTITY" || !Array.isArray(issues)) {
    return review();
  }
  const incomplete =
    !issues.length ||
    issues.some((detail) => typeof own(detail, "issue") !== "string");
  return summarize(
    { processor: "paypal", operation: "captureError", response },
    incomplete,
  );
}
