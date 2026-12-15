// Run via test/sdk-recipes.sh against the installed package and real SDKs.
import assert from "node:assert/strict";
import { createRequire } from "node:module";
import { decide, detectAndInspect, inspectBatch } from "@pwngh/decline";
import * as sdk from "./sdk-replies.mjs";
import * as f from "./sdk-requests.mjs";

const require = createRequire(import.meta.url);
const Stripe = require("stripe");
const CardError = Stripe.errors.StripeCardError;
const version = require("./node_modules/@pwngh/decline/package.json").version;
const privateValues = [f.privateText, "OFFLINE1", "Bearer offline"];

function checkSafe(result) {
  const text = JSON.stringify(result);
  for (const value of privateValues) {
    assert.ok(!text.includes(value));
  }
}

function check(result, reason, action, count, stopIndex) {
  checkSafe(result);
  assert.equal(result.incomplete, false);
  assert.deepEqual(result.primary, { reason, action });
  assert.equal(result.signals.length, count);
  for (const signal of result.signals) {
    assert.equal(signal.dataVersion, version);
    assert.ok(signal.sources.length > 0);
  }
  const stops =
    stopIndex === undefined
      ? []
      : [{ signalIndex: stopIndex, action: "stop_recurring" }];
  assert.deepEqual(result.stops, stops);
}

// Supplying the wrapper or the SDK's renamed result would lose these signals.
const card = decide({ processor: "stripe", response: f.stripeError });
assert.deepEqual(card.report.signals, []);
const order = { processor: "paypal", operation: "order" };
assert.deepEqual(decide({ ...order, response: f.order }).report.signals, []);
const renamed = decide({ ...order, response: f.order.result });
assert.equal(renamed.report.signals.length, 1);
assert.deepEqual(renamed.stops, []);

check(
  sdk.stripeCard(f.stripeError, Stripe),
  "do_not_honor",
  "contact_customer",
  3,
);
for (const [code, reason, action] of [
  ["expired_card", "expired_card", "reverify_card"],
  ["incorrect_cvc", "cvv_mismatch", "reverify_card"],
  ["card_declined", "card_declined", "inspect_response"],
]) {
  const error = new CardError({
    type: "card_error",
    code,
    message: f.privateText,
  });
  check(sdk.stripeCard(error, Stripe), reason, action, 2);
}

check(
  sdk.braintreeSale(f.sale),
  "insufficient_funds",
  "contact_customer",
  3,
  2,
);
check(
  sdk.adyenPayment(f.payment),
  "payment_declined",
  "inspect_response",
  2,
  1,
);
for (const merchantAdviceCode of [
  "03",
  "21 : Payment Cancellation",
  f.privateText,
]) {
  const payment = {
    ...f.payment,
    additionalData: { merchantAdviceCode },
  };
  const result = sdk.adyenPayment(payment);
  for (const prefix of ["", "\uFEFF"]) {
    assert.deepEqual(
      sdk.adyenPayment(prefix + JSON.stringify(payment)),
      result,
    );
  }
  assert.equal(result.incomplete, true);
  assert.deepEqual(result.stops, [
    { signalIndex: 1, action: "stop_recurring" },
  ]);
  assert.ok(!JSON.stringify(result).includes("Payment Cancellation"));
  checkSafe(result);
}

const unreadable = Object.defineProperty({ ...f.payment }, "additionalData", {
  get() {
    throw new Error("Unexpected access");
  },
});
assert.equal(sdk.adyenPayment(unreadable).incomplete, true);
assert.equal(sdk.adyenPayment("{").incomplete, true);
const malformed = {
  ...f.payment,
  additionalData: [{ merchantAdviceCode: "21" }],
};
assert.equal(sdk.adyenPayment(malformed).incomplete, true);

check(sdk.squareError(f.squareError), "card_declined", "contact_customer", 2);
const hold = sdk.authorizeTransaction(f.authorizeResponse);
check(hold, "held_for_review", "check_status_first", 4);
assert.ok(hold.signals.some((s) => s.reason === "avs_mismatch"));
check(
  sdk.paypalOrder(f.order),
  "processing_complete",
  "check_status_first",
  3,
  2,
);
check(
  sdk.paypalCaptureError(f.captureError),
  "payment_declined",
  "contact_customer",
  1,
);

const operations = require("./node_modules/@pwngh/decline/clients/operations.json");
const { primary, extra } = operations["braintree.transaction"];
const transaction = Object.fromEntries(
  [...primary, ...extra].map((key) => [key, "example"]),
);
assert.deepEqual(sdk.braintreeFields({ transaction }), transaction);
const fields = sdk.braintreeFields(f.sale);
assert.deepEqual(Reflect.ownKeys(fields).sort(), [
  "merchantAdviceCode",
  "processorResponseCode",
  "status",
]);
const batch = (response) =>
  inspectBatch([{ processor: "braintree", response }])[0];
assert.deepEqual(batch(f.transaction), { error: "invalid_input" });
assert.equal(batch(fields).signals[2].result.baseAction, "stop_recurring");
assert.equal(
  detectAndInspect(fields).detectedOperation,
  "braintree.transaction",
);

const wire = JSON.parse(f.order.body);
wire.purchase_units[0].payments.captures.unshift({ status: "DECLINED" });
const mixed = sdk.paypalOrder({ statusCode: 200, body: JSON.stringify(wire) });
const unknown = sdk.paypalOrder({
  statusCode: 200,
  body: f.order.body.replace("5120", f.privateText),
});
assert.equal(unknown.signals[1].unmapped, true);
for (const result of [mixed, unknown]) {
  assert.equal(result.incomplete, true);
  assert.deepEqual(result.stops, [
    { signalIndex: 2, action: "stop_recurring" },
  ]);
  checkSafe(result);
}
assert.equal(mixed.signals[2].index, 1);
delete wire.status;
const unresolved = sdk.paypalOrder({
  statusCode: 200,
  body: JSON.stringify(wire),
});
assert.equal(unresolved.primary, null);
assert.equal(unresolved.incomplete, true);
assert.deepEqual(unresolved.stops, [
  { signalIndex: 1, action: "stop_recurring" },
]);
checkSafe(unresolved);

let calls = 0;
function trap() {
  calls++;
  throw new Error(f.privateText);
}
const raw = f.stripeError.raw;
const advised = sdk.stripeCard(
  new CardError({ ...raw, advice_code: "do_not_try_again" }),
  Stripe,
);
checkSafe(advised);
assert.equal(advised.incomplete, false);
assert.equal(advised.primary.reason, "do_not_honor");
assert.deepEqual(advised.stops, [{ signalIndex: 3, action: "stop" }]);
const stop = { type: "card_error", advice_code: "do_not_try_again" };
for (const error of [stop, { ...stop, code: null }]) {
  const result = sdk.stripeCard(new CardError(error), Stripe);
  assert.deepEqual(result.stops, [{ signalIndex: 1, action: "stop" }]);
  checkSafe(result);
}
const partial = sdk.stripeCard(
  new CardError({ ...stop, code: "card_declined", decline_code: 42 }),
  Stripe,
);
assert.equal(partial.incomplete, true);
assert.deepEqual(partial.stops, [{ signalIndex: 2, action: "stop" }]);
const conflict = sdk.stripeCard(
  new CardError({ ...stop, code: "expired_card" }),
  Stripe,
);
assert.equal(conflict.incomplete, true);
assert.deepEqual(conflict.stops, []);
const badCard = Object.defineProperty(new CardError(raw), "raw", { get: trap });
const badSale = Object.defineProperty(
  { status: "processor_declined" },
  "merchantAdviceCode",
  { get: trap },
);
for (const result of [
  sdk.stripeCard({ raw }, Stripe),
  sdk.stripeCard(badCard, Stripe),
  sdk.stripeCard(new CardError({ ...raw, decline_code: 42 }), Stripe),
  sdk.stripeCard(new Proxy(badCard, { getPrototypeOf: trap }), Stripe),
  sdk.stripeCard(
    new CardError({ ...raw, decline_code: f.privateText }),
    Stripe,
  ),
  sdk.stripeCard(new CardError({ ...raw, advice_code: "future_code" }), Stripe),
  sdk.stripeCard(new CardError({ ...raw, network_advice_code: "03" }), Stripe),
  sdk.braintreeSale({ transaction: badSale }),
  sdk.braintreeSale({
    transaction: new Proxy(f.transaction, { getOwnPropertyDescriptor: trap }),
  }),
  sdk.squareError(Object.defineProperty({}, "body", { get: trap })),
  sdk.adyenPayment(null),
  sdk.authorizeTransaction({}),
  sdk.paypalOrder(f.order.result),
  sdk.paypalOrder(new Proxy(f.order, { getOwnPropertyDescriptor: trap })),
  sdk.paypalOrder({ statusCode: 200, body: JSON.stringify(f.order.result) }),
  sdk.paypalOrder({ statusCode: 200, body: "invalid" }),
  sdk.paypalOrder({ statusCode: 200, body: Buffer.from(f.order.body) }),
  sdk.paypalOrder({
    statusCode: 200,
    body: f.order.body.replace("payment_advice_code", "paymentAdviceCode"),
  }),
  sdk.paypalOrder(f.captureError),
  sdk.paypalCaptureError(f.order),
]) {
  checkSafe(result);
  assert.equal(result.incomplete, true);
}
assert.equal(calls, 0);
console.log(
  "Six SDKs passed offline checks for diagnostics, secondary stops and private values.",
);
