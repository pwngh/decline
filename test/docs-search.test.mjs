import assert from "node:assert/strict";
import { readFile } from "node:fs/promises";
import test from "node:test";
import { lookup, processors } from "@pwngh/decline";

const docs = new URL("../docs/", import.meta.url);
const index = JSON.parse(await readFile(new URL("search-index.json", docs), "utf8"));
const rows = Object.entries(index.entriesByScope).flatMap(([scope, entries]) =>
  entries.map(row => [scope, ...row]));

test("every indexed code matches the client and lands on its own provider row", async () => {
  const profiles = processors();
  const expected = profiles.reduce((count, profile) =>
    count + Object.values(profile.fields).reduce((sum, size) => sum + size, 0), 0);
  assert.equal(rows.length, expected);

  const pages = new Map();
  const seen = new Set();
  for (const [scope, code, reason, meaning, action, audience, kind, card, anchor] of rows) {
    const [processor, api, field] = scope.split("|");
    const [, path] = index.scopes[scope];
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

test("category jump counts and destination tables agree with field-qualified lookups", async () => {
  const categories = [
    ["hard-decline", "processorDeclineType", "hard"],
    ["soft-decline", "processorDeclineType", "soft"],
    ["insufficient-funds", "reason", "insufficient_funds"],
    ["authentication-required", "reason", "authentication_required"],
    ["fraud-suspected", "reason", "suspected_fraud"],
  ];
  const counts = new Map(categories.map(([slug]) => [slug, new Map()]));
  for (const [scope, code] of rows) {
    const [processor, api, field] = scope.split("|");
    const [, path] = index.scopes[scope];
    const result = lookup({ processor, api, field, code });
    const id = path.replace(/^providers\/(.+)\.html$/, "provider-$1");
    for (const [slug, key, value] of categories) {
      if (result[key] !== value) continue;
      const providers = counts.get(slug);
      providers.set(id, (providers.get(id) ?? 0) + 1);
    }
  }
  for (const [slug, expected] of counts) {
    const html = await readFile(new URL(`categories/${slug}.html`, docs), "utf8");
    const links = [...html.matchAll(/<a href="#(provider-[^"]+)">[^<]* \(([\d,]+)\)<\/a>/g)];
    const sections = [...html.matchAll(/<section\b[^>]* id="(provider-[^"]+)"[^>]*>([\s\S]*?)<\/section>/g)];
    assert.equal(links.length, expected.size, slug);
    assert.equal(sections.length, expected.size, slug);
    assert.deepEqual(new Map(links.map(([, id, count]) => [id, Number(count.replaceAll(",", ""))])), expected, slug);
    assert.deepEqual(new Map(sections.map(([, id, body]) => [id, [...body.matchAll(/<tr id="/g)].length])), expected, slug);
  }
});

test("usage and reference jump links resolve to IDs on the target page", async () => {
  const pages = new Map(await Promise.all(["usage.html", "reference.html"].map(async path =>
    [path, await readFile(new URL(path, docs), "utf8")])));
  for (const [path, html] of pages) {
    const base = new URL(path, docs);
    for (const [, href] of html.matchAll(/<a\b[^>]*\bhref="([^"]+)"/g)) {
      const target = new URL(href, base);
      const file = target.pathname.split("/").at(-1);
      if (!target.href.startsWith(docs.href) || !pages.has(file) || !target.hash) continue;
      const ids = [...pages.get(file).matchAll(/\bid="([^"]+)"/g)].map(([, id]) => id);
      assert.ok(ids.includes(decodeURIComponent(target.hash.slice(1))), path + " → " + href);
    }
  }
});
