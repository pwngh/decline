// Catalog codes near a value the catalog does not have (7.6 of the homepage spec), over the repository's catalog: by
// spelling within one edit for short codes and two for longer ones, then by how far apart they are as numbers, and
// none for a value the strict rule refuses. And the code one edit away from a typed code that the most fields have.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { createEngine } from "./engine.ts";
import { didYouMean, distance, nearest } from "./nearest.ts";
import type { Engine } from "./run.ts";

const root = new URL("../../../", import.meta.url);
const json = (path: string) => JSON.parse(readFileSync(new URL(path, root), "utf8"));
const engine = createEngine(json("data/catalog.json"), json("clients/operations.json"));
const codes = (found: { code: string }[]) => found.map(({ code }) => code);

test("Braintree 3001 is nearest 3000, with its reason, next step and row", () => {
  const [first, ...others] = nearest(engine, "braintree|node|processorResponseCode", "3001", "[0-9]{4}");
  assert.deepEqual(first, {
    code: "3000",
    reason: "processing_error",
    action: "check_status_first",
    rowId: "code:braintree:node:processorResponseCode:3000",
    why: "spelling",
    distance: 1,
  });
  // Codes one edit away, nearest as numbers first.
  assert.deepEqual(codes(others), ["2001", "1001"]);
});

test("a misspelt code is nearest the code it misspells", () => {
  assert.deepEqual(codes(nearest(engine, "stripe|v1|error.decline_code", "insuficient_funds", "[a-z]+(?:_[a-z]+)*")), ["insufficient_funds"]);
  // A short code is allowed one edit, and swapped neighbours are one.
  assert.deepEqual(codes(nearest(engine, "braintree|node|merchantAdviceCode", "29", "[0-9]{2}")), ["28", "27", "26"]);
  assert.equal(distance("insufficinet_funds", "insufficient_funds", 2), 1);
  assert.equal(distance("INSUFFICIENT", "insufficient", 2), 0);
});

test("a digit code with nothing near its spelling gets the nearest code below or above it", () => {
  const found = nearest(engine, "braintree|node|processorResponseCode", "5555", "[0-9]{4}");
  assert.deepEqual(found.map(({ code, why, distance: apart }) => [code, why, apart]), [
    ["2055", "spelling", 2],
    ["3000", "numeric", 2555],
  ]);
});

test("a range's first or last code counts when it is nearer than any code", () => {
  const row = { code: "100", reason: "payment_declined", baseAction: "contact_customer" };
  const small = {
    catalog: { entriesByScope: { "p|a|f": { exact: { "050": { ...row, code: "050" } }, ranges: [{ ...row, codeRange: { first: "100", last: "199" } }] } } },
    scopes: ["p|a|f"],
  } as unknown as Engine;
  assert.deepEqual(nearest(small, "p|a|f", "205").map(({ code, why, rowId }) => [code, why, rowId]), [["199", "range", "code:p:a:f:100"]]);
  assert.deepEqual(codes(nearest(small, "p|a|f", "090")), ["050", "100"]);
});

test("a value the strict rule refuses gets no codes", () => {
  for (const value of ["tok_private_test", "Ada Quillfeather", "4111111111111111"]) {
    assert.deepEqual(nearest(engine, "stripe|v1|error.code", value), [], value);
    assert.equal(didYouMean(engine, value), undefined, value);
  }
  // Nor one that does not fit its field's pattern.
  assert.deepEqual(nearest(engine, "braintree|node|processorResponseCode", "300", "[0-9]{4}"), []);
});

test("a typed code one edit from a catalog code is offered the one the most fields have", () => {
  assert.deepEqual(didYouMean(engine, "20O1"), { code: "2001", fields: 3 });
  assert.deepEqual(didYouMean(engine, "insuficient_funds"), { code: "insufficient_funds", fields: 2 });
  assert.equal(didYouMean(engine, "qqqqq"), undefined);
});

test("each unknown value takes at most 5 ms", () => {
  nearest(engine, "braintree|node|processorResponseCode", "3001", "[0-9]{4}");
  const start = performance.now();
  for (let i = 0; i < 20; i++) nearest(engine, "stripe|v1|error.decline_code", "insuficient_funds");
  assert.ok((performance.now() - start) / 20 < 5);
});
