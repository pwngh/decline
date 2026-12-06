import { hydrateEntry, storedEntries } from "../docs/inspect/catalog-format.mjs";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { encodeReference, decodeReference } from "../docs/share-inspection.mjs";

const catalog = JSON.parse(readFileSync(new URL("../data/catalog.json", import.meta.url)));
const field = "merchantAdviceCode";
const rows = [...storedEntries(catalog)];
const id = rows.findIndex(row => row.processor === "braintree" && row.field === field && row.code === "03");
const advice = hydrateEntry(catalog, rows[id]);

test("shared references preserve ordering, repeated codes and only catalog metadata", () => {
  const signals = [4, 1].map(index => ({ index, result: {...advice, token: "PRIVATE_MARKER"} }));
  const hash = encodeReference(catalog, signals);
  assert.ok(hash && !hash.includes("PRIVATE_MARKER"));
  assert.deepEqual(decodeReference(catalog, hash), [4, 1].map(index => ({ index, field, result: advice })));
  assert.equal(decodeReference({...catalog, dataVersion: "other"}, hash), null);
  assert.equal(encodeReference(catalog, [{result: {...advice, code: "PRIVATE_MARKER"}}]), null);
});

test("invalid links cannot introduce arbitrary values or positions into a reference", () => {
  for (const item of [[id, "secret", null], [id, null, -1], [id, null, "secret"], [-1, null, null],
    [id, null, 2048], [id, null, 0, "extra"]]) {
    const hash = "#inspect=" + encodeURIComponent(JSON.stringify([1, catalog.dataVersion, [item]]));
    assert.equal(decodeReference(catalog, hash), null);
  }
  for (const hash of ["#inspect=%", "#inspect=" + "0".repeat(2048)]) {
    assert.equal(decodeReference(catalog, hash), null);
  }
});
