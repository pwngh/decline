import assert from "node:assert/strict";
import { readFile, readdir } from "node:fs/promises";
import test from "node:test";
import { decline, processors } from "decline";

test("each published Authorize.net status matches the public client", async () => {
  const field = "transactionResponse.responseCode";
  const directory = new URL(`../docs/v1/authorize.net/json/${field}/`, import.meta.url);
  const profile = processors().find(({ processor, api }) => processor === "authorize.net" && api === "json");
  const codes = await readdir(directory);
  assert.equal(codes.length, profile.fields[field]);
  assert.ok(codes.includes("4"), "the documented URL must exist");
  for (const code of codes) {
    const file = new URL(`${code}/index.json`, directory);
    const response = JSON.parse(await readFile(file, "utf8"));
    assert.equal(response.code, code);
    assert.ok(response.sources.length > 0);
    assert.deepEqual(response, decline.authorizeNet.status({ code }));
  }
});
