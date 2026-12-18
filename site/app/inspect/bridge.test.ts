// Which Side by side pair a decision matches, over decisions the library makes from the repository's catalog.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { rowId } from "../content/catalog.ts";
import { PAIR_ROWS } from "./bridge.ts";
import { createEngine } from "./engine.ts";
import { inspectText } from "./run.ts";

const root = new URL("../../../", import.meta.url);
const json = (path: string) => JSON.parse(readFileSync(new URL(path, root), "utf8"));
const engine = createEngine(json("data/catalog.json"), json("clients/operations.json"));

const pair = (name: string) => PAIR_ROWS.findIndex(({ title }) => title === name);
const [HELD, RECURRING, LOST, ACH] = ["Held for review", "Recurring stop", "Lost or stolen", "Unauthorized ACH"].map(pair);

/** The pair of a response read as the box reads it, or of a row loaded as search loads it. */
function pairOf(response: object | string, operation: string) {
  const view =
    typeof response === "string"
      ? inspectText(engine, { text: "", operation: "", load: response })
      : inspectText(engine, { text: JSON.stringify(response), operation });
  assert.equal(view.kind, "decision");
  return view.kind === "decision" ? view.pair : undefined;
}

test("a primary reason matches the pair whose rows have it", () => {
  assert.equal(pairOf({ transactionResponse: { responseCode: "4" } }, "authorize.net transaction"), HELD);
  assert.equal(pairOf({ processorResponseCode: "2012" }, "braintree transaction"), LOST);
  assert.equal(pairOf({ returnCode: "R10" }, "nacha returnEntry"), ACH);
  // A stop payment order shares the recurring rows' reason.
  assert.equal(pairOf({ returnCode: "R08" }, "nacha returnEntry"), RECURRING);
});

test("a stop for recurring payments matches the recurring pair, whatever the primary reason", () => {
  assert.equal(pairOf({ processorResponseCode: "2001", merchantAdviceCode: "21" }, "braintree transaction"), RECURRING);
  assert.equal(pairOf({ merchantAdviceCode: "21" }, "braintree transaction"), RECURRING);
  // A revoked authorization for recurring debits has another reason and the same stop.
  assert.equal(pairOf({ returnCode: "R07" }, "nacha returnEntry"), RECURRING);
});

test("a base action alone matches no pair", () => {
  // Suspected fraud stops the attempt, as the lost or stolen rows do, and is no lost card.
  const fraud = { error: { type: "card_error", code: "card_declined", decline_code: "fraudulent" } };
  assert.equal(pairOf(fraud, "stripe error"), undefined);
  // Insufficient funds with advice not to try again carries a plain stop.
  const advice = { error: { type: "card_error", code: "card_declined", decline_code: "insufficient_funds", advice_code: "do_not_try_again" } };
  assert.equal(pairOf(advice, "stripe error"), undefined);
  const honor = { error: { type: "card_error", code: "card_declined", decline_code: "do_not_honor" } };
  assert.equal(pairOf(honor, "stripe error"), undefined);
});

test("every row of a pair loads into a receipt that matches its pair", () => {
  for (const [index, { rows }] of PAIR_ROWS.entries()) {
    for (const [processor, api, field, code] of rows) {
      assert.equal(pairOf(rowId(processor, api, field, code), ""), index, `${processor} ${field} ${code}`);
    }
  }
});
