import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { inspect } from "@pwngh/decline";

const files = JSON.parse(readFileSync(new URL("../examples/providers.json", import.meta.url)));
const fixtures = JSON.parse(readFileSync(new URL("provider-responses.json", import.meta.url)));
const bindings = JSON.parse(readFileSync(new URL("../clients/operations.json", import.meta.url)));

for (const [processor, file] of Object.entries(files)) {
  if (!file.startsWith("js/") || processor === "iso8583") continue;
  test(processor + " preserves cited signals and handles unsuccessful exchanges", async () => {
    const mod = await import("../examples/" + file);
    const Client = Object.entries(mod).find(([key]) => key.endsWith("Client"))[1];
    const fixture = fixtures.find(f => f.lookup && bindings[f.provider + "." + f.method]?.processor === processor);
    const body = typeof fixture.body === "string" ? JSON.parse(fixture.body) : fixture.body;
    const expected = inspect({ processor, operation: fixture.method, response: body });
    const result = mod.normalize(body);
    assert.deepEqual(result.signals, expected.signals);
    assert.equal(result.reason, expected.primary?.reason ?? null);
    assert.deepEqual(result.sources, expected.primary?.sources ?? []);
    for (const status of [200, 422]) {
      let count = 0;
      const client = new Client({ baseUrl: "https://gateway.invalid/api/", transport: async (_, options) => {
        assert.equal(options.redirect, "error");
        count++;
        return new Response(JSON.stringify(body), {status});
      } });
      const method = Object.getOwnPropertyNames(Client.prototype)[1];
      const received = await client[method]({ amount: 1 });
      assert.equal(count, 1);
      assert.deepEqual(received.signals, expected.signals);
      if (status === 422) assert.equal(received.ok, false);
    }
    assert.equal(mod.normalize(null).ok, false);
    assert.equal(mod.normalize({future_field:"future"}).ok, false);
  });
}

test("all published providers have an exact single-file download", () => {
  const root = new URL("../", import.meta.url);
  const catalog = JSON.parse(readFileSync(new URL("data/catalog.json", root)));
  assert.deepEqual(Object.keys(files).sort(), [...new Set(catalog.processors.map(p => p.processor))].sort());
  for (const file of Object.values(files)) {
    assert.deepEqual(readFileSync(new URL("examples/" + file, root)),
      readFileSync(new URL("docs/examples/source/" + file + ".txt", root)));
  }
});

test("Stripe and Square keep specific causes, unresolved conflicts and unrelated webhook types distinct", async () => {
  const stripe = await import("../examples/js/stripe.mjs");
  const square = await import("../examples/js/square.mjs");
  const error = {decline_code: "expired_card", code: "card_declined", type: "card_error"};
  const event = {type: "payment_intent.payment_failed", data: {object: {object: "payment_intent", last_payment_error: error}}};
  assert.equal(stripe.normalize(event).reason, "expired_card");
  assert.deepEqual(stripe.normalize(event).signals, stripe.normalize({error}).signals);
  assert.equal(stripe.normalize({...event, type:"other"}).reason, null);
  const body = {errors: [{code:"CARD_EXPIRED"}, {code:"UNMAPPED_TEST_CODE"}]};
  const result = square.normalize({body}, 400);
  assert.equal(result.ok, false);
  assert.equal(result.reason, null);
  assert.deepEqual(result.signals.map(s => s.result.reason), ["expired_card", "unknown"]);
});

test("secondary actions stay on the configured origin and run at most once", async () => {
  const { WorldpayClient } = await import("../examples/js/worldpay.mjs");
  const { JPMorganClient } = await import("../examples/js/jpmorgan.mjs");
  const calls = [];
  const config = {baseUrl:"https://example.invalid/api", transport: async (url, init) => {
    if (url.pathname.includes("settlements")) {
      assert.equal(init.headers.accept, "application/vnd.worldpay.payments-v7+json");
      assert.equal(init.headers["content-type"], init.headers.accept);
    }
    calls.push([url.pathname, init.method]);
    throw new Error("ambiguous network outcome");
  }};
  const worldpay = new WorldpayClient(config);
  assert.equal((await worldpay.refund("https://untrusted.invalid/", {})).ok, false);
  assert.equal(calls.length, 0);
  assert.equal((await worldpay.settle("/payments/settlements/full/reference", {})).outcome, "transport_error");
  assert.equal((await new JPMorganClient(config).capture("txn", {})).outcome, "transport_error");
  assert.deepEqual(calls, [["/payments/settlements/full/reference", "POST"], ["/api/payments/txn/captures","POST"]]);
});

test("conflicting payment states preserve the primary signal and withhold approval", async () => {
  const checkout = await import("../examples/js/checkout.mjs");
  const fiserv = await import("../examples/js/fiserv.mjs");
  for (const [mod, clear, conflict] of [
    [checkout, {response_code: "10000", approved: true, status: "Authorized"},
      {approved: false, status: "Pending"}],
    [fiserv, {transactionResult: "APPROVED", transactionState: "AUTHORIZED"},
      {transactionState: "DECLINED"}],
  ]) {
    assert.equal(mod.normalize(clear).ok, true);
    const result = mod.normalize({...clear, ...conflict});
    assert.equal(result.ok, false);
    assert.equal(result.outcome, "unresolved");
    assert.equal(result.reason, "approved");
    assert.ok(result.sources.length > 0);
    assert.ok(result.signals.length >= 2);
  }
});

test("capture and void outcomes describe the action that completed", async () => {
  const checkout = await import("../examples/js/checkout.mjs");
  const fiserv = await import("../examples/js/fiserv.mjs");
  for (const response_code of [undefined, "10000"]) {
    const body = {status: "Captured", approved: true};
    if (response_code) body.response_code = response_code;
    assert.equal(checkout.normalize(body).outcome, "captured");
    assert.equal(checkout.normalize(body).ok, true);
    assert.equal(checkout.normalize({...body, approved: false}).ok, false);
    assert.equal(checkout.normalize({...body, status: "Partially Captured"}).ok, false);
  }
  const reply = {transactionResult: "APPROVED", transactionState: "VOIDED"};
  const client = new fiserv.FiservClient({baseUrl: "https://gateway.invalid", transport: async () => Response.json(reply)});
  const voided = await client.void("transaction", {});
  assert.equal(voided.outcome, "voided");
  assert.equal(voided.ok, true);
  assert.equal((await client.payment({})).ok, false);
  assert.equal((await client.refund("transaction", {})).ok, false);
  for (const transactionState of ["AUTHORIZED", "CAPTURED", "SETTLED"]) {
    Object.assign(reply, {transactionState});
    const unconfirmed = await client.void("transaction", {});
    assert.equal(unconfirmed.ok, false);
    assert.equal(unconfirmed.outcome, "unresolved");
    assert.equal(unconfirmed.reason, "approved");
  }
});
