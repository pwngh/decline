// Pastes that hold several responses, or a response inside another, over views the library makes from the
// repository's catalog.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, test } from "node:test";
import { canonical, hits, isEvents, lines, within, wrapper } from "./batch.ts";
import { createEngine } from "./engine.ts";
import { stepsOf } from "./locate.ts";
import { statusFor } from "./outcome.ts";
import { read } from "./read.ts";
import { inspectText } from "./run.ts";
import type { BatchView, DecisionView, InspectorView, Part } from "./types.ts";

const root = new URL("../../../", import.meta.url);
const json = (path: string) => JSON.parse(readFileSync(new URL(path, root), "utf8"));
const engine = createEngine(json("data/catalog.json"), json("clients/operations.json"));
const WEBHOOK = readFileSync(new URL("site/test/fixtures/braintree-webhook.json", root), "utf8");

const inspect = (text: string, part?: string, operation = "") => inspectText(engine, { text, operation, part });
const pretty = (value: unknown) => JSON.stringify(value, null, 2);
/** The line of the first line of `text` that holds `needle`. */
const lineOf = (text: string, needle: string) => text.split("\n").findIndex((line) => line.includes(needle)) + 1;

const ATTEMPTS = [
  { status: "processor_declined", processorResponseCode: "2001", merchantAdviceCode: "21" },
  { status: "processor_declined", processorResponseCode: "2000" },
  { status: "processor_declined", processorResponseCode: "2046" },
  { status: "processor_declined", processorResponseCode: "2001" },
];
const CRM = pretty({
  contact: { name: "Ada Quillfeather", email: "ada.quillfeather@example.com", plan: "studio-monthly" },
  lastPayment: { id: "k3n9x2vq", status: "processor_declined", amount: "49.00", processorResponseCode: "2001", merchantAdviceCode: "21" },
});
const TWO = pretty({ contact: { name: "Ada Quillfeather" }, payments: ATTEMPTS.slice(1, 3) });
const SUBSCRIBERS = pretty({ subscribers: { "ada.quillfeather@example.com": { error: { decline_code: "lost_card" } } } });

function viewOf<Kind extends InspectorView["kind"]>(view: InspectorView, kind: Kind) {
  assert.equal(view.kind, kind, JSON.stringify(view).slice(0, 300));
  return view as Extract<InspectorView, { kind: Kind }>;
}
const partsOf = (view: InspectorView) => (view as { parts?: Part[] }).parts ?? [];
const primary = (view: DecisionView) => ("report" in view.result ? view.result.report.primary?.code : view.call.code);

describe("paths", () => {
  test("are written as the reader writes them", () => {
    assert.equal(canonical(["subject", "transactions", 0]), "$.subject.transactions[0]");
    assert.equal(canonical(["ada@example.com", "error"]), '$["ada@example.com"].error');
    assert.equal(canonical([]), "$");
    for (const key of read(SUBSCRIBERS + "\n").spans.keys()) assert.equal(canonical(stepsOf(key)), key);
  });

  test("count from the part of a reading they are taken from", () => {
    const part = within(read('{"a": [{"b": 1}]}'), ["a", 0]);
    assert.deepEqual(part.value, { b: 1 });
    assert.deepEqual([...part.spans.keys()].sort(), ["$", "$.b"]);
    assert.equal(part.spans.get("$.b")!.value.start, 13);
  });
});

describe("lists", () => {
  test("a root array of 2 or more objects holds events", () => {
    assert.ok(isEvents([{}, {}]));
    assert.ok(!isEvents([{}]));
    assert.ok(!isEvents([{}, []]));
    assert.ok(!isEvents([{}, null]));
  });

  test("lines that each read as an object are events, in their places in the whole text", () => {
    const text = `${JSON.stringify(ATTEMPTS[0])}\n\n${ATTEMPTS.slice(1).map((attempt) => JSON.stringify(attempt)).join("\n")}\n`;
    const found = lines(text)!;
    assert.equal(found.total, 4);
    assert.deepEqual(
      found.reads.map((line) => line.spans.get("$")!.value.line),
      [1, 3, 4, 5],
    );
    const second = found.reads[1]!.spans.get("$.processorResponseCode")!.value;
    assert.equal(text.slice(second.start, second.end), '"2000"');
    assert.equal(lines(JSON.stringify(ATTEMPTS[0])), undefined);
    assert.equal(lines(`${JSON.stringify(ATTEMPTS[0])}\n[1]`), undefined);
    assert.equal(lines(`${JSON.stringify(ATTEMPTS[0])}\n{"a":`), undefined);
  });

  test("past 50 lines, the rest are counted", () => {
    const found = lines(Array.from({ length: 73 }, () => JSON.stringify(ATTEMPTS[1])).join("\n"))!;
    assert.equal(found.reads.length, 50);
    assert.equal(found.total, 73);
  });
});

describe("the descent", () => {
  test("finds the webhook's transaction, at a wrapper Braintree documents", () => {
    const found = hits(engine, JSON.parse(WEBHOOK));
    assert.deepEqual(found, [{ steps: ["subject", "subscription", "transactions", 0], name: "braintree.transaction" }]);
    assert.equal(wrapper(found[0]!, "braintree"), "subject.subscription.transactions[0]");
    assert.equal(wrapper(found[0]!, "stripe"), undefined);
    assert.equal(wrapper({ steps: ["lastPayment"], name: "braintree.transaction" }, "braintree"), undefined);
    assert.equal(wrapper({ steps: ["subject", "transaction"], name: "braintree.transaction" }, "braintree"), "subject.transaction");
  });

  test("never goes inside what it recognizes, nor deeper than 6 or past 200 objects and arrays", () => {
    const code = { processorResponseCode: "2001" };
    assert.deepEqual(
      hits(engine, { a: { ...code, b: { processorResponseCode: "2000" } } }).map(({ steps }) => steps),
      [["a"]],
    );
    const nest = (depth: number): unknown => (depth ? { k: nest(depth - 1) } : code);
    assert.equal(hits(engine, nest(6)).length, 1);
    assert.equal(hits(engine, nest(7)).length, 0);
    const wide = (empties: number) => ({ list: [...Array.from({ length: empties }, () => ({})), code] });
    assert.equal(hits(engine, wide(197)).length, 1);
    assert.equal(hits(engine, wide(198)).length, 0);
  });
});

test("an emoji on one line does not move the places on the next", () => {
  const text = '{"a":"\u{1f4b3}"}\n{"email":"ada@example.com"}';
  const second = lines(text)!.reads[1]!.spans.get("$.email")!.value;
  assert.equal(text.slice(second.start, second.end), '"ada@example.com"');
});

describe("nested reads", () => {
  test("the webhook's transaction is read at once, and says where from", () => {
    const view = viewOf(inspect(WEBHOOK), "decision");
    assert.equal(view.found, "nested");
    assert.equal(primary(view), "2001");
    assert.deepEqual(view.via, {
      path: "$.subject.subscription.transactions[0]",
      line: lineOf(WEBHOOK, '"transactions": [') + 1,
      note: "Read from subject.subscription.transactions[0].",
      status: "Read from transactions[0]. ",
      scope: "Detected · transaction",
    });
    assert.equal(statusFor(view).text, "Read from transactions[0]. Insufficient funds · Stop recurring 21");
    const code = view.sources!.find(({ local }) => local === "$.processorResponseCode")!;
    assert.equal(code.path, "$.subject.subscription.transactions[0].processorResponseCode");
    assert.equal(WEBHOOK.slice(code.value.start, code.value.end), "2001");
    assert.equal(partsOf(view).length, 0);
  });

  test("any other object that reads as a response is offered by its line, over the reading as it was", () => {
    const view = viewOf(inspect(CRM), "matches");
    assert.deepEqual(partsOf(view), [
      { path: "$.lastPayment", label: `Read the object at line ${lineOf(CRM, "lastPayment")} as Braintree / transaction` },
    ]);
    // The engine track's Braintree verification check keeps its list, with the offer beside it.
    const verification = pretty({
      success: false,
      message: "Do Not Honor",
      verification: { status: "processor_declined", processorResponseCode: "2000", processorResponseText: "Do Not Honor", cvvResponseCode: "M" },
    });
    const listed = viewOf(inspect(verification), "matches");
    assert.equal(listed.matches.length, 3);
    assert.deepEqual(
      partsOf(listed).map(({ label }) => label),
      ["Read the object at line 4 as Braintree / transaction"],
    );
  });

  test("siblings in one list are offered all at once as events", () => {
    const view = inspect(TWO);
    const first = lineOf(TWO, '"payments"') + 1;
    assert.deepEqual(
      partsOf(view).map(({ label }) => label),
      [
        `Read the object at line ${first} as Braintree / transaction`,
        `Read the object at line ${first + 4} as Braintree / transaction`,
        "Read all 2 as events",
      ],
    );
    const all = viewOf(inspect(TWO, partsOf(view)[2]!.path), "batch");
    assert.equal(all.shape, "nested");
    assert.deepEqual(
      all.events.map(({ label, at }) => [label, at.line]),
      [
        ["2000", first],
        ["2046", first + 4],
      ],
    );
    assert.equal(all.events[1]!.view.kind === "decision" && all.events[1]!.view.sources![0]!.path, "$.*[1].status");
  });

  test("objects on one line are offered by line and column", () => {
    const text = JSON.stringify({ payments: ATTEMPTS.slice(0, 2) });
    assert.deepEqual(
      partsOf(inspect(text)).map(({ label }) => label),
      [
        "Read the object at line 1, column 14 as Braintree / transaction",
        `Read the object at line 1, column ${text.indexOf("},") + 3} as Braintree / transaction`,
        "Read all 2 as events",
      ],
    );
  });

  test("a part is read on its own, named by its line, with paths that hide the keys outside the vocabulary", () => {
    const offer = partsOf(inspect(SUBSCRIBERS));
    assert.deepEqual(
      offer.map(({ label }) => label),
      ["Read the object at line 3 as Stripe / error"],
    );
    const view = viewOf(inspect(SUBSCRIBERS, offer[0]!.path), "decision");
    assert.equal(view.found, "part");
    assert.deepEqual(view.via, {
      path: "$.*.*",
      line: 3,
      note: "Read from the object at line 3.",
      status: "Read from the object at line 3. ",
      scope: "Part · error",
    });
    assert.equal(statusFor(view).text, "Read from the object at line 3. Lost or stolen · Retire card lost_card");
    assert.deepEqual(
      view.sources!.map(({ path, local, value }) => [path, local, value.line]),
      [["$.*.*.error.decline_code", "$.error.decline_code", 5]],
    );
    const shown = JSON.stringify(view);
    assert.ok(!shown.includes("subscribers") && !shown.includes("ada.quillfeather"), shown);
  });

  test("a chosen operation reads the whole response, and nothing inside it is offered", () => {
    assert.equal(partsOf(inspect(CRM, undefined, "braintree transaction")).length, 0);
  });
});

describe("batches", () => {
  test("a root array is a batch of events, each with its code, its stops and its place", () => {
    const text = pretty(ATTEMPTS);
    const view = viewOf(inspect(text), "batch") as BatchView;
    assert.equal(view.shape, "array");
    assert.equal(view.total, 4);
    assert.deepEqual(
      view.events.map(({ label, stops, at }) => [label, stops, at.line]),
      [
        ["2001", 1, 2],
        ["2000", 0, 7],
        ["2046", 0, 11],
        ["2001", 0, 15],
      ],
    );
    assert.deepEqual(statusFor(view), { text: "4 events. Event 1: Insufficient funds · Stop recurring 21", quiet: true });
    assert.equal(view.events[1]!.status, "Event 2 of 4: Do not honor");
    const second = view.events[1]!.view as DecisionView;
    assert.deepEqual(
      second.sources!.map(({ path, local }) => [path, local]),
      [
        ["$[1].status", "$.status"],
        ["$[1].processorResponseCode", "$.processorResponseCode"],
      ],
    );
    assert.deepEqual(second.stamp, view.stamp);
  });

  test("an event the library cannot read says so in its place", () => {
    const view = viewOf(inspect(pretty([{ note: "hello" }, ATTEMPTS[1]])), "batch");
    assert.deepEqual(
      view.events.map(({ label, view: { kind } }) => [label, kind]),
      [
        ["not read", "message"],
        ["2000", "decision"],
      ],
    );
    assert.equal(view.status, "2 events. Event 1: No catalog match. Choose the provider and operation, or check the response.");
  });

  test("50 are read of a longer list, which says how many there were", () => {
    const view = viewOf(inspect(JSON.stringify(Array.from({ length: 73 }, () => ATTEMPTS[1]))), "batch");
    assert.equal(view.events.length, 50);
    assert.equal(view.total, 73);
  });

  test("lines that each hold a response are a batch, each line read on its own", () => {
    const text = ATTEMPTS.map((attempt) => JSON.stringify(attempt)).join("\n");
    const view = viewOf(inspect(text), "batch");
    assert.equal(view.shape, "ndjson");
    assert.deepEqual(
      view.events.map(({ label, at }) => [label, at.line]),
      [
        ["2001", 1],
        ["2000", 2],
        ["2046", 3],
        ["2001", 4],
      ],
    );
    const third = view.events[2]!.view as DecisionView;
    const code = third.sources!.find(({ local }) => local === "$.processorResponseCode")!;
    assert.equal(text.slice(code.value.start, code.value.end), "2046");
    assert.equal(code.value.line, 3);
    assert.equal(viewOf(inspect(`${text}\n{"a":`), "invalid").kind, "invalid");
  });
});
