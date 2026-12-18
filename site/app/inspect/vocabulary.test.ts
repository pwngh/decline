// The words a path into a pasted response may show, made from operations.json and the catalog.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, test } from "node:test";
import { bindings, catalogFields, isSegment, segmentsOf, WRAPPERS } from "./vocabulary.ts";

const root = new URL("../../../", import.meta.url);
const json = (path: string) => JSON.parse(readFileSync(new URL(path, root), "utf8"));
const operations: Record<string, Record<string, unknown>> = json("clients/operations.json");
const scopes = Object.keys(json("data/catalog.json").entriesByScope as object);

describe("the vocabulary", () => {
  test("reports every field each operation reads", () => {
    for (const [name, binding] of Object.entries(operations)) {
      const fields = bindings(binding.processor as string, name.split(".")[1]!);
      const named = [
        ...((binding.primary as string[] | undefined) ?? []),
        ...((binding.extra as string[] | undefined) ?? []),
        ...(binding.detailPrimary ? [(binding.detailPrimary as { field: string }).field] : []),
        ...(((binding.requestEnvelope as { fields?: string[] } | undefined)?.fields) ?? []),
      ];
      for (const field of named) assert.ok(fields.includes(field), `${name} ${field}`);
    }
    assert.deepEqual(bindings("braintree", "transaction").slice(0, 3), ["status", "processorResponseCode", "processorResponseType"]);
  });

  test("knows every key of every catalog field, and lists a provider's fields", () => {
    for (const scope of scopes) {
      for (const segment of segmentsOf(scope.split("|")[2]!)) assert.ok(isSegment(segment, scopes), `${scope} ${segment}`);
    }
    assert.ok(catalogFields(scopes, "braintree", "node").includes("merchantAdviceCode"));
  });

  test("knows the keys of the fields the library reads, and of documented wrappers, and no others", () => {
    for (const word of ["transactionResponse", "errors", "errorCode", "last_payment_error", "subject", "subscription", "transactions"]) {
      assert.ok(isSegment(word, scopes), word);
    }
    for (const word of ["ada@example.com", "customFields", "crm_contact"]) assert.ok(!isSegment(word, scopes), word);
  });

  test("cites a source for every wrapper", () => {
    for (const wrapper of WRAPPERS) {
      assert.match(wrapper.source, /^https:\/\/\S+$/u, wrapper.processor);
      assert.ok(wrapper.paths.length, wrapper.processor);
    }
  });
});
