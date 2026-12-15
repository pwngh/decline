// Deterministic SDK fixtures. No credentials or external requests.
import { createRequire } from "node:module";
import { Socket } from "node:net";
import { strict as assert } from "node:assert";
const require = createRequire(import.meta.url);
Socket.prototype.connect = () => {
  throw new Error("Unexpected network connection");
};
const stripe = require("stripe"),
  square = require("square"),
  adyen = require("@adyen/api-library"),
  paypal = require("@paypal/paypal-server-sdk"),
  braintree = require("braintree"),
  authorizenet = require("authorizenet");
export const privateText = "EXAMPLE_SHOULD_NOT_ESCAPE";

const rawStripe = {
  type: "card_error",
  code: "card_declined",
  decline_code: "do_not_honor",
  message: privateText,
  payment_intent: { id: privateText },
};
const calls = [];
class StripeReply extends stripe.HttpClientResponse {
  async toJSON() {
    return { error: rawStripe };
  }
}
class StripeTransport extends stripe.HttpClient {
  getClientName() {
    return "fixture";
  }
  async makeRequest() {
    calls.push("stripe");
    return new StripeReply(402, { "request-id": privateText });
  }
}
const stripeClient = new stripe("offline", {
  httpClient: new StripeTransport(),
  maxNetworkRetries: 0,
  telemetry: false,
});
const stripeError = await stripeClient.paymentIntents
  .confirm("pi_offline")
  .catch((e) => e);
assert.ok(stripeError instanceof stripe.errors.StripeCardError);

const gateway = new braintree.BraintreeGateway({
  environment: braintree.Environment.Sandbox,
  merchantId: "offline",
  publicKey: "offline",
  privateKey: "offline",
});
gateway.http.post = async () => {
  calls.push("braintree");
  return {
    apiErrorResponse: {
      message: privateText,
      errors: { errors: [] },
      transaction: {
        status: "processor_declined",
        processorResponseCode: "2001",
        merchantAdviceCode: "21",
        id: privateText,
      },
    },
  };
};
export const sale = await gateway.transaction.sale({
  amount: "1.00",
  paymentMethodNonce: "offline",
});
const transaction = sale.transaction;
assert.ok(!sale.success && transaction instanceof braintree.Transaction);

const adyenClient = new adyen.Client(
  { environment: adyen.EnvironmentEnum.TEST, apiKey: "offline" },
  {
    async request() {
      calls.push("adyen");
      return JSON.stringify({
        pspReference: privateText,
        resultCode: "Refused",
        refusalReasonCode: "26",
        refusalReason: privateText,
      });
    },
  },
);
const payment = await new adyen.CheckoutAPI(adyenClient).PaymentsApi.payments({
  merchantAccount: "offline",
  reference: "offline",
  amount: { value: 100, currency: "USD" },
});
assert.ok(payment instanceof adyen.Types.checkout.PaymentResponse);

const squareClient = new square.SquareClient({
  token: "offline",
  environment: square.SquareEnvironment.Sandbox,
  fetch: async () => {
    calls.push("square");
    return Response.json(
      {
        errors: [
          {
            category: "PAYMENT_METHOD_ERROR",
            code: "CARD_DECLINED",
            detail: privateText,
          },
        ],
      },
      { status: 400 },
    );
  },
});
const squareError = await squareClient.payments
  .create({
    sourceId: "offline",
    idempotencyKey: "offline",
    amountMoney: { amount: 100n, currency: "USD" },
  })
  .catch((e) => e);
assert.ok(squareError instanceof square.SquareError);

const authorizeBody = {
  messages: {
    resultCode: "Ok",
    message: [{ code: "I00001", text: privateText }],
  },
  transactionResponse: {
    responseCode: "4",
    avsResultCode: "N",
    transId: privateText,
  },
};
const axios = createRequire(require.resolve("authorizenet"))("axios");
const originalAdapter = axios.defaults.adapter;
const controller = new authorizenet.APIControllers.CreateTransactionController({
  createTransactionRequest: {},
});
try {
  axios.defaults.adapter = async (config) => {
    calls.push("authorize.net");
    return {
      status: 200,
      headers: { "content-type": "application/json" },
      data: JSON.stringify(authorizeBody),
      config,
    };
  };
  await new Promise((resolve) => controller.execute(resolve));
} finally {
  axios.defaults.adapter = originalAdapter;
}
const authorizeResponse =
  new authorizenet.APIContracts.CreateTransactionResponse(
    controller.getResponse(),
  );

const orderWire = {
  status: "COMPLETED",
  id: privateText,
  purchase_units: [
    {
      payments: {
        captures: [
          {
            status: "DECLINED",
            processor_response: {
              response_code: "5120",
              payment_advice_code: "21",
            },
          },
        ],
      },
    },
  ],
};
const captureErrorWire = {
  name: "UNPROCESSABLE_ENTITY",
  details: [{ issue: "INSTRUMENT_DECLINED", description: privateText }],
  message: privateText,
};
const orders = new paypal.OrdersController(
  new paypal.Client({
    environment: paypal.Environment.Sandbox,
    clientCredentialsAuthCredentials: {
      oAuthTokenProvider: async () => ({
        accessToken: "offline",
        tokenType: "Bearer",
        expiresIn: 3600,
      }),
    },
    unstable_httpClientOptions: {
      adapter: async (config) => {
        const capture = config.url.endsWith("/capture");
        calls.push(capture ? "paypal.capture" : "paypal.order");
        return {
          status: capture ? 422 : 200,
          headers: { "content-type": "application/json" },
          data: JSON.stringify(capture ? captureErrorWire : orderWire),
          config,
        };
      },
    },
  }),
);
const order = await orders.getOrder({ id: "OFFLINE1" });
const captureError = await orders
  .captureOrder({ id: "OFFLINE1" })
  .catch((e) => e);
assert.ok(captureError instanceof paypal.ApiError);
export {
  stripeError,
  transaction,
  payment,
  squareError,
  authorizeResponse,
  order,
  captureError,
};

assert.deepEqual(calls, [
  "stripe",
  "braintree",
  "adyen",
  "square",
  "authorize.net",
  "paypal.order",
  "paypal.capture",
]);
