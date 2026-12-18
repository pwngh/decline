// Fields a response holds that the provider's catalog has codes for but that no signal was read from (7.6 of the
// homepage spec): named by the key, a catalog name, and its line, never by the value.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { createEngine } from "./engine.ts";
import { leavesOf } from "./locate.ts";
import { read } from "./read.ts";
import { unmapped } from "./unmapped.ts";

const root = new URL("../../../", import.meta.url);
const json = (path: string) => JSON.parse(readFileSync(new URL(path, root), "utf8"));
const engine = createEngine(json("data/catalog.json"), json("clients/operations.json"));

/** The keys not read in a response, where the values at `paths` were read. */
function notRead(response: unknown, processor: string, ...paths: string[]) {
  const reading = read(JSON.stringify(response, null, 2));
  const leaves = leavesOf(reading);
  return unmapped(engine, processor, leaves, leaves.filter(({ path }) => paths.includes(path)).map(({ span }) => span));
}

test("a catalog field with a value that was not read is named by its key and line", () => {
  const response = { transaction: { status: "processor_declined", processorResponseCode: "2001", processorSettlementResponseCode: "4001" } };
  assert.deepEqual(notRead(response, "braintree", "$.transaction.status", "$.transaction.processorResponseCode"), [
    { key: "processorSettlementResponseCode", line: 5, readBy: [{ provider: "braintree", api: "node", field: "processorSettlementResponseCode" }] },
  ]);
});

test("an empty value, a key the provider's catalog does not name and a value deeper than 8 levels are left out", () => {
  const response = {
    cvvResponseCode: null,
    avsErrorResponseCode: "",
    avsPostalCodeResponseCode: false,
    firstName: "Ada",
    decline_code: "lost_card",
    a: { b: { c: { d: { e: { f: { g: { h: { merchantAdviceCode: "21" } } } } } } } },
  };
  assert.deepEqual(notRead(response, "braintree"), []);
});

test("at most 12 are named, in the text's order", () => {
  const response = Array.from({ length: 14 }, (_, i) => ({ merchantAdviceCode: String(i + 10) }));
  const found = notRead(response, "braintree");
  assert.equal(found.length, 12);
  assert.deepEqual(found.slice(0, 2).map(({ line }) => line), [3, 6]);
});
