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

test("the copyable JSON example links each source and retains the exact response text", async () => {
  const page = await readFile(new URL("../docs/usage.html", import.meta.url), "utf8");
  const [, block] = page.match(/id="lookup-result"[\s\S]*?<pre><code>([\s\S]*?)<\/code>/);
  const entry = decline.authorizeNet.status({ code: "4" });
  const escapeText = text => text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
  const links = [...block.matchAll(/<a ([^>]+)>([^<]*)<\/a>/g)];
  assert.deepEqual(links.map(([, , text]) => text), entry.sources.map(s => escapeText(s.url)));
  for (const [, attributes, url] of links) {
    assert.ok(attributes.includes(`href="${url}"`));
    assert.ok(attributes.includes('target="_blank"'));
    assert.ok(attributes.includes('rel="noopener noreferrer"'));
  }
  assert.equal(block.replace(/<[^>]+>/g, ""), escapeText(JSON.stringify(entry, null, 2)));
});
