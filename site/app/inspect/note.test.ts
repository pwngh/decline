// Copy note's text (8.4 of the homepage spec), over the repository's catalog: the first example's note word for word,
// a picked row's, a band's release, the Read line's limit, and fields read without a catalog code named, never valued.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { createEngine } from "./engine.ts";
import { formatLink } from "./link.ts";
import { copyNote, formatNote, noteParts } from "./note.ts";
import { inspectText } from "./run.ts";
import type { BatchView, DecisionView, InspectorView, MatchesView } from "./types.ts";

const root = new URL("../../../", import.meta.url);
const json = (path: string) => JSON.parse(readFileSync(new URL(path, root), "utf8"));
const engine = createEngine(json("data/catalog.json"), json("clients/operations.json"));
const VERSION = engine.catalog.dataVersion;
const ORIGIN = "https://example.test";

function decision(found: InspectorView) {
  assert.equal(found.kind, "decision", JSON.stringify(found).slice(0, 300));
  return found as DecisionView;
}

const read = (response: unknown, operation = "") => decision(inspectText(engine, { text: JSON.stringify(response, null, 2), operation }));
const link = (view: DecisionView, tab = "Summary") => view.share && formatLink(view.share, { tab, base: "/decline/" }, ORIGIN);
const note = (view: DecisionView) => formatNote(view.note!, link(view));
const first = () => read({ processorResponseCode: "2001", merchantAdviceCode: "21" }, "braintree transaction");

function picked(code: string, processor: string, field: string) {
  const list = inspectText(engine, { text: code, operation: "" }) as MatchesView;
  const row = list.matches.find((match) => match.processor === processor && match.field === field)!;
  return decision(inspectText(engine, { text: code, operation: "", pick: row.id }));
}

test("the first example's note is the spec's, word for word", () => {
  assert.equal(
    note(first()).text,
    [
      "Insufficient funds · `2001` · Braintree / transaction",
      "> STOP_RECURRING · `21` (adds to `2001`, from `merchantAdviceCode`): Stop the recurring payment covered by this Mastercard instruction. Identify the corresponding billing arrangement before changing its scheduled payments.",
      "Next step: Contact the customer about the payment or authorization.",
      "Read: `processorResponseCode` 2001 (insufficient_funds), `merchantAdviceCode` 21 (payment_stopped)",
      `decline ${VERSION} · ${ORIGIN}/decline/#receipt=1&p=braintree&o=transaction&f=processorResponseCode:2001&f=merchantAdviceCode:21&t=summary&c=${VERSION}`,
    ].join("\n"),
  );
});

test("the HTML note quotes each band and marks each code, with its link's ampersands escaped", () => {
  const { html } = note(first());
  assert.equal(html.slice(0, html.indexOf("</p>") + 4), "<p>Insufficient funds · <code>2001</code> · Braintree / transaction</p>");
  assert.match(html, /<blockquote>STOP_RECURRING · <code>21<\/code> \(adds to <code>2001<\/code>, from <code>merchantAdviceCode<\/code>\): Stop /);
  assert.match(html, /<p>Next step: Contact the customer about the payment or authorization\.<\/p>/);
  assert.match(html, /#receipt=1&#38;p=braintree&#38;o=transaction&#38;/);
  assert.doesNotMatch(html.replace(/<\/?(p|blockquote|code)>/g, ""), /[<>]/);
});

test("an example's note, made when Copy note is pressed, is the note its read made", () => {
  const { note: made, ...example } = first();
  assert.deepEqual(noteParts(example, example.share!.version), made);
  const copied: unknown[] = [];
  copyNote(example, link(example), (...args) => void copied.push(...args));
  assert.equal(copied[0], note(first()).text);
  assert.equal(copied[1], "Note copied.");
  assert.equal(typeof copied[2], "function");
});

test("a picked row's note is headed by its field's outcome, and links to the row", () => {
  const view = picked("21", "braintree", "merchantAdviceCode");
  const lines = note(view).text.split("\n");
  assert.equal(lines[0], "Payment stopped · `21` · Braintree · node / merchantAdviceCode");
  // A stop of its own says what to do in its band, so there is no next step.
  assert.match(lines[1]!, /^> STOP_RECURRING · `21`: Stop the recurring payment/);
  assert.equal(lines[2], "Read: `merchantAdviceCode` 21 (payment_stopped)");
  assert.equal(lines.at(-1), `decline ${VERSION} · ${ORIGIN}/decline/#receipt=1&p=braintree&a=node&r=merchantAdviceCode:21&t=summary&c=${VERSION}`);
  assert.equal(lines.length, 4);
});

test("a band whose field arrived in a release says which", () => {
  const view = read({ error: { type: "card_error", code: "card_declined", decline_code: "insufficient_funds", advice_code: "do_not_try_again" } }, "stripe error");
  const [band] = view.note!.bands;
  assert.equal(
    band,
    "STOP · `do_not_try_again` (adds to `insufficient_funds`, from `error.advice_code`): Stop this transaction. Do not use the same card again for it. This advice requires decline 0.74.0 or later.",
  );
});

test("the Read line names six fields, then how many more", () => {
  const errors = Array.from({ length: 7 }, () => ({ errorCode: "2" }));
  const view = read({ transactionResponse: { responseCode: "2", errors } }, "authorize.net transaction");
  const { read: fields, more } = view.note!;
  assert.equal(fields.length, 6);
  assert.equal(more, 2);
  assert.equal(fields[1], "`transactionResponse.errors[].errorCode` 2 · Item 1 (payment_declined)");
  assert.match(note(view).text, /\(payment_declined\), \+2 more\n/);
});

test("a field read without a catalog code is named, never its value", () => {
  const cases: [unknown, string, string, string][] = [
    [{ error: { decline_code: "lost_card", code: "tok_private_test" } }, "", "tok_private_test", "`error.code` (a value not in the catalog)"],
    [{ response_code: "20051", status: "Ada Quillfeather" }, "", "Ada Quillfeather", "`status` (a value not in the catalog)"],
    [{ processorResponseCode: "4111111111111111" }, "braintree transaction", "4111111111111111", "`processorResponseCode` (a value the library does not accept)"],
    [{ processorResponseCode: "3001", merchantAdviceCode: "21" }, "braintree transaction", "3001", "`processorResponseCode` (a value not in the catalog)"],
  ];
  for (const [response, operation, secret, named] of cases) {
    const view = read(response, operation);
    const { text, html } = note(view);
    assert.ok(text.includes(named), text);
    assert.ok(!text.includes(secret) && !html.includes(secret), text);
  }
});

test("a note with no catalog code has no link, and still names the catalog", () => {
  const view = read({ processorResponseCode: "3001" }, "braintree transaction");
  assert.equal(view.share, undefined);
  assert.equal(
    note(view).text,
    ["No catalog match · Braintree / transaction", "Read: `processorResponseCode` (a value not in the catalog)", `decline ${VERSION}`].join("\n"),
  );
  assert.equal(note(read({ foo: "bar" }, "braintree transaction")).text, `No catalog match · Braintree / transaction\ndecline ${VERSION}`);
});

test("each event carries the note it has when read alone, one with no catalog code too", () => {
  const attempts = [{ status: "processor_declined", processorResponseCode: "2001", merchantAdviceCode: "21" }, { processorResponseCode: "zq7v" }];
  const batch = inspectText(engine, { text: JSON.stringify(attempts, null, 2), operation: "" }) as BatchView;
  assert.equal(batch.kind, "batch");
  const events = batch.events.map(({ view }) => decision(view));
  assert.deepEqual(events.map((view) => view.note), attempts.map((attempt) => read(attempt).note));
  // With no catalog code there is no link, and the note still names the catalog.
  assert.equal(events[1]!.share, undefined);
  assert.equal(note(events[1]!).text.split("\n").at(-1), `decline ${VERSION}`);
});
