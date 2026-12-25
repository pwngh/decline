// The smallest response that decides as a pasted one did, over the repository's catalog and its corpus.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { literal } from "./code.ts";
import { createEngine } from "./engine.ts";
import { locate } from "./locate.ts";
import { read } from "./read.ts";
import { reproduce, same } from "./reproduce.ts";
import { inspectText } from "./run.ts";
import type { DecisionView, Language } from "./types.ts";

const root = new URL("../../../", import.meta.url);
const json = (path: string) => JSON.parse(readFileSync(new URL(path, root), "utf8"));
const bindings = json("clients/operations.json");
const engine = createEngine(json("data/catalog.json"), bindings);

function view(response: unknown, operation: string) {
  const found = inspectText(engine, { text: JSON.stringify(response, null, 2), operation });
  assert.equal(found.kind, "decision");
  return found as DecisionView;
}

/** A view's reproduction as the Code tab writes it in a language. */
const written = (found: DecisionView, language: Language) => found.reproduction && literal(found.reproduction.response, language);

test("results are the same whatever their keys' order", () => {
  assert.equal(same({ a: 1, b: [1, { c: null }] }, { b: [1, { c: null }], a: 1 }), true);
  assert.equal(same({ a: 1 }, { a: 1, b: undefined }), false);
  assert.equal(same([1, 2], [2, 1]), false);
  assert.equal(same({ 0: 1 }, [1]), false);
});

test("a response of codes is written with its codes only", () => {
  const found = view(
    { status: "processor_declined", processorResponseCode: "2001", merchantAdviceCode: "21", customer: { email: "ada.quillfeather@example.com" } },
    "braintree transaction",
  );
  assert.equal(
    written(found, "JavaScript"),
    `{\n    status: "processor_declined",\n    processorResponseCode: "2001",\n    merchantAdviceCode: "21",\n  }`,
  );
  assert.equal(
    written(found, "Python"),
    `{\n        "status": "processor_declined",\n        "processorResponseCode": "2001",\n        "merchantAdviceCode": "21",\n    }`,
  );
  assert.equal(
    written(found, "PHP"),
    `[\n        'status' => 'processor_declined',\n        'processorResponseCode' => '2001',\n        'merchantAdviceCode' => '21',\n    ]`,
  );
});

test("a wrapper the library reads through is left out", () => {
  const found = view({ transaction: { status: "processor_declined", processorResponseCode: "2001" } }, "braintree transaction");
  assert.match(written(found, "JavaScript")!, /^\{\n {4}status: "processor_declined",\n {4}processorResponseCode: "2001",\n {2}\}$/u);
});

test("a value that is not a code leaves the person's own body", () => {
  // An identifier where a code belongs, a name where a status belongs, and an invalid code.
  for (const [response, operation] of [
    [{ error: { type: "card_error", code: "tok_private_test" } }, "stripe error"],
    [{ approved: false, status: "Ada Quillfeather", response_code: "20051" }, "checkout.com payment"],
    [{ status: "processor_declined", processorResponseCode: "2001", cvvResponseCode: "ZZ-TOP" }, "braintree transaction"],
  ] as const) {
    const found = view(response, operation);
    assert.equal(found.reproduction, undefined, JSON.stringify(response));
  }
});

test("an identifier where a code belongs is written nowhere", () => {
  const found = view({ error: { decline_code: "lost_card", code: "customer_1735" } }, "stripe error");
  assert.equal(found.reproduction, undefined);
  assert.equal(found.echoes?.length, 1);
});

test("a literal the operation reads a field beside is kept", () => {
  // Checkout.com reads its advice codes only beside `approved: false`, which is no signal.
  const found = view(
    {
      id: "pay_private",
      approved: false,
      status: "Declined",
      response_code: "20051",
      processing: { recommendation_code: "03", partner_merchant_advice_code: "21" },
    },
    "checkout.com payment",
  );
  assert.equal(
    written(found, "JavaScript"),
    `{\n    approved: false,\n    status: "Declined",\n    response_code: "20051",\n    processing: {\n      recommendation_code: "03",\n      partner_merchant_advice_code: "21",\n    },\n  }`,
  );
  assert.match(written(found, "Python")!, /"approved": False,/u);
});

test("literals in each language", () => {
  const value = { a: [{}, { "b-c": null, d: true }], e: {}, "f'g": "h\\i" };
  assert.equal(literal(value, "JavaScript"), `{\n    a: [\n      {},\n      {\n        "b-c": null,\n        d: true,\n      },\n    ],\n    e: {},\n    "f'g": "h\\\\i",\n  }`);
  assert.equal(literal(value, "Python", 0), `{\n    "a": [\n        {},\n        {\n            "b-c": None,\n            "d": True,\n        },\n    ],\n    "e": {},\n    "f'g": "h\\\\i",\n}`);
  assert.equal(literal(value, "PHP", 0), `[\n    'a' => [\n        [],\n        [\n            'b-c' => null,\n            'd' => true,\n        ],\n    ],\n    'e' => [],\n    'f\\'g' => 'h\\\\i',\n]`);
});

test("wire formats are never written out", () => {
  const found = view({ response: "2", responsetext: "DECLINE", response_code: "200" }, "nmi payment");
  assert.equal(found.reproduction, undefined);
});

// Each JSON response in the corpus with a report, decided again from its reproduction. 13 of the 82 have
// none: 4 wire formats, 4 PayPal orders whose captures sit under keys no binding names, 2 reports with no
// signal, and 3 values no code may be written as (spaces, and numbers that lost a leading zero).
test("the corpus reproduces", () => {
  const cases: { provider: string; method: string; body: unknown }[] = json("test/provider-responses.json");
  let reports = 0;
  let verified = 0;
  for (const { provider, method, body } of cases) {
    if (body === null || typeof body !== "object") continue;
    const call = { processor: bindings[`${provider}.${method}`].processor, operation: method };
    const text = JSON.stringify(body, null, 2);
    const reading = read(text);
    const result = engine.decide({ ...call, response: reading.value });
    if (!("report" in result)) continue;
    reports++;
    const sources = locate(reading, text, result.report.signals, engine, call);
    const found = reproduce(engine, { kind: "decision", call, result } as DecisionView, reading, sources);
    if (!found) continue;
    assert.ok(same(engine.decide({ ...call, response: found.response }), result), `${provider} ${method}`);
    verified++;
  }
  assert.equal(reports, 82);
  assert.ok(verified >= 69, `${verified} of ${reports} reproduce`);
});
