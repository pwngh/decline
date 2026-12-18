// What the library returns for the docs page's examples. The calls run while the site is built.
import { decide, decline, inspect, lookup } from "@pwngh/decline";
import { lookupStripeFailure } from "../../../docs/examples/stripe-webhook.mjs";
import fixtures from "../../../data/merchant-test-vectors.json";
import type { JsonBlock } from "../components/json-view.tsx";
import { jsonBlock } from "../returns/returns.server.ts";

/** Each value as the library printed it, with long repeats folded under their first line. */
function result(values: Record<string, unknown>): JsonBlock[] {
  return Object.entries(values).map(([label, value]) => jsonBlock(label, value));
}

const HOLD = {
  processor: "authorize.net",
  api: "json",
  field: "transactionResponse.responseCode",
  code: "4",
};
/** The held transaction that the page looks up in every client. */
export const hold = lookup(HOLD);
/** The same held transaction in the merchant test vectors. */
export const holdFixture = fixtures.cases.find(({ id }) => id === "authorize-net-hold")!;

const stripeError = {
  type: "card_error",
  code: "card_declined",
  decline_code: "insufficient_funds",
};

export const RESULTS = {
  holdLookup: result({ payment: hold }),
  holdStatus: result({ payment: decline.authorizeNet.status({ code: "4" }) }),
  nachaDecision: result({ result: decide({ processor: "nacha", code: "R24" }) }),
  avsDecision: result({ result: decide({ ...HOLD, avs: "A" }) }),
  reportingError: result({
    report: inspect({
      processor: "authorize.net",
      operation: "getTransactionDetails",
      response: { messages: { resultCode: "Error", message: { code: "E00007" } } },
    }),
  }),
  stripeWebhook: result({
    payment: lookupStripeFailure({
      type: "payment_intent.payment_failed",
      data: { object: { object: "payment_intent", last_payment_error: stripeError } },
    }),
  }),
  stripeError: result({ payment: decline.stripe.error({ error: stripeError }) }),
  braintreeSale: result({
    report: inspect({
      processor: "braintree",
      operation: "transaction",
      response: {
        success: false,
        transaction: {
          status: "processor_declined",
          processorResponseCode: "2001",
          merchantAdviceCode: "21",
        },
      },
    }),
  }),
  squarePayment: result({
    requestReport: inspect({
      processor: "square",
      response: {
        payment: {
          status: "FAILED",
          sourceType: "CARD",
          cardDetails: { errors: [{ code: "CARD_EXPIRED" }] },
        },
      },
    }),
    cardReport: inspect({ processor: "square", response: { errors: [{ code: "CARD_EXPIRED" }] } }),
  }),
  squareError: result({
    requestReport: inspect({
      processor: "square",
      response: { errors: [{ code: "CARD_EXPIRED" }, { code: "UNMAPPED_TEST_CODE" }] },
    }),
  }),
  affinipay: result({
    report: inspect({
      processor: "affinipay",
      response: {
        type: "transaction.failed",
        data: { type: "CHARGE", status: "FAILED", failure_code: "settlement_failed" },
      },
    }),
  }),
  plaid: result({ failure: decline.plaid.authError({ error_code: "ITEM_LOGIN_REQUIRED" }) }),
  dwolla: result({
    state: decline.dwolla.transfer({ status: "failed" }),
    failure: decline.dwolla.failure({ code: "R01" }),
  }),
  adyen: result({
    report: inspect({
      processor: "adyen",
      operation: "payment",
      response: { resultCode: "Refused", refusalReasonCode: "12" },
    }),
  }),
  merchantVector: result({ payment: lookup(holdFixture.input as typeof HOLD) }),
};
