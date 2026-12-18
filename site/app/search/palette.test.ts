// Search's suggestions: which instructions, providers, operations and codes a query offers, over a few rows.
import type { BaseAction } from "@pwngh/decline";
import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { edits, suggest } from "./palette.ts";
import type { SearchRecord } from "./search.ts";

function record(processor: string, display: string, code: string, action: BaseAction): SearchRecord {
  return {
    processor,
    api: "api",
    field: "field",
    code,
    reason: "insufficient_funds",
    meaning: "",
    action,
    audience: "customer",
    kind: "payment_decline",
    card: "unknown",
    display,
    path: `providers/${processor}/`,
    anchor: `code:${processor}:api:field:${code}`,
    codeWords: code.toLowerCase(),
    reasonWords: "insufficient funds",
    meaningWords: "",
  };
}

const RECORDS = [
  record("braintree", "Braintree", "2001", "contact_customer"),
  record("braintree", "Braintree", "21", "stop_recurring"),
  record("worldpay", "Worldpay", "21", "stop_recurring"),
  record("stripe", "Stripe", "2001", "contact_customer"),
  record("adyen", "Adyen", "2001", "contact_customer"),
  record("nacha", "Nacha ACH", "R10", "treat_as_dispute"),
  record("nacha", "Nacha ACH", "R01", "ask_new_bank"),
  record("dwolla", "Dwolla", "R10", "treat_as_dispute"),
  record("stripe", "Stripe", "lost_card", "stop"),
  record("stripe", "Stripe", "card_declined", "ask_new_card"),
];
const OPERATIONS = [
  { value: "braintree transaction", label: "Braintree / transaction" },
  { value: "dwolla event", label: "Dwolla / event" },
  { value: "dwolla failure", label: "Dwolla / failure" },
  { value: "dwolla transfer", label: "Dwolla / transfer" },
];
const labels = (query: string, operations = OPERATIONS, found = 1) => suggest(RECORDS, query, operations, found).map(({ label }) => label);

describe("edits", () => {
  test("counts a letter added, dropped, changed or swapped as one", () => {
    assert.equal(edits("2001", "2001"), 0);
    assert.equal(edits("20O1", "2001"), 1);
    assert.equal(edits("201", "2001"), 1);
    assert.equal(edits("20011", "2001"), 1);
    assert.equal(edits("lost_crad", "lost_card"), 1);
    assert.equal(edits("R1O", "R10"), 1);
    assert.equal(edits("abc", "xyz"), 3);
  });

  test("measures to the start of a name when asked", () => {
    assert.equal(edits("braintre", "braintree", true), 0);
    assert.equal(edits("brantree", "braintree", true), 1);
    assert.equal(edits("braintre", "braintree"), 1);
  });
});

describe("suggest", () => {
  test("offers a filter for the instruction a query spells", () => {
    const [first] = suggest(RECORDS, "stop recurring", [], 1);
    assert.deepEqual(first, { kind: "instruction", label: "Filter by STOP_RECURRING · 2 codes", query: "baseAction:stop_recurring" });
    for (const query of ["STOP_RECURRING", "stop recurr", "recurring", "stop recuring", "stoprecurring"]) {
      assert.deepEqual(labels(query, []), ["Filter by STOP_RECURRING · 2 codes"], query);
    }
  });

  test("names the closest instruction first", () => {
    assert.deepEqual(labels("stop", []), ["Filter by STOP · 1 code", "Filter by STOP_RECURRING · 2 codes"]);
  });

  test("offers a provider's codes, and on the homepage its operations for the box", () => {
    assert.deepEqual(suggest(RECORDS, "braintre", OPERATIONS, 0), [
      { kind: "provider", label: "Filter by Braintree · 2 codes", query: "processor:braintree" },
      { kind: "read-as", label: "Read as Braintree / transaction", operation: "braintree transaction" },
    ]);
    assert.deepEqual(labels("brantree", []), ["Filter by Braintree · 2 codes"]);
    assert.deepEqual(labels("nacha", []), ["Filter by Nacha ACH · 2 codes"]);
  });

  test("offers three at most", () => {
    assert.deepEqual(labels("dwolla"), ["Filter by Dwolla · 1 code", "Read as Dwolla / event", "Read as Dwolla / failure"]);
  });

  test("offers the code one edit away that the most fields use, when the query found nothing", () => {
    assert.deepEqual(suggest(RECORDS, "20O1", [], 0), [{ kind: "did-you-mean", label: "Did you mean 2001?", query: "2001" }]);
    assert.deepEqual(labels("R1O", [], 0), ["Did you mean R10?"]);
    assert.deepEqual(labels("lost_crad", [], 0), ["Did you mean lost_card?"]);
    assert.deepEqual(labels("20O1", [], 3), []);
    assert.deepEqual(labels("9999", [], 0), []);
  });

  test("offers nothing for short queries, chosen filters or words that name nothing", () => {
    for (const query of ["", "21", "st", "processor:braintree stop", "insufficient funds", "zzzz"]) {
      assert.deepEqual(labels(query, OPERATIONS, 1), [], query);
    }
  });

  test("lets short queries match only exactly", () => {
    assert.deepEqual(labels("ach", []), []);
    assert.deepEqual(labels("ady", []), ["Filter by Adyen · 1 code"]);
    assert.deepEqual(labels("adt", []), []);
  });
});
