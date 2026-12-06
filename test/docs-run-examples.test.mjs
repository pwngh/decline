import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";

import { decide, decline, inspect, lookup } from "@pwngh/decline";
import { lookupStripeFailure } from "../docs/examples/stripe-webhook.mjs";
import { runExample } from "../docs/examples/run.mjs";

const catalogUrl = new URL("../docs/inspect/data.json", import.meta.url);
const fixtureUrl = new URL("../docs/merchant-test-vectors.json", import.meta.url);
const suite = JSON.parse(await readFile(fixtureUrl, "utf8"));
const cases = new Map(suite.cases.map(item => [item.id, item.input]));

test("runnable examples return the same complete values as the installed API", async t => {
  const requested = [];
  let fixtures = suite;
  let failFirstLoad = true;
  t.mock.method(globalThis, "fetch", async url => {
    requested.push(url.href);
    if (url.href === fixtureUrl.href) return Response.json(fixtures);
    assert.equal(url.href, catalogUrl.href);
    if (failFirstLoad) {
      failFirstLoad = false;
      return new Response(null, { status: 503 });
    }
    return new Response(await readFile(url));
  });
  await assert.rejects(runExample("__proto__"), /Unknown documentation example/);
  assert.deepEqual(requested, []);
  await assert.rejects(runExample("hold-lookup"), /Could not load the catalog/);

  const hold = cases.get("authorize-net-hold");
  const cardError = { type: "card_error", code: "card_declined", decline_code: "insufficient_funds" };
  const stripeEvent = {
    type: "payment_intent.payment_failed",
    data: { object: { object: "payment_intent", last_payment_error: cardError } },
  };
  const payment = lookup(hold);
  const expected = {
    "hold-lookup": { payment },
    "hold-status": { payment: decline.authorizeNet.status({ code: "4" }) },
    "nacha-decision": { result: decide({ processor: "nacha", code: "R24" }) },
    "hold-avs": { result: decide({ ...hold, avs: "A" }) },
    "reporting-error": { report: inspect({ processor: "authorize.net", operation: "getTransactionDetails",
      response: { messages: { resultCode: "Error", message: { code: "E00007" } } } }) },
    "stripe-webhook": { payment: lookupStripeFailure(stripeEvent) },
    "stripe-error": { payment: decline.stripe.error({ error: cardError }) },
    "braintree-sale": { report: inspect(cases.get("braintree-processor-declined-advice-21")) },
    "square-payment": {
      requestReport: inspect({ processor: "square", response: { payment: {} } }),
      cardReport: inspect({ processor: "square", response: { errors: [{ code: "CARD_EXPIRED" }] } }),
    },
    "square-error": { requestReport: inspect(cases.get("square-mixed-errors")) },
    "affinipay-event": { report: inspect({ processor: "affinipay", response: {
      type: "CHARGE", status: "FAILED", failure_code: "settlement_failed",
    } }) },
    "plaid-error": { failure: decline.plaid.authError(cases.get("plaid-auth-login-required").response) },
    "dwolla-failure": {
      state: decline.dwolla.transfer({ status: "failed" }),
      failure: decline.dwolla.failure(cases.get("dwolla-failure-r01").response),
    },
    "adyen-payment": { report: inspect({ processor: "adyen", operation: "payment",
      response: { resultCode: "Refused", refusalReasonCode: "12" } }) },
    "merchant-vector": { payment, assertions: {
      "payment.dataVersion === suite.dataVersion": true,
      "payment.baseAction === hold.expected.baseAction": true,
    } },
  };
  await Promise.all(Object.entries(expected).map(async ([id, values]) => {
    const actual = await runExample(id);
    assert.deepEqual(actual, Object.entries(values).map(([label, value]) => ({ label, value })), id);
  }));
  assert.deepEqual(requested, [catalogUrl.href, catalogUrl.href, fixtureUrl.href]);

  fixtures = { ...suite, dataVersion: "different-snapshot" };
  await assert.rejects(runExample("merchant-vector"), /assertion failed: payment.dataVersion/);
  fixtures = { ...suite, cases: [] };
  await assert.rejects(runExample("merchant-vector"), /hold fixture is missing/);
});
