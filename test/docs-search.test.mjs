import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { lookup, processors } from "decline";

const docs = new URL("../docs/", import.meta.url);
const index = JSON.parse(await readFile(new URL("search-index.json", docs), "utf8"));

test("every indexed code matches the client and lands on its own provider row", async () => {
  const profiles = processors();
  const expected = profiles.reduce((count, profile) =>
    count + Object.values(profile.fields).reduce((sum, size) => sum + size, 0), 0);
  assert.equal(index.rows.length, expected);

  const pages = new Map();
  const seen = new Set();
  for (const [scope, code, reason, meaning, action, audience, kind, card, anchor] of index.rows) {
    const [processor, api, field, , path] = index.scopes[scope];
    const result = lookup({ processor, api, field, code });
    assert.deepEqual([code, reason, meaning, action, audience, kind, card, index.dataVersion], [
      result.code, result.reason, result.processorText, result.baseAction, result.audience,
      result.errorKind, result.cardStatus, result.dataVersion,
    ]);
    assert.ok(!seen.has(anchor), `Duplicate anchor ${anchor}`);
    seen.add(anchor);
    if (!pages.has(path)) {
      const html = await readFile(new URL(path, docs), "utf8");
      const rowIds = [...html.matchAll(/<tr id="([^"]+)"/g)].map(match => match[1]);
      const ids = new Set(rowIds);
      assert.equal(ids.size, rowIds.length, `Repeated id in ${path}`);
      pages.set(path, ids);
    }
    assert.ok(pages.get(path).delete(anchor), `Missing row ${path}#${anchor}`);
  }
  for (const [path, ids] of pages) assert.equal(ids.size, 0, `Unindexed rows in ${path}`);
});
