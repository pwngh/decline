// What Scrub PII masks in the box's settled view (7.8 of the homepage spec): values read as signals by the catalog or
// the strict rule, every other value by its shape and its key, and keys a detector trips.
import assert from "node:assert/strict";
import { test } from "node:test";
import { leavesOf } from "./locate.ts";
import { read } from "./read.ts";
import { keyPath, maskedKey, scrub, type Kept } from "./scrub.ts";

/** The values and keys of a response that Scrub PII masks, as the text writes them. `keep` says, by path, which values
 * read as signals are kept. */
function masked(response: unknown, keep: Record<string, boolean> = {}, operation?: string) {
  const text = JSON.stringify(response, null, 2);
  const reading = read(text);
  const leaves = leavesOf(reading);
  const kept: Kept[] = leaves.filter(({ path }) => path in keep).map((leaf) => ({ leaf, keep: keep[leaf.path]! }));
  const { masks, keyMasks } = scrub(reading, text, leaves, kept, operation);
  const written = ({ start, end }: { start: number; end: number }) => text.slice(start, end);
  return { values: masks.map(written), keys: keyMasks.map(written) };
}

/** Text as the box shows it with what Scrub PII masks. */
function shown(text: string) {
  const reading = read(text);
  const { masks, keyMasks } = scrub(reading, text, leavesOf(reading), []);
  const spans = [...masks, ...keyMasks].sort((a, b) => b.start - a.start);
  return spans.reduce((out, { start, end }) => `${out.slice(0, start)}•${out.slice(end)}`, text);
}

test("a value that a later same key replaced is masked whole, with its key", () => {
  assert.equal(shown('{"email":"ada@example.com","email":null}'), '{•,"email":null}');
  assert.equal(shown('{"a":{"ada@example.com":"no","b":1,"b":true},"a":{"b":true}}'), '{•,"a":{"b":true}}');
  assert.equal(shown('{"ada@example.com":1,"ada@example.com":true}'), "{•,•:true}");
});

test("what a detector trips outside every key and value is masked too", () => {
  assert.equal(shown('ERROR for ada@example.com: {"a":true} // or ada@example.com'), 'ERROR for • {"a":true} // or •');
  assert.equal(shown('{"a":true, // ada@example.com\n"b":false}'), '{"a":true, // •\n"b":false}');
  assert.equal(shown(`curl https://x.test/v1 -H 'Authorization: Bearer sk_test_12' -d '{"a":true}'`), `curl https://x.test/v1 -H 'Authorization: Bearer • -d '{"a":true}'`);
});

test("a number written with spaces is one word, and a long word is masked without a search", () => {
  assert.equal(shown('card 4111 1111 1111 1111: {"a":true}'), 'card •: {"a":true}');
  assert.equal(shown('call +1 (555) 010-9999 {"a":true} // took 12 ms'), 'call • {"a":true} // took 12 ms');
  assert.equal(shown('card 4111  1111\u00a01111\t1111 {"a":true}'), 'card • {"a":true}');
  assert.equal(shown('for 123 456@example.test {"a":true}'), 'for 123 • {"a":true}');
  assert.equal(shown('at 4111 1111 1111 1111@example.test {"a":true}'), 'at •• {"a":true}');
  const start = performance.now();
  assert.equal(shown(`{"a":true} // ${"x".repeat(32_000)}`), '{"a":true} // •');
  assert.ok(performance.now() - start < 500);
});

test("a value read as a catalog code is kept, even one a detector trips", () => {
  // 23 letters in a row trip the detector for tokens.
  assert.deepEqual(masked({ code: "authentication_required" }, { "$.code": true }).values, []);
  assert.deepEqual(masked({ code: "authentication_required" }).values, ['"authentication_required"']);
});

test("a value read as a signal that fails the strict rule is masked", () => {
  const response = { response_code: "20051", status: "Ada Quillfeather" };
  assert.deepEqual(masked(response, { "$.response_code": true, "$.status": false }).values, ['"Ada Quillfeather"']);
});

test("true, false and null are kept, and every number is masked, amounts included", () => {
  assert.deepEqual(masked({ approved: false, live: true, error: null, amount: 2000, rate: 1.5 }).values, ["2000", "1.5"]);
});

test("a string is kept only when it is one word of one case under a key that names nothing personal", () => {
  const response = { currency: "USD", status: "processor_declined", message: "Insufficient Funds", brand: "Visa", firstName: "ada" };
  assert.deepEqual(masked(response).values, ['"Insufficient Funds"', '"Visa"', '"ada"']);
  // An identifier's prefix trips a detector, as on an error's type.
  assert.deepEqual(masked({ type: "card_error" }).values, ['"card_error"']);
});

test("a field the operation reads is not personal, though its key names something that is", () => {
  const response = { avsPostalCodeResponseCode: "M", postalCode: "M" };
  assert.deepEqual(masked(response, {}, "braintree transaction").values, ['"M"']);
  assert.deepEqual(masked(response).values, ['"M"', '"M"']);
});

test("a key a detector trips is masked, and a key spelled as words is not", () => {
  const { values, keys } = masked({ subscribers: { "ada@example.com": { plan: "gold" } }, currency: "USD" });
  assert.deepEqual(keys, ['"ada@example.com"']);
  // A plan names something personal, as a country does.
  assert.deepEqual(values, ['"gold"']);
  assert.deepEqual(masked({ countryCodeAlpha2: "US" }), { values: ['"US"'], keys: [] });
  for (const key of ["processorResponseCode", "countryCodeAlpha2", "line1", "avs_postal_code"]) assert.equal(maskedKey(key), false, key);
  for (const key of ["ada@example.com", "tok_1234567890abcdefghij", "4111111111111111", "203.0.113.77"]) assert.equal(maskedKey(key), true, key);
});

test("a path's keys read as the strict rule reads them", () => {
  assert.equal(keyPath(["transaction", "errors", 0, "code"]), "transaction.errors[0].code");
  assert.equal(keyPath([0, "code"]), "[0].code");
});
