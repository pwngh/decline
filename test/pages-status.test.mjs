import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import test from "node:test";
import { decline, lookup, processors } from "@pwngh/decline";
import { routePayment } from "../docs/examples/route-payment.mjs";
import { lookupStripeFailure } from "../docs/examples/stripe-webhook.mjs";

test("each published Authorize.net status matches the public client", async () => {
  const field = "transactionResponse.responseCode";
  const directory = new URL(`../docs/v1/authorize.net/json/${field}/`, import.meta.url);
  const profile = processors().find(({ processor, api }) => processor === "authorize.net" && api === "json");
  const codes = await readdir(directory);
  assert.equal(codes.length, profile.fields[field]);
  assert.ok(codes.includes("4"), "the documented URL must exist");
  for (const code of codes) {
    const file = new URL(`${code}/index.json`, directory);
    const response = JSON.parse(await readFile(file, "utf8"));
    assert.equal(response.code, code);
    assert.ok(response.sources.length > 0);
    assert.deepEqual(response, decline.authorizeNet.status({ code }));
  }
});

test("the copyable JSON example links each source and retains the exact response text", async () => {
  const page = await readFile(new URL("../docs/usage.html", import.meta.url), "utf8");
  const [, block] = page.match(/id="lookup-result"[\s\S]*?<pre><code>([\s\S]*?)<\/code>/);
  const entry = decline.authorizeNet.status({ code: "4" });
  const escapeText = text => text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
  const links = [...block.matchAll(/<a ([^>]+)>([^<]*)<\/a>/g)];
  assert.deepEqual(links.map(([, , text]) => text), entry.sources.map(s => escapeText(s.url)));
  for (const [, attributes, url] of links) {
    assert.ok(attributes.includes(`href="${url}"`));
    assert.ok(attributes.includes('target="_blank"'));
    assert.ok(attributes.includes('rel="noopener noreferrer"'));
  }
  assert.equal(block.replace(/<[^>]+>/g, ""), escapeText(JSON.stringify(entry, null, 2)));
});

test("the guide handles invalid and unmapped lookups separately from a held payment", async () => {
  const app = {
    fixLookupInput: () => "fix input",
    reviewUnmappedCode: () => "review code",
    checkPaymentStatus: () => "check status",
  };
  assert.equal(await routePayment(decline.authorizeNet.status({ code: 4 }), app), "fix input");
  assert.equal(await routePayment(decline.authorizeNet.status({ code: "04" }), app), "review code");
  assert.equal(await routePayment(decline.authorizeNet.status({ code: "4" }), app), "check status");
});

test("the guide applies the saved-card instruction before routing the transaction", async () => {
  for (const [input, expectedCard, expectedAction] of [
    [{ processor: "iso8583", api: "iso8583tool-spec87ascii", field: "39", code: "41" }, "retire", "stop"],
    [{ processor: "affinipay", api: "chargeio-v1", field: "messages[].code", code: "card_number_incorrect" },
      "reverify", "fix_request"],
  ]) {
    const { promise, resolve } = Promise.withResolvers();
    const calls = [];
    const app = {
      async retireSavedCard() { await promise; calls.push("retire"); },
      async flagCardForVerification() { await promise; calls.push("reverify"); },
      handleOtherAction(payment) { calls.push(payment.baseAction); },
    };
    const routed = routePayment(lookup(input), app);
    assert.deepEqual(calls, []);
    resolve();
    await routed;
    assert.deepEqual(calls, [expectedCard, expectedAction]);
  }
});

test("the guide lets the app select a repeated response field", async () => {
  const field = "transactionResponse.errors[].errorCode";
  const body = { transactionResponse: { errors: [{ errorCode: "153" }, { errorCode: "155" }] } };
  const result = decline.authorizeNet.transaction(body, { field });
  const diagnostic = await routePayment(result, { selectResponseMatch: value => value });
  assert.deepEqual(diagnostic, { error: "multiple_matches", field, count: 2 });
});

test("the copyable Stripe SDK example reads only the failed PaymentIntent’s last error", async () => {
  const page = await readFile(new URL("../docs/usage.html", import.meta.url), "utf8");
  const source = await readFile(new URL("../docs/examples/stripe-webhook.mjs", import.meta.url), "utf8");
  const [, block] = page.match(/id="official-sdks"[\s\S]*?<pre><code>([\s\S]*?)<\/code>/);
  assert.equal(block.replace(/<[^>]+>/g, ""), source.trimEnd());

  const eventWithError = error => ({
    type: "payment_intent.payment_failed",
    data: { object: { object: "payment_intent", last_payment_error: error } },
  });
  assert.equal(lookupStripeFailure({ type: "charge.failed", data: { object: { object: "charge" } } }), null);
  assert.equal(lookupStripeFailure(eventWithError(null)), null);
  const wrongObject = eventWithError({ type: "card_error", code: "card_declined", decline_code: "stolen_card" });
  wrongObject.data.object.object = "charge";
  assert.equal(lookupStripeFailure(wrongObject), null);
  assert.equal(lookupStripeFailure({ type: wrongObject.type, data: { object: null } }), null);
  assert.equal(lookupStripeFailure({ type: wrongObject.type }), null);

  for (const [code, reason, cardStatus] of [
    ["stolen_card", "lost_or_stolen", "retire"],
    ["insufficient_funds", "insufficient_funds", "unknown"],
    ["unmapped_decline", "unknown", undefined],
  ]) {
    const error = { type: "card_error", code: "card_declined", decline_code: code };
    const payment = lookupStripeFailure(eventWithError(error));
    assert.deepEqual(payment, lookup({ processor: "stripe", api: "v1", field: "error.decline_code", code }));
    assert.equal(payment.reason, reason);
    assert.equal(payment.cardStatus, cardStatus);
  }
});

test("usage examples expose field previews for the local variables in each snippet", async () => {
  const page = await readFile(new URL("../docs/usage.html", import.meta.url), "utf8");
  const blocks = [...page.matchAll(/<pre><code>([\s\S]*?)<\/code><\/pre>/g)].map(match => match[1]);
  const targets = [
    ["response: reply", {requestReport: "inspection", cardReport: "optional-inspection"}],
    ["response: err.body", {requestReport: "inspection", result: "lookup"}],
    ['const result = decide({ processor: "nacha"', {result: "field-decision"}],
    ['result = decide({"processor":', {result: "field-decision"}],
    ["$result = decide(", {$result: "field-decision"}],
    ["error: err.raw", {payment: "lookup"}],
    ["err.json_body", {payment: "lookup"}],
    ["getJsonBody())", {$payment: "lookup"}],
    ["const { primaryDecision, stops, report }", {report: "decision-report", primaryDecision: "primary-decision"}],
    ['"affinipay"', {report: "inspection"}],
    ["PlaidError", {failure: "lookup"}],
    ["plaid.core.api_error", {failure: "lookup"}],
    ["failure_url", {state: "lookup", failure: "optional-provider"}],
    ["response: paymentResponse", {primary: "primary", signals: "signals"}],
    ["cases.find", {hold: "hold", payment: "hold-payment"}],
  ];
  for (const [fragment, variables] of targets) {
    const block = blocks.find(html => html.replace(/<[^>]+>/g, "").includes(fragment));
    assert.ok(block, fragment);
    const buttons = [...block.matchAll(/<button [^>]*data-fields="([^"]+)"[^>]*>([^<]+)<\/button>/g)];
    assert.deepEqual(Object.fromEntries(buttons.map(([, kind, name]) => [name, kind])), variables);
    for (const [, kind] of buttons) assert.ok(page.includes(`<template id="fields-${kind}">`));
  }
  const [, preview] = page.match(/<template id="fields-hold-payment">([\s\S]*?)<\/template>/);
  const example = decline.authorizeNet.status({code: "4"});
  for (const field of Object.keys(example)) assert.ok(preview.includes(`<dt><code>${field}</code></dt>`));
});

test("decision field previews describe the returned object at the selected level", async () => {
  const page = await readFile(new URL("../docs/usage.html", import.meta.url), "utf8");
  function preview(kind) {
    return page.split(`<template id="fields-${kind}">`)[1].split("</template>")[0];
  }
  const field = preview("field-decision");
  const decision = decline.decide({processor: "nacha", code: "R24"});
  assert.equal(decision.action, "check_status_first");
  for (const key of Object.keys(decision)) assert.ok(field.includes(`<code>${key}</code>`), key);
  assert.match(field, /reason: &quot;unknown&quot;, dataVersion/);
  for (const key of Object.keys(decision.sources[0])) assert.ok(field.includes(`<code>${key}</code>`), key);
  const invalidField = decline.decide({processor: "nacha", code: "R9999"});
  assert.deepEqual(invalidField, {error: "invalid_input", issue: "invalid_lookup"});
  assert.match(field, /error: &quot;invalid_input&quot;, issue/);
  const invalid = decline.decide({processor: "authorize.net", operation: "transaction", response: null});
  assert.equal(invalid.error, "invalid_input");
  for (const [key, kind] of [["report", "decision-report"], ["primaryDecision", "primary-decision"]]) {
    assert.equal(invalid[key], undefined);
    assert.match(preview(kind), /outer decision returns an error.*<code>undefined<\/code>/);
  }
});
