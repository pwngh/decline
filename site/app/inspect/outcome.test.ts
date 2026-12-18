// The words a decision is summed up in, over views the library makes from the repository's catalog.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { createEngine } from "./engine.ts";
import {
  bandsOf,
  headline,
  matchedLine,
  outcomeLine,
  parseMessage,
  repairNotes,
  staffTextOf,
  statusFor,
  unloaded,
  versionNote,
} from "./outcome.ts";
import { inspectText } from "./run.ts";
import type { DecisionView, ParseError } from "./types.ts";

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

test("each band says what it does, and a stop beside the primary outcome names the code it adds a stop to", () => {
  const lost = decision(
    { status: "processor_declined", processorResponseCode: "2012", processorResponseType: "hard_declined", merchantAdviceCode: "21" },
    "braintree transaction",
  );
  const bands = bandsOf(lost);
  assert.deepEqual(
    bands.map(({ kind, label, adds }) => ({ kind, label, adds })),
    [
      { kind: "stop", label: "STOP · 2012", adds: undefined },
      { kind: "stop", label: "STOP · hard_declined", adds: "2012" },
      { kind: "stop_recurring", label: "STOP_RECURRING · 21", adds: "2012" },
    ],
  );
  // The primary's own band gives the decision's advice for staff, the others their own entry's text.
  assert.equal(bands[0]!.text, staffTextOf(lost));
  assert.notEqual(bands[1]!.text, staffTextOf(lost));
  const paused = bandsOf(decision({ topic: "customer_suspended" }, "dwolla event"));
  assert.deepEqual(
    paused.map(({ kind, label, adds }) => ({ kind, label, adds })),
    [{ kind: "pause", label: "PAUSE_CUSTOMER_TRANSFERS · customer_suspended", adds: undefined }],
  );
  const retired = bandsOf(decision({ errors: [{ code: "CARD_DECLINED" }, { code: "CARD_EXPIRED" }] }, "square error"));
  assert.deepEqual(
    retired.map(({ kind, label, adds }) => ({ kind, label, adds })),
    [{ kind: "retire", label: "RETIRE CARD · CARD_EXPIRED · Item 2", adds: undefined }],
  );
});

test("a band whose field arrived in a release names it", () => {
  const advice = decision(
    { error: { type: "card_error", code: "card_declined", decline_code: "insufficient_funds", advice_code: "do_not_try_again" } },
    "stripe error",
  );
  assert.deepEqual(
    bandsOf(advice).map(({ label, adds, addedIn }) => ({ label, adds, addedIn })),
    [{ label: "STOP · do_not_try_again", adds: "insufficient_funds", addedIn: "0.74.0" }],
  );
  assert.equal(versionNote("0.74.0"), "This advice requires decline 0.74.0 or later. Check the installed dataVersion.");
  const example = decision({ processorResponseCode: "2001", merchantAdviceCode: "21" }, "braintree transaction");
  assert.equal(bandsOf(example)[0]!.addedIn, undefined);
});

test("the status is quiet where a receipt or list states the outcome, and shows otherwise", () => {
  const view = decision({ transactionResponse: { responseCode: "4" } }, "authorize.net transaction");
  assert.deepEqual(statusFor(view), { text: "Held for review", quiet: true });
  assert.deepEqual(statusFor(view, true), { text: "Example: Held for review", quiet: true });
  assert.deepEqual(statusFor(inspectText(engine, { text: "2001", operation: "" })), { text: "3 matching fields. Choose one.", quiet: true });
  const choice = read({ ErrorResponse: { messages: { resultCode: "Error", message: { code: "E00007" } } } });
  assert.deepEqual(statusFor(choice), { text: "This response fits more than one operation.", quiet: false });
  assert.deepEqual(statusFor(inspectText(engine, { text: "{", operation: "" })), {
    text: "This JSON stops early, before its first field.",
    quiet: false,
  });
});

test("JSON that cannot be read is named by a place and kinds of token", () => {
  const error: ParseError = {
    line: 12,
    column: 7,
    offset: 200,
    expected: "a comma or a closing brace",
    found: "a string",
    open: 0,
    closable: false,
  };
  assert.equal(parseMessage(error), "This JSON does not parse at line 12, column 7: expected a comma or a closing brace, found a string.");
  const early: ParseError = { ...error, found: "the end of the text", expected: "a value", open: 1, closable: true };
  assert.equal(parseMessage(early), "This JSON stops early: 1 bracket is still open at the end.");
  assert.equal(parseMessage({ ...early, open: 2 }), "This JSON stops early: 2 brackets are still open at the end.");
  assert.equal(parseMessage({ ...early, closable: false }), "This JSON stops early, before its first field.");
  const view = inspectText(engine, { text: '{"error": {"decline_code": "do_not_honor"}', operation: "" });
  assert.deepEqual(statusFor(view), { text: "This JSON stops early: 1 bracket is still open at the end.", quiet: false });
});

test("the receipt notes say how the text was read, by kinds and lines", () => {
  assert.deepEqual(repairNotes(), []);
  assert.deepEqual(
    repairNotes([
      { kind: "single-quote", count: 4, lines: [2, 3] },
      { kind: "trailing-comma", count: 2, lines: [4, 9] },
      { kind: "closed-brackets", count: 1, lines: [] },
    ]),
    ["Read with 1 bracket closed at the end.", "Read leniently: trailing commas on lines 4 and 9; single quotes."],
  );
  assert.deepEqual(
    repairNotes([
      { kind: "curl", count: 1, lines: [1] },
      { kind: "comment", count: 8, lines: [1, 2, 3, 4, 5, 6, 7, 8] },
      { kind: "unquoted-key", count: 1, lines: [3] },
      { kind: "quoted-code", count: 1, lines: [1] },
    ]),
    ["Read leniently: a curl command; comments on lines 1, 2, 3, 4, 5 and 3 more; an unquoted field name."],
  );
  const view = inspectText(engine, { text: "{'error': {'decline_code': 'do_not_honor',},}", operation: "" });
  assert.equal(view.kind, "decision");
  assert.deepEqual(repairNotes((view as DecisionView).repairs), ["Read leniently: trailing commas on line 1; single quotes."]);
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
