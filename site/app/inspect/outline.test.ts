// The rows of the box's settled view in Matched only (2.x and 7.8 of the homepage spec): the lines that hold the values
// read, the lines around them that open and close their objects and arrays, and one fold row for each run of others.
import assert from "node:assert/strict";
import { test } from "node:test";
import { leavesOf } from "./locate.ts";
import { outline } from "./outline.ts";
import { read } from "./read.ts";

/** The rows for a text, where the values at `paths` were read, each as the signal of its place in the list. */
function rows(text: string, ...paths: string[]) {
  const reading = read(text);
  const leaves = leavesOf(reading);
  return outline(reading, text, paths.map((path, signal) => ({ leaf: leaves.find((leaf) => leaf.path === path)!, signal })));
}

test("the lines around a value read stay, and each run of other lines folds, named by its keys", () => {
  const text = JSON.stringify({ id: "x", transaction: { status: "processor_declined", amount: "10.00", currency: "USD", processorResponseCode: "2001" }, kind: "y" }, null, 2);
  assert.deepEqual(rows(`${text}\n`, "$.transaction.processorResponseCode"), [
    { line: 1, kind: "ancestor" },
    { line: 2, kind: "fold", fold: { from: 2, to: 2, keys: ["id"], more: 0 } },
    { line: 3, kind: "ancestor" },
    { line: 4, kind: "fold", fold: { from: 4, to: 6, keys: ["status", "amount", "currency"], more: 0 } },
    { line: 7, kind: "matched", signal: 0 },
    { line: 8, kind: "close" },
    { line: 9, kind: "fold", fold: { from: 9, to: 9, keys: ["kind"], more: 0 } },
    { line: 10, kind: "close" },
  ]);
});

test("a fold row names the keys of its outermost level once each, and none Scrub PII masks", () => {
  const text = JSON.stringify({ customer: { firstName: "Ada", email: "a@b.c" }, "ada@example.com": 1, code: "2001" }, null, 2);
  assert.deepEqual(rows(text, "$.code")[1], { line: 2, kind: "fold", fold: { from: 2, to: 6, keys: ["customer"], more: 1 } });
  const list = JSON.stringify({ items: [{ code: "a", x: 1 }, { code: "b", y: 2 }, { code: "2001" }] }, null, 2);
  assert.deepEqual(rows(list, "$.items[2].code")[2], { line: 3, kind: "fold", fold: { from: 3, to: 10, keys: ["code", "x", "y"], more: 0 } });
});

test("a line that holds a value read is a matched line, whatever else it holds", () => {
  assert.deepEqual(rows('{"a": {"code": "2001"}, "b": 1}', "$.a.code"), [{ line: 1, kind: "matched", signal: 0 }]);
});

test("members pasted without their braces fold and match the same way", () => {
  const text = '"status": "processor_declined",\n"id": "x",\n"processorResponseCode": "2001"';
  assert.deepEqual(rows(text, "$.processorResponseCode"), [
    { line: 1, kind: "fold", fold: { from: 1, to: 2, keys: ["status", "id"], more: 0 } },
    { line: 3, kind: "matched", signal: 0 },
  ]);
});
