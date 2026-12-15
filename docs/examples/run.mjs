import { inspectResponse } from "../inspect/inspection.mjs";
import { responseHelpers } from "../inspect/responses.mjs";
import { loadCatalog } from "../load-catalog.mjs";

const hold = {
  processor: "authorize.net",
  api: "json",
  field: "transactionResponse.responseCode",
  code: "4",
};

const stripeError = {
  type: "card_error",
  code: "card_declined",
  decline_code: "insufficient_funds",
};

async function merchantVector({ lookup }) {
  const response = await fetch(
    new URL("../merchant-test-vectors.json", import.meta.url),
  );
  if (!response.ok) {
    throw new Error("Could not load the merchant test vectors.");
  }
  const suite = await response.json();
  const test = suite.cases.find((item) => item.id === "authorize-net-hold");
  if (test?.method !== "lookup") {
    throw new Error("The Authorize.net hold fixture is missing.");
  }

  const payment = lookup(test.input);
  const assertions = {
    "payment.dataVersion === suite.dataVersion":
      typeof suite.dataVersion === "string" &&
      payment.dataVersion === suite.dataVersion,
    "payment.baseAction === hold.expected.baseAction":
      typeof test.expected?.baseAction === "string" &&
      payment.baseAction === test.expected.baseAction,
  };
  for (const [check, passed] of Object.entries(assertions)) {
    if (!passed) {
      throw new Error("Merchant fixture assertion failed: " + check);
    }
  }
  return { payment, assertions };
}

const examples = {
  "hold-lookup": ({ lookup }) => ({ payment: lookup(hold) }),
  "hold-status": ({ helpers }) => ({
    payment: helpers.authorizeNet.status({ code: "4" }),
  }),
  "nacha-decision": async ({ decide }) => ({
    result: await decide({ processor: "nacha", code: "R24" }),
  }),
  "hold-avs": async ({ decide }) => ({
    result: await decide({ ...hold, avs: "A" }),
  }),
  "reporting-error": ({ inspect }) => ({
    report: inspect({
      processor: "authorize.net",
      operation: "getTransactionDetails",
      response: {
        messages: { resultCode: "Error", message: { code: "E00007" } },
      },
    }),
  }),
  "stripe-webhook": ({ helpers }) => {
    const event = {
      type: "payment_intent.payment_failed",
      data: {
        object: { object: "payment_intent", last_payment_error: stripeError },
      },
    };
    return {
      payment: helpers.stripe.error({
        error: event.data.object.last_payment_error,
      }),
    };
  },
  "stripe-error": ({ helpers }) => ({
    payment: helpers.stripe.error({ error: stripeError }),
  }),
  "braintree-sale": ({ inspect }) => {
    const result = {
      success: false,
      transaction: {
        status: "processor_declined",
        processorResponseCode: "2001",
        merchantAdviceCode: "21",
      },
    };
    return {
      report: inspect({
        processor: "braintree",
        operation: "transaction",
        response: result,
      }),
    };
  },
  "square-payment": ({ inspect }) => {
    const reply = {
      payment: {
        status: "FAILED",
        sourceType: "CARD",
        cardDetails: { errors: [{ code: "CARD_EXPIRED" }] },
      },
    };
    return {
      requestReport: inspect({ processor: "square", response: reply }),
      cardReport: inspect({
        processor: "square",
        response: reply.payment.cardDetails,
      }),
    };
  },
  "square-error": ({ inspect }) => ({
    requestReport: inspect({
      processor: "square",
      response: {
        errors: [{ code: "CARD_EXPIRED" }, { code: "UNMAPPED_TEST_CODE" }],
      },
    }),
  }),
  "affinipay-event": ({ inspect }) => ({
    report: inspect({
      processor: "affinipay",
      response: {
        type: "transaction.failed",
        data: {
          type: "CHARGE",
          status: "FAILED",
          failure_code: "settlement_failed",
        },
      },
    }),
  }),
  "plaid-error": ({ helpers }) => {
    const body = {
      error_type: "ITEM_ERROR",
      error_code: "ITEM_LOGIN_REQUIRED",
    };
    return {
      failure: helpers.plaid.authError({ error_code: body.error_code }),
    };
  },
  "dwolla-failure": ({ helpers }) => ({
    state: helpers.dwolla.transfer({ status: "failed" }),
    failure: helpers.dwolla.failure({ code: "R01" }),
  }),
  "adyen-payment": ({ inspect }) => ({
    report: inspect({
      processor: "adyen",
      operation: "payment",
      response: {
        resultCode: "Refused",
        refusalReasonCode: "12",
      },
    }),
  }),
  "merchant-vector": merchantVector,
};

export async function runExample(id) {
  if (!Object.hasOwn(examples, id)) {
    throw new Error("Unknown documentation example.");
  }
  const { catalog, bindings, lookup } = await loadCatalog();
  const values = await examples[id]({
    lookup,
    inspect: (input) => inspectResponse(bindings, lookup, input),
    helpers: responseHelpers(lookup, bindings),
    decide: async (input) =>
      (await import("../inspect/decision.mjs")).decideIn(catalog, input),
  });
  return Object.entries(values).map(([label, value]) => ({ label, value }));
}
