// The lenient reader: what it accepts, where it says each key and value sits, and how it says it stopped.
import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { read } from "./read.ts";

const STRIPE = { error: { type: "card_error", code: "card_declined", decline_code: "insufficient_funds" } };
const MARKER = "tok_marker_4242";

/** The text a span covers. */
const at = (text: string, path: string) => {
  const span = read(text).spans.get(path);
  assert.ok(span, `no span for ${path}`);
  return { key: span.key && text.slice(span.key.start, span.key.end), value: text.slice(span.value.start, span.value.end), span };
};

describe("JSON", () => {
  test("reads as JSON.parse does, with where each key and value sits", () => {
    const text = JSON.stringify(STRIPE, null, 2);
    const reading = read(text);
    assert.equal(reading.format, "json");
    assert.deepEqual(reading.value, STRIPE);
    assert.deepEqual(reading.repairs, []);
    const code = at(text, "$.error.decline_code");
    assert.equal(code.key, '"decline_code"');
    assert.equal(code.value, '"insufficient_funds"');
    assert.deepEqual([code.span.value.line, code.span.value.column], [5, 21]);
    assert.equal(at(text, "$").value, text);
  });

  test("names array items by index, and keys that are no identifier in brackets", () => {
    const text = '{"transactions": [{"code": "2001"}, {"code": "2046"}], "risk-data": {"decision": "Decline"}}';
    assert.equal(at(text, "$.transactions[1].code").value, '"2046"');
    assert.equal(at(text, '$["risk-data"].decision').value, '"Decline"');
  });

  test("keeps every key as its own field, as JSON.parse does", () => {
    const value = read('{"__proto__": {"code": "2001"}}').value as Record<string, unknown>;
    assert.ok(Object.hasOwn(value, "__proto__"));
    assert.equal(Object.getPrototypeOf(value), Object.prototype);
  });

  test("accepts what people paste from code and logs, and says what it took", () => {
    const text = [
      "{",
      "  // copied from the console",
      "  'status': 'processor_declined',",
      "  processorResponseCode: '2001',",
      "  retried: False, settled: None,",
      "  /* the rest */ amount: 10,",
      "}",
    ].join("\n");
    const reading = read(text);
    assert.deepEqual(reading.value, {
      status: "processor_declined",
      processorResponseCode: "2001",
      retried: false,
      settled: null,
      amount: 10,
    });
    assert.deepEqual(
      new Map(reading.repairs.map(({ kind, count, lines }) => [kind, { count, lines }])),
      new Map([
        ["comment", { count: 2, lines: [2, 6] }],
        ["single-quote", { count: 3, lines: [3, 4] }],
        ["unquoted-key", { count: 4, lines: [4, 5, 6] }],
        ["python-literal", { count: 2, lines: [5] }],
        ["trailing-comma", { count: 1, lines: [6] }],
      ]),
    );
    assert.equal(at(text, "$.processorResponseCode").value, "'2001'");
  });

  test("reads lines of members without their braces, a trailing comma included, without a note", () => {
    const reading = read('    "code": "card_declined",\n    "decline_code": "insufficient_funds",');
    assert.deepEqual(reading.value, { code: "card_declined", decline_code: "insufficient_funds" });
    assert.deepEqual(reading.repairs, []);
  });
});

describe("envelopes", () => {
  test("an HTTP response's head is set aside, and places stay those of the box", () => {
    const body = JSON.stringify(STRIPE);
    const text = `HTTP/1.1 402 Payment Required\r\nContent-Type: application/json\r\nRequest-Id: req_1\r\n\r\n${body}`;
    const reading = read(text);
    assert.deepEqual(reading.value, STRIPE);
    assert.deepEqual(reading.repairs, [{ kind: "http-headers", count: 1, lines: [1] }]);
    assert.equal(text.slice(reading.body.start, reading.body.end), body);
    assert.equal(at(text, "$.error.code").value, '"card_declined"');
    assert.equal(at(text, "$.error.code").span.value.line, 5);
  });

  test("so is a request line and its headers", () => {
    const reading = read('POST /v1/charges HTTP/1.1\nHost: example.test\n\n{"amount": 100}');
    assert.deepEqual(reading.value, { amount: 100 });
  });

  test("a curl command gives its body, quoted once", () => {
    const text = `curl https://api.example.test/v1/charges \\\n  -H 'Content-Type: application/json' \\\n  -d '${JSON.stringify(STRIPE)}'`;
    const reading = read(text);
    assert.deepEqual(reading.value, STRIPE);
    assert.deepEqual(reading.repairs, [{ kind: "curl", count: 1, lines: [1] }]);
    assert.equal(at(text, "$.error.decline_code").value, '"insufficient_funds"');
    assert.deepEqual(read(`curl https://x --data-raw "{\\"a\\": 1}"`).format, "text");
    assert.deepEqual(read(`curl https://x --data "{'a': 1}"`).value, { a: 1 });
  });

  test("a byte order mark is passed over", () => {
    const reading = read(`\uFEFF${JSON.stringify(STRIPE)}`);
    assert.deepEqual(reading.value, STRIPE);
    assert.deepEqual(reading.repairs, [{ kind: "bom", count: 1, lines: [1] }]);
  });

  test("a log line before the JSON is passed over, but not a field name, a form or XML", () => {
    for (const prefix of ["2026-12-17T10:00:00Z ERROR payment failed: ", "[12:00:01] ERROR ", "WARN gateway said "]) {
      const reading = read(prefix + JSON.stringify(STRIPE));
      assert.deepEqual(reading.value, STRIPE, prefix);
      assert.deepEqual(reading.repairs, [{ kind: "log-prefix", count: 1, lines: [1] }], prefix);
    }
    for (const text of ['error: {"decline_code": "x"}', "code=2001&data={}", "<error>{}</error>", "Error: insufficient funds [2001]"]) {
      assert.equal(read(text).format, "text", text);
    }
  });
});

describe("codes and other text", () => {
  test("a quoted code alone is the code", () => {
    assert.deepEqual([read('"2001"').format, read('"2001"').value], ["code", "2001"]);
    assert.deepEqual([read(" 'R10' ").format, read(" 'R10' ").value], ["code", "R10"]);
  });

  test("anything else is left to the other readers", () => {
    for (const text of ["2001", "do_not_honor", "response_code=2&response_reason_code=27", "<ssl_result>1</ssl_result>", "", "   "]) {
      assert.equal(read(text).format, "text", text);
      assert.equal(read(text).error, undefined, text);
    }
  });
});

describe("errors", () => {
  test("name a line, a column and kinds of token, never the text", () => {
    const lines = JSON.stringify({ transaction: { status: "processor_declined", processorResponseCode: "2001" } }, null, 6).split("\n");
    lines[2] = lines[2]!.replace(/,$/u, "");
    const text = lines.join("\n");
    const { error, value } = read(text);
    assert.equal(value, undefined);
    assert.deepEqual(error, {
      line: 4,
      column: 13,
      offset: text.indexOf('"processorResponseCode"'),
      expected: "a comma or a closing brace",
      found: "a string",
      open: 0,
      closable: false,
    });
    const quoted = read(`{"id": "${MARKER}" "${MARKER}": 1}`).error;
    assert.ok(quoted && !JSON.stringify(quoted).includes(MARKER));
  });

  test("say what came instead", () => {
    const cases: [string, string, string][] = [
      ['{"error" {"decline_code": "x"}}', "a colon", "a symbol"],
      ['{"processorResponseCode": }', "a value", "a symbol"],
      ['{"a": 1} trailing', "the end of the text", "a letter"],
      ['{"a": 1} 2', "the end of the text", "a digit"],
      ["[1 2]", "a comma or a closing bracket", "a digit"],
      ['{"a": undefined}', "a value", "a letter"],
      ['{"a": toString}', "a value", "a letter"],
      ['{"a": "\\q"}', "a valid escape", "a symbol"],
    ];
    for (const [text, expected, found] of cases) {
      const { error } = read(text);
      assert.deepEqual([error?.expected, error?.found], [expected, found], text);
    }
  });

  test("text that stops early counts its open brackets, and closes them only when asked", () => {
    const text = JSON.stringify(STRIPE).slice(0, -2);
    const open = read(text);
    assert.deepEqual(open.error && [open.error.found, open.error.open, open.error.closable], ["the end of the text", 2, true]);
    assert.equal(open.value, undefined);
    const closed = read(text, { close: true });
    assert.deepEqual(closed.value, STRIPE);
    assert.equal(closed.error, undefined);
    assert.equal(closed.closed, `${text}}}`);
    assert.deepEqual(closed.repairs, [{ kind: "closed-brackets", count: 2, lines: [] }]);
    assert.equal(at(`${text}}}`, "$.error.decline_code").value, '"insufficient_funds"');
  });

  test("a member cut off part way is dropped before closing, never guessed at", () => {
    const transaction = { status: "processor_declined", processorResponseCode: "2001", merchantAdviceCode: "21" };
    const text = JSON.stringify({ transaction: { ...transaction, processorResponseText: "Insufficient Funds" } }, null, 2);
    const cut = text.slice(0, text.indexOf("processorResponseText") + 13);
    assert.deepEqual(read(cut, { close: true }).value, { transaction });
    assert.deepEqual(read('{"code": "2001", "amount": 10', { close: true }).value, { code: "2001" });
    assert.deepEqual(read('{"code": "2001", ', { close: true }).value, { code: "2001" });
    assert.deepEqual(read('[{"code": "2001"}, {"code": "20', { close: true }).value, [{ code: "2001" }]);
  });

  test("closing that leaves nothing to read is not offered", () => {
    for (const text of ["{", "[", '{"code": 20', '{"code": "20', '{"error": {']) {
      const { error } = read(text, { close: true });
      assert.deepEqual(error && [error.found, error.closable], ["the end of the text", false], text);
    }
  });

  test("brackets inside strings and comments are not counted", () => {
    const { error } = read('{"text": "a { b [", // }\n "code": "2001"');
    assert.deepEqual(error && [error.open, error.closable], [1, true]);
  });

  test("deep nesting stops with an error, not a crash", () => {
    const { error } = read("[".repeat(20_000));
    assert.equal(error?.expected, "at most 500 levels of nesting");
  });
});

test("the last of two same keys wins, and the places of what the first one held go", () => {
  for (const [last, places] of [["null", []], ["2", []], ['{"b":3}', ["$.m.b"]]] as const) {
    const { value, spans } = read(`{"m":{"a":[1]},"mm":{"a":1},"m":${last}}`);
    assert.deepEqual(value, { m: JSON.parse(last), mm: { a: 1 } });
    assert.deepEqual([...spans.keys()].filter((path) => /^\$\.m[.[]/u.test(path)), places);
    assert.ok(spans.has("$.mm.a"));
  }
});

// The reader's time budget at the length limit. On CI runners this test measured several times slower than on a
// laptop, so CI gets four times as long.
const BUDGET = process.env.CI ? 60 : 15;

test("a text of same keys reads in one pass", () => {
  const text = `{${Array.from({ length: 2_000 }, (_, i) => `"k${i}":1`).join(",")},${Array(1_900).fill('"a":{"b":1}').join(",")}}`;
  const start = performance.now();
  assert.equal(read(text).replaced.length, 1_899);
  // Searching every place for each key took 30 times as long.
  assert.ok(performance.now() - start < BUDGET * 10);
});

test(`reads 32,768 characters within ${BUDGET} ms`, () => {
  const items = Array.from({ length: 400 }, (_, i) => ({
    id: `txn_${i}`,
    status: "processor_declined",
    processorResponseCode: "2001",
    risk: { a: [1, 2, 3] },
  }));
  const text = JSON.stringify(items, null, 2).slice(0, 32_768);
  read(text, { close: true });
  const times = Array.from({ length: 5 }, () => {
    const start = performance.now();
    read(text, { close: true });
    return performance.now() - start;
  });
  assert.ok(Math.min(...times) <= BUDGET, `${Math.min(...times).toFixed(1)} ms`);
});
