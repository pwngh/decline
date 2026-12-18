// Checks how results fold, with every call in examples.json run through the library. Run with `node --test test/*.test.ts`.
import assert from "node:assert/strict";
import { test } from "node:test";
import examples from "../app/returns/examples.json" with { type: "json" };
import { folds, layout, segmentLines, type Folded } from "../app/returns/fold.ts";
import { run, type Call } from "../app/returns/run.ts";

type Entry = Call & { tab?: string; fold?: string[]; answer?: string[] };
const entries: Entry[] = [...Object.values(examples.returns).flat(), ...examples.shapes] as Entry[];

function shown({ layout: { lines }, segments }: Folded) {
  return segments.flatMap((segment) => {
    const [from, to] = segmentLines(segment);
    return lines.slice(from - 1, to);
  });
}

test("every example lays out exactly as JSON.stringify prints it", () => {
  for (const entry of entries) {
    const value = run(entry);
    const result = folds(value, entry.fold, entry.answer);
    assert.equal(shown(result).join("\n"), JSON.stringify(value, null, 2), entry.id);
    for (const { line, from, to, lines } of result.folds) {
      assert.equal(from, line + 1, entry.id);
      assert.equal(to - from + 1, lines, entry.id);
    }
  }
});

test("folds never nest, and every answer stays in view", () => {
  for (const entry of entries) {
    const result = folds(run(entry), entry.fold, entry.answer);
    const sorted = [...result.folds].sort((a, b) => a.line - b.line);
    sorted.slice(1).forEach((fold, i) => assert.ok(fold.line > sorted[i]!.to, `${entry.id}: ${fold.path} nests`));
    for (const path of entry.answer ?? []) {
      const { first, last } = result.layout.paths.get(path)!;
      assert.ok(result.folds.every(({ from, to }) => last < from || first > to), `${entry.id}: ${path} is folded`);
    }
  }
});

test("a repeat folds only when an earlier value in view is the same and it has 5 or more lines", () => {
  const twin = { code: "4", reason: "held_for_review", sources: [{ url: "https://example.com/", quote: "4" }] };
  const result = folds({ primary: twin, signals: [{ field: "a", result: twin }], short: [1], again: [1] });
  assert.deepEqual(result.folds.map(({ path, same }) => [path, same]), [["signals.0.result", "primary"]]);
  // A value repeated inside a fold has no twin in view.
  const hidden = folds({ report: { primary: twin }, copy: twin }, ["report"]);
  assert.deepEqual(hidden.folds.map(({ path }) => path), ["report"]);
  // The answers of the examples that repeat values are still in view.
  const matched = examples.returns.inspect[0]!;
  const folded = folds(run(matched as Entry), [], matched.answer);
  assert.deepEqual(folded.folds.map(({ path, same, lines }) => [path, same, lines]), [["signals.0.result", "primary", 20]]);
});

test("a missing fold, a nested fold and a folded answer stop the build", () => {
  const value = run(examples.returns.decide[0] as Entry);
  assert.throws(() => folds(value, ["reports"]), /Fold "reports" is not in the result/);
  assert.throws(() => folds(value, ["report", "report.primary"]), /nests with another fold/);
  assert.throws(() => folds(value, ["primaryDecision.code"]), /2 or more lines/);
  assert.throws(() => folds(value, ["report"], ["report.primary.baseAction"]), /inside the fold at "report"/);
});

test("paths name each value's first and last line", () => {
  const { paths, lines } = layout({ a: [1, { b: null }], "c.d": {} });
  assert.deepEqual(lines, ["{", '  "a": [', "    1,", "    {", '      "b": null', "    }", "  ],", '  "c.d": {}', "}"]);
  assert.deepEqual(paths.get(""), { first: 1, last: 9 });
  assert.deepEqual(paths.get("a"), { first: 2, last: 7 });
  assert.deepEqual(paths.get("a.1.b"), { first: 5, last: 5 });
  assert.deepEqual(paths.get("c.d"), { first: 8, last: 8 });
});
