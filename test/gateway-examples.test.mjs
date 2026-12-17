import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import https from "node:https";
import { syncBuiltinESMExports } from "node:module";
import test from "node:test";
import { inspect } from "@pwngh/decline";

const files = JSON.parse(readFileSync(new URL("../examples/providers.json", import.meta.url)));
const fixtures = JSON.parse(readFileSync(new URL("provider-responses.json", import.meta.url)));
const bindings = JSON.parse(readFileSync(new URL("../clients/operations.json", import.meta.url)));

for (const [processor, file] of Object.entries(files)) {
  if (!file.startsWith("js/") || file === "js/iso8583.mjs") continue;
  test(processor + " preserves cited signals and handles unsuccessful exchanges", async () => {
    const mod = await import("../examples/" + file);
    const Client = Object.entries(mod).find(([key]) => key.endsWith("Client"))[1];
    const fixture = fixtures.find(f => f.lookup && bindings[f.provider + "." + f.method]?.processor === processor);
    const body = typeof fixture.body === "string" ? JSON.parse(fixture.body) : fixture.body;
    const expected = inspect({ processor, operation: fixture.method, response: body });
    const result = mod.normalize(body);
    assert.deepEqual(result.signals, expected.signals);
    const explanation = processor === "adyen" && body.resultCode === "Refused"
      ? expected.signals.find(signal => signal.field === "refusalReasonCode").result : expected.primary;
    assert.equal(result.reason, explanation?.reason ?? null);
    assert.deepEqual(result.sources, explanation?.sources ?? []);
    if (["issuer_decline", "payment_decline"].includes(explanation?.errorKind)) {
      // PayPal returns the order successfully even when it refused the capture inside it.
      for (const status of processor === "paypal" ? [200, 201] : [400, 402, 422]) {
        const decline = mod.normalize(body, status);
        assert.equal(decline.outcome, "declined");
        assert.deepEqual(decline.signals, expected.signals);
      }
      assert.equal(mod.normalize(body, 500).outcome, "http_error");
    }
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

test("default transports require TLS 1.3 and verify the gateway certificate", async (t) => {
  // The adapters import the named request export. Sync it on both install and restore.
  const request = t.mock.method(https, "request", () => {
    throw new Error("Intercepted before connecting");
  });
  syncBuiltinESMExports();
  try {
    for (const file of Object.values(files)) {
      if (!file.startsWith("js/") || file === "js/iso8583.mjs") continue;
      const mod = await import("../examples/" + file);
      const Client = Object.entries(mod).find(([key]) => key.endsWith("Client"))[1];
      const method = Object.getOwnPropertyNames(Client.prototype)[1];
      const client = new Client({ baseUrl: "https://gateway.invalid/api/" });
      request.mock.resetCalls();
      await client[method]({ amount: 1 });
      assert.equal(request.mock.callCount(), 1, file);
      const [, options] = request.mock.calls[0].arguments;
      assert.equal(options.minVersion, "TLSv1.3", file);
      assert.equal(options.rejectUnauthorized, true, file);
    }
  } finally {
    request.mock.restore();
    syncBuiltinESMExports();
  }
});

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

test("Stripe card decline advice survives HTTP 402 and current intent state wins over stale errors", async () => {
  const {normalize, StripeClient} = await import("../examples/js/stripe.mjs");
  for (const [decline_code, retire, reverify] of [
    ["stolen_card", true, false], ["incorrect_cvc", false, true], ["expired_card", false, false],
  ]) {
    const error = {type: "card_error", code: "card_declined", decline_code};
    const client = new StripeClient({baseUrl: "https://gateway.invalid",
      transport: async () => Response.json({error}, {status: 402})});
    const decline = await client.confirmPaymentIntent("pi_test", {});
    const intent = {object: "payment_intent", status: "requires_payment_method", last_payment_error: error};
    const event = {type: "payment_intent.payment_failed", data: {object: intent}};
    assert.deepEqual(decline, normalize(event));
    assert.equal(decline.outcome, "declined");
    assert.equal(decline.retireCard, retire);
    assert.equal(decline.reverifyCard, reverify);
    assert.equal(normalize({error}, 500).outcome, "http_error");
    assert.equal(normalize({error}, 500).retireCard, false);
    const challenge = normalize({...intent, status: "requires_action", next_action: {type: "use_stripe_sdk"}});
    assert.equal(challenge.outcome, "authentication_required");
    assert.equal(challenge.nextStep, "complete_authentication");
    assert.equal(challenge.retireCard, false);
    assert.deepEqual(challenge.sources, []);
  }
  assert.equal(normalize({error: {decline_code: "stolen_card"}}, 402).retireCard, true);
  assert.equal(normalize({error: {decline_code: "stolen_card", type: "api_error"}}, 402).retireCard, false);
  const intent = {object: "payment_intent", status: "requires_action"};
  assert.equal(normalize({...intent, payment_method_types: ["card"]}).nextStep, "complete_authentication");
  assert.equal(normalize({...intent, next_action: {type: "display_boleto_voucher"}}).outcome, "payer_action_required");
  assert.equal(normalize({object: "payment_intent", status: "requires_payment_method"}).outcome, "unresolved");
});

test("Stripe advice stops this attempt without changing the decline or acting on stale errors", async () => {
  const { normalize } = await import("../examples/js/stripe.mjs");
  const error = {
    type: "card_error",
    code: "card_declined",
    decline_code: "insufficient_funds",
    advice_code: "do_not_try_again",
  };
  const intent = { object: "payment_intent", status: "requires_payment_method", last_payment_error: error };
  const event = { object: "event", type: "payment_intent.payment_failed", data: { object: intent } };
  for (const result of [normalize({ error }, 402), normalize(intent), normalize(event)]) {
    assert.equal(result.reason, "insufficient_funds");
    assert.equal(result.nextStep, "stop");
    assert.equal(result.stopRecurring, false);
    const advice = result.signals.find(signal => signal.field === "error.advice_code");
    assert.equal(advice.result.baseAction, "stop");
    assert.ok(advice.result.sources.length);
  }
  assert.equal(normalize({ error: { ...error, decline_code: "future" } }, 402).nextStep, "stop");
  assert.equal(normalize({ error: { ...error, decline_code: "lost_card" } }, 402).retireCard, true);
  assert.notEqual(normalize({ error }, 500).nextStep, "stop");
  assert.notEqual(normalize({ ...intent, error }).nextStep, "stop");
  assert.notEqual(normalize({ type: event.type, data: event.data, error }).nextStep, "stop");
  for (const status of ["succeeded", "processing", "requires_action", "requires_capture", "canceled"]) {
    assert.notEqual(normalize({ ...intent, status }).nextStep, "stop");
  }
});

test("Checkout.com distinguishes a stop on the payment from a recurring block", async () => {
  const { normalize } = await import("../examples/js/checkout.mjs");
  const declined = { approved: false, status: "Declined", response_code: "20051" };
  for (const processing of [
    { recommendation_code: "03" },
    { partner_merchant_advice_code: "03" },
    { partner_merchant_advice_code: "21" },
  ]) {
    const reply = { ...declined, processing };
    const payment = normalize(reply, 201);
    assert.equal(payment.nextStep, "stop");
    assert.equal(payment.reason, "insufficient_funds");
    assert.equal(payment.stopRecurring, false);
    assert.ok(payment.signals.find(signal => signal.result.baseAction === "stop").result.sources.length);
    const unmapped = normalize({ ...reply, response_code: "29998" }, 201);
    assert.equal(unmapped.reason, null);
    assert.equal(unmapped.nextStep, "stop");
    assert.notEqual(normalize(reply, 500).nextStep, "stop");
    assert.notEqual(normalize(reply, 202, true).nextStep, "stop");
    assert.notEqual(normalize({ ...reply, approved: true }, 201).nextStep, "stop");
  }
});

test("Adyen refusal details and webhook evidence stay scoped to the failed authorisation", async () => {
  const {normalize, authorisations} = await import("../examples/js/adyen.mjs");
  const item = (success, reason, raw) => ({NotificationRequestItem: {
    eventCode: "AUTHORISATION", success, reason, additionalData: {refusalReasonRaw: raw},
  }});
  for (const [code, label, reason, flag] of [
    ["6", "Expired Card", "expired_card", "retireCard"], ["12", "Not enough balance", "insufficient_funds", null],
    ["24", "CVC Declined", "cvv_invalid", "reverifyCard"], ["26", "Revocation Of Auth", "authorization_revoked", "stopRecurring"],
  ]) {
    const reply = {resultCode: "Refused", refusalReasonCode: code};
    const result = normalize(reply);
    const [event] = authorisations({notificationItems: [item("false", label, "05 : do not honor")]});
    for (const r of [result, event, normalize(reply, 402)]) {
      assert.equal(r.outcome, "declined");
      assert.equal(r.reason, reason);
      assert.deepEqual(r.sources, r.signals.find(s => s.field === "refusalReasonCode").result.sources);
      if (flag) assert.equal(r[flag], true);
    }
    assert.equal(normalize({...reply, resultCode: "Authorised"})[flag ?? "retireCard"], false);
    assert.equal(normalize(reply, 500)[flag ?? "retireCard"], false);
  }
  assert.equal(authorisations({notificationItems:[item("false", "6 : Expired Card")]})[0].retireCard, true);
  assert.equal(authorisations({notificationItems:[item("false", "12 : Expired Card")]})[0].retireCard, false);
  const [unknown, approved] = authorisations({notificationItems: [
    item("false", "unmapped", "6 : acquirer code"), item("true", "sensitive authorization detail"), {}, null,
  ]});
  assert.deepEqual(unknown.webhookRefusal, {reason: "unmapped", refusalReasonRaw: "6 : acquirer code"});
  assert.equal(unknown.retireCard, false);
  assert.equal(unknown.reason, null);
  assert.equal(approved.ok, true);
  assert.equal(JSON.stringify(approved).includes("sensitive"), false);
  assert.equal(normalize({resultCode:"Refused", refusalReasonCode:"unknown"}).reason, "payment_declined");
});

test("Square separates payment failures, request errors, and delayed card errors", async () => {
  const {normalize} = await import("../examples/js/square.mjs");
  const errors = [{category: "PAYMENT_METHOD_ERROR", code: "CARD_EXPIRED"}];
  for (const status of [400, 402, 422]) {
    assert.equal(normalize({errors}, status).retireCard, true);
    assert.equal(normalize({errors}, status).outcome, "declined");
    assert.equal(normalize({errors:[{code:"CVV_FAILURE"}]}, status).reverifyCard, true);
    assert.equal(normalize({errors:[{code:"CARD_DECLINED_VERIFICATION_REQUIRED"}]}, status).nextStep, "complete_authentication");
    assert.equal(normalize({errors:[{code:"BAD_REQUEST"}]}, status).outcome, "http_error");
  }
  assert.equal(normalize({errors}, 503).retireCard, false);
  for (const details of ["cardDetails", "card_details"]) {
    const payment = {status: "FAILED", [details]: {errors}};
    for (const body of [{body:{payment}}, {type:"payment.updated", data:{object:{payment}}}]) {
      const result = normalize(body);
      assert.equal(result.reason, "expired_card");
      assert.equal(result.retireCard, true);
      assert.equal(result.signals[0].scope, "card_details");
      assert.ok(result.sources.length);
    }
    const both = normalize({errors: [{code:"BAD_REQUEST"}], payment});
    assert.equal(both.reason, null);
    assert.equal(both.retireCard, false);
    assert.equal(both.signals.length, 3);
    assert.equal(normalize({payment:{...payment, status:"COMPLETED"}}).retireCard, false);
  }
  assert.equal(normalize({payment:{status:"FAILED"}}).outcome, "failed");
});

test("PayPal capture errors and completed refund resources have distinct outcomes", async () => {
  const {PayPalClient, normalize} = await import("../examples/js/paypal.mjs");
  let body, status;
  const client = new PayPalClient({baseUrl:"https://gateway.invalid", transport: async () => Response.json(body, {status})});
  for (status of [400, 402, 422, 503]) {
    body = {details:[{issue:"INSTRUMENT_DECLINED"}]};
    const result = await client.capture("order", {});
    assert.equal(result.ok, false);
    assert.equal(result.outcome, status === 503 ? "http_error" : "declined");
    assert.equal(result.reason, "payment_declined");
    assert.ok(result.sources.length);
  }
  status = 422;
  body = {details:[{issue:"PAYER_ACTION_REQUIRED"}]};
  assert.equal((await client.capture("order", {})).outcome, "payer_action_required");
  body = {details:[{issue:"INVALID_PARAMETER_VALUE"}]};
  assert.equal((await client.capture("order", {})).outcome, "http_error");
  status = 201;
  body = {id:"refund-id", status:"COMPLETED"};
  assert.equal((await client.refund("capture", {})).outcome, "refunded");
  assert.equal((await client.refund("capture", {})).ok, true);
  assert.equal(normalize(body).ok, false);
  assert.equal((await client.capture("order", {})).ok, false);
  body.status = "PENDING";
  assert.equal((await client.refund("capture", {})).ok, false);
});

test("Checkout acknowledges a secondary action without marking it completed", async () => {
  const {CheckoutClient} = await import("../examples/js/checkout.mjs");
  let body = {action_id:"act_example", _links:{}};
  let status = 202;
  const client = new CheckoutClient({baseUrl:"https://gateway.invalid/", transport: async () => Response.json(body,{status})});
  for (const method of ["capture", "void", "refund"]) {
    const result = await client[method]("pay_test", {});
    assert.equal(result.outcome, "accepted");
    assert.equal(result.ok, false);
  }
  assert.equal((await client.payment({})).outcome, "unresolved");
  status = 422;
  assert.equal((await client.capture("pay_test", {})).outcome, "http_error");
  status = 202;
  body = {status:"Pending", _links:{redirect:{href:"https://gateway.invalid/challenge"}}};
  assert.equal((await client.payment({})).outcome, "pending");
  body = {...body, approved:false, response_code:"10000"};
  assert.equal((await client.payment({})).outcome, "unresolved");
});

test("ISO 8583 keeps a partial approval distinct for both decoded input shapes", async () => {
  const {ISO8583Client} = await import("../examples/js/iso8583.mjs");
  const client = new ISO8583Client();
  for (const [code,outcome] of [["10","partial_approval"],["00","approved"],["05","declined"],["000","unresolved"],[0,"unresolved"]]) {
    const fields = {"39":code};
    const result = client.response(fields);
    assert.deepEqual(client.response({fields}), result);
    assert.equal(result.outcome, outcome);
    assert.equal(result.ok, outcome === "approved");
  }
});

test("Visa reattempt limits require an applicable rule edition and an explicit transaction context", async () => {
  const { visaReattemptLimit } = await import("../examples/js/iso8583.mjs");
  const context = {
    network: "visa", rulesEdition: "2026-10-24", category: 1, sameCredential: true,
    mobilityOrTransport: false, requestType: "authorization",
  };
  assert.equal(visaReattemptLimit(context).restriction, "same_credential_prohibited");
  // The catalog supplies the category for a code Visa lists. Any other code leaves the question open.
  const {category: _, ...byCode} = context;
  assert.equal(visaReattemptLimit({...byCode, responseCode: "04"}).restriction, "same_credential_prohibited");
  assert.equal(visaReattemptLimit({...byCode, responseCode: "51", priorReattemptsIn30Days: 20}).restriction,
    "reattempt_limit_reached");
  for (const responseCode of ["05", "00", 4, undefined]) {
    assert.equal(visaReattemptLimit({...byCode, responseCode, priorReattemptsIn30Days: 20}), null);
  }
  assert.equal(visaReattemptLimit({...context, requestType: "account_verification"}).rule, "0030640");
  for (const override of [
    {network: "mastercard"}, {rulesEdition: "2025-10-18"}, {category: "1"},
    {sameCredential: false}, {mobilityOrTransport: true}, {mobilityOrTransport: undefined},
    {requestType: "refund"}, {category: undefined, fields: {"39": "04"}},
  ]) {
    assert.equal(visaReattemptLimit({...context, ...override}), null);
  }
  for (const category of [2, 3, 4]) {
    for (const priorReattemptsIn30Days of [undefined, -1, 19, "20", 20.5]) {
      assert.equal(visaReattemptLimit({...context, category, priorReattemptsIn30Days}), null);
    }
    for (const priorReattemptsIn30Days of [20, 21]) {
      const result = visaReattemptLimit({...context, category, priorReattemptsIn30Days});
      assert.equal(result.restriction, "reattempt_limit_reached");
      assert.match(result.source, /visa-rules-public\.pdf#page=547$/);
    }
  }
});

test("Clover distinguishes a completed charge from a transport error", async () => {
  const {normalize} = await import("../examples/js/clover.mjs");
  const charge = {object:"charge", paid:true, captured:true};
  assert.equal(normalize(charge).outcome, "approved");
  assert.equal(normalize(charge,422).ok, false);
});

test("Worldpay distinguishes an accepted action, pending settlement and a 3DS challenge", async () => {
  const { normalize, WorldpayClient } = await import("../examples/js/worldpay.mjs");
  const links = { _links: { "cardPayments:events": { href: "/payments/events/ref" } } };
  const client = new WorldpayClient({ baseUrl: "https://gateway.invalid", transport: () => Response.json(links, {status: 202}) });
  for (const action of ["settle", "refund"]) {
    const result = await client[action]("/action", {});
    assert.equal(result.outcome, "accepted");
    assert.equal(result.ok, false);
    assert.equal(normalize({...links, errorName: "error"}, 202, action).outcome, "unresolved");
    assert.equal(normalize({}, 202, action).outcome, "unresolved");
  }
  assert.equal((await client.payment({})).outcome, "unresolved");
  assert.equal(normalize({ outcome: "Sent for Settlement" }, 201).outcome, "pending");
  assert.equal(normalize({ lastEvent: "sentForSettlement" }).outcome, "pending");
  for (const [code, outcome] of [["3dsChallenged", "authentication_required"], ["sentForSettlement", "pending"]]) {
    const result = normalize({ outcome: code }, 201, "orchestratedPayment");
    assert.deepEqual([result.outcome, result.ok, result.signals], [outcome, false, []]);
    assert.equal(normalize({ outcome: code }, 201).outcome, "unresolved");
  }
});

test("Fiserv scopes Commerce Hub confirmations to the requested operation and preserves IPG declines", async () => {
  const { normalize, FiservClient } = await import("../examples/js/fiserv.mjs");
  for (const status of [200, 400, 402, 422]) {
    assert.equal(normalize({transactionResult: "DECLINED"}, status).outcome, "declined");
  }
  for (const [op, state, status, expected] of [
    ["charge", "AUTHORIZED", 201, "approved"], ["charge", "CAPTURED", 201, "captured"],
    ["capture", "CAPTURED", 200, "captured"], ["capture", "AUTHORIZED", 201, "unresolved"],
    ["void", "AUTHORIZED", 201, "unresolved"], ["void", "CANCELLED", 200, "voided"],
    ["refund", "CAPTURED", 201, "refunded"], ["refund", "CANCELLED", 200, "unresolved"],
    ["void", "CAPTURED", 200, "unresolved"], ["refund", "CAPTURED", 500, "http_error"],
    ["void", "CANCELLED", 422, "http_error"],
    ["charge", undefined, 201, "unresolved"], ["charge", "CAPTURED", 400, "http_error"],
  ]) {
    const client = new FiservClient({baseUrl: "https://gateway.invalid", transport: () => Response.json({
      transactionResult: "APPROVED", gatewayResponse: {transactionState: state}
    }, {status})});
    const result = await client.commerceHub(op, {});
    assert.equal(result.outcome, expected);
    assert.equal(result.ok, ["approved", "captured", "voided", "refunded"].includes(expected));
    assert.deepEqual(result.signals, []);
  }
});

test("J.P. Morgan attaches exact merchant advice to a matched card decline", async () => {
  const { normalize } = await import("../examples/js/jpmorgan.mjs");
  for (const [code, action] of [["03", "stop"], ["21", "stop_recurring"], [21, null], ["99", null]]) {
    const body = {responseStatus: "DENIED", responseCode: "DECLINED_CVV",
      paymentMethodType: {card: {networkResponse: {additionalData: {merchantAdviceCode: code}}}}};
    for (const status of [200, 400, 402, 422]) {
      const result = normalize(body, status);
      assert.deepEqual([result.outcome, result.nextStep, result.stopRecurring], ["declined", "reverify_card", action === "stop_recurring"]);
      assert.deepEqual(result.merchantAdvice, typeof code === "string" ? { code, action } : null);
    }
    assert.equal(normalize(body, 503).merchantAdvice, null);
    assert.equal(normalize({...body, responseStatus: "DECLINED", responseCode: "05"}, 402).stopRecurring, false);
  }
});

test("Stax capture posts once and a failed or waiting charge needs gateway evidence", async () => {
  const { normalize, StaxClient } = await import("../examples/js/stax.mjs");
  let calls = 0;
  const client = new StaxClient({baseUrl: "https://gateway.invalid", transport: (url, init) => {
    calls++;
    assert.equal(url.pathname, "/transaction/ref_1/capture");
    assert.equal(init.method, "POST");
    assert.deepEqual(JSON.parse(init.body), {total: "3.20"});
    return Response.json({success: true, is_captured: 1});
  }});
  assert.equal((await client.capture("ref_1", {total: "3.20"})).outcome, "captured");
  assert.equal((await client.capture("../ref", {})).ok, false);
  assert.equal(calls, 1);
  for (const status of [200, 400, 402, 422]) {
    assert.equal(normalize({success: false, message: "declined"}, status).outcome, "unresolved");
    assert.equal(normalize({success: false, status: "FAILED"}, status).outcome, "failed");
    assert.equal(normalize({success: false, message: "terminalservice.waiting"}, status).outcome, "pending");
  }
  assert.equal(normalize({success: true, is_captured: 0}, 200, "capture").ok, false);
  assert.equal(normalize({success: false}, 503).outcome, "http_error");
});
