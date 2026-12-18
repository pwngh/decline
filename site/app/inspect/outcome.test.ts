// The words a decision is summed up in, over views the library makes from the repository's catalog.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { createEngine } from "./engine.ts";
import { headline, matchedLine, outcomeLine, statusFor, unloaded } from "./outcome.ts";
import { inspectText } from "./run.ts";
import type { DecisionView } from "./types.ts";

const root = new URL("../../../", import.meta.url);
const json = (path: string) => JSON.parse(readFileSync(new URL(path, root), "utf8"));
const engine = createEngine(json("data/catalog.json"), json("clients/operations.json"));
const read = (response: unknown, operation = "") => inspectText(engine, { text: JSON.stringify(response), operation });

function decision(response: unknown, operation = "") {
  const view = read(response, operation);
  assert.equal(view.kind, "decision");
  return view as DecisionView;
}

test("a response with a stop names the outcome, then each stop", () => {
  const view = decision({ processorResponseCode: "2001", merchantAdviceCode: "21" }, "braintree transaction");
  assert.equal(headline(view), "Insufficient funds");
  assert.equal(outcomeLine(view), "Insufficient funds · Stop recurring 21");
  assert.equal(matchedLine(view), "Braintree · matched processorResponseCode 2001, merchantAdviceCode 21");
});

test("a retired card is named after the outcome", () => {
  const view = decision({ error: { type: "card_error", code: "card_declined", decline_code: "stolen_card" } }, "stripe error");
  assert.equal(outcomeLine(view), "Lost or stolen · Retire card stolen_card");
});

test("values without a catalog entry are counted, never shown", () => {
  const view = decision({ error: { decline_code: "lost_card", code: "tok_private_test" } }, "stripe error");
  assert.equal(matchedLine(view), "Stripe · matched error.decline_code lost_card · 1 field without a catalog entry");
  assert.ok(!outcomeLine(view).includes("tok_private_test"));
});

test("a field decision has one line", () => {
  const view = inspectText(engine, { text: "", operation: "", pick: "code:braintree:node:processorResponseCode:2001" });
  assert.equal(view.kind, "decision");
  assert.equal(outcomeLine(view as DecisionView), "Insufficient funds");
});

test("the status is quiet where a receipt or list states the outcome, and shows otherwise", () => {
  const view = decision({ transactionResponse: { responseCode: "4" } }, "authorize.net transaction");
  assert.deepEqual(statusFor(view), { text: "Held for review", quiet: true });
  assert.deepEqual(statusFor(view, true), { text: "Example: Held for review", quiet: true });
  assert.deepEqual(statusFor(inspectText(engine, { text: "2001", operation: "" })), { text: "3 matching fields. Choose one.", quiet: true });
  const choice = read({ ErrorResponse: { messages: { resultCode: "Error", message: { code: "E00007" } } } });
  assert.deepEqual(statusFor(choice), { text: "This response fits more than one operation.", quiet: false });
  assert.deepEqual(statusFor(inspectText(engine, { text: "{", operation: "" })), { text: "This JSON stops early.", quiet: false });
});

test("a failed load says whether the browser is offline", (context) => {
  const online = Object.getOwnPropertyDescriptor(globalThis.navigator, "onLine");
  context.after(() => {
    if (online) Object.defineProperty(globalThis.navigator, "onLine", online);
    else delete (globalThis.navigator as { onLine?: boolean }).onLine;
  });
  Object.defineProperty(globalThis.navigator, "onLine", { value: true, configurable: true });
  assert.deepEqual(unloaded(), {
    kind: "message",
    text: "The catalog could not be loaded. Check your connection and try again.",
    reason: "catalog",
    retry: true,
  });
  Object.defineProperty(globalThis.navigator, "onLine", { value: false, configurable: true });
  assert.equal(unloaded().reason, "offline");
});

test("every published provider response settles with a status that states its outcome", () => {
  const cases: { name: string; body: unknown }[] = json("test/provider-responses.json");
  assert.ok(cases.length > 100);
  for (const { name, body } of cases) {
    const view = read(body);
    const status = statusFor(view);
    assert.ok(status.text, name);
    if (view.kind !== "decision") continue;
    assert.deepEqual(status, { text: outcomeLine(view), quiet: true }, name);
    assert.ok(status.text.startsWith(headline(view)), name);
    assert.ok(matchedLine(view).startsWith(`${view.provider.name} · `), name);
  }
});
