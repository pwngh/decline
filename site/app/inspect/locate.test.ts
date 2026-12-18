// Where the inspector says each value a decision read sits in the pasted text, over views the library makes
// from the repository's catalog.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { describe, test } from "node:test";
import { createEngine } from "./engine.ts";
import { stepsOf } from "./locate.ts";
import { inspectText } from "./run.ts";
import type { DecisionView } from "./types.ts";

const root = new URL("../../../", import.meta.url);
const json = (path: string) => JSON.parse(readFileSync(new URL(path, root), "utf8"));
const engine = createEngine(json("data/catalog.json"), json("clients/operations.json"));

function decided(text: string, operation = "") {
  const view = inspectText(engine, { text, operation });
  assert.equal(view.kind, "decision");
  return view as DecisionView;
}

/** Each source as `path → text at its value · line`. */
function places(text: string, operation = "") {
  const view = decided(text, operation);
  return (view.sources ?? []).map(({ signal, path, value }) => {
    assert.ok("report" in view.result);
    const { field } = view.result.report.signals[signal]!;
    return `${field}: ${path} → ${text.slice(value.start, value.end)} · ${value.line}:${value.column}`;
  });
}

describe("paths", () => {
  test("reads back the steps of a canonical path", () => {
    assert.deepEqual(stepsOf('$.a["b c"][0].d'), ["a", "b c", 0, "d"]);
    assert.deepEqual(stepsOf('$["say \\"hi\\""]'), ['say "hi"']);
    assert.deepEqual(stepsOf("$"), []);
  });
});

describe("sources", () => {
  test("names the line of each code, without its quotes", () => {
    const text = JSON.stringify({ processorResponseCode: "2001", merchantAdviceCode: "21" }, null, 2);
    assert.deepEqual(places(text, "braintree transaction"), [
      "processorResponseCode: $.processorResponseCode → 2001 · 2:29",
      "merchantAdviceCode: $.merchantAdviceCode → 21 · 3:26",
    ]);
  });

  test("finds a field under a wrapper the library reads through", () => {
    const text = JSON.stringify({ transaction: { status: "processor_declined", processorResponseCode: "2001" } });
    assert.deepEqual(places(text), [
      `status: $.transaction.status → processor_declined · 1:${text.indexOf("processor_declined") + 1}`,
      `processorResponseCode: $.transaction.processorResponseCode → 2001 · 1:${text.indexOf("2001") + 1}`,
    ]);
  });

  test("finds a code the library read from elsewhere by its last key and its value", () => {
    const text = JSON.stringify({ object: "payment_intent", last_payment_error: { decline_code: "lost_card", code: "card_declined" } });
    assert.deepEqual(
      places(text, "stripe error").map((place) => place.split(" · ")[0]),
      ["error.decline_code: $.last_payment_error.decline_code → lost_card", "error.code: $.last_payment_error.code → card_declined"],
    );
  });

  test("tells the items of a list apart, by their codes and then by their order", () => {
    const capture = (code?: string) => (code ? { status: "DECLINED", processor_response: { response_code: code } } : { status: "CREATED" });
    const order = (...codes: (string | undefined)[]) =>
      JSON.stringify({ status: "COMPLETED", purchase_units: [{ payments: { captures: codes.map(capture) } }] }, null, 2);
    // The library reads payments and captures, but no binding or catalog field names them, so they show as *.
    const at = (text: string) => places(text, "paypal order").filter((place) => place.startsWith("processor_response"));
    assert.deepEqual(
      at(order(undefined, "5120", undefined, "0000")).map((place) => place.split(" → ")[0]),
      [
        "processor_response.response_code: $.purchase_units[0].*.*[1].processor_response.response_code",
        "processor_response.response_code: $.purchase_units[0].*.*[3].processor_response.response_code",
      ],
    );
    const same = order("0500", "0500");
    const lines = at(same).map((place) => Number(place.split(" · ")[1]!.split(":")[0]));
    assert.equal(new Set(lines).size, 2, lines.join());
  });

  test("shows a key from outside the vocabulary as *, and never the values it does not know", () => {
    const text = JSON.stringify({ "ada@example.com": { decline_code: "lost_card" }, error: { code: "tok_private_test" } });
    const view = decided(text, "stripe error");
    const paths = (view.sources ?? []).map(({ path }) => path);
    assert.ok(paths.includes("$.error.code"), paths.join());
    assert.ok(!paths.some((path) => path.includes("ada@example.com")), paths.join());
    for (const path of paths) assert.ok(!path.includes("tok_private_test"), path);
  });

  test("finds values the catalog does not know, or the library does not accept, by their field", () => {
    const text = JSON.stringify({ processorResponseCode: true, merchantAdviceCode: "21", cvvResponseCode: "PRIVATE" }, null, 2);
    assert.deepEqual(places(text, "braintree transaction"), [
      "processorResponseCode: $.processorResponseCode → true · 2:28",
      "cvvResponseCode: $.cvvResponseCode → PRIVATE · 4:23",
      "merchantAdviceCode: $.merchantAdviceCode → 21 · 3:26",
    ]);
  });

  test("leaves a decision from a field or a wire format without sources", () => {
    assert.equal(decided("2046").sources, undefined);
    assert.equal(decided("response=3&responsetext=Stop+Recurring&response_code=262", "nmi payment").sources, undefined);
  });

  test("stamps every decision with the length and hash of the text it read", () => {
    const text = JSON.stringify({ processorResponseCode: "2001" });
    const { stamp } = decided(text, "braintree transaction");
    assert.equal(stamp?.length, text.length);
    assert.notEqual(stamp?.hash, decided(`${text} `, "braintree transaction").stamp?.hash);
  });
});
