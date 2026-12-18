// Format and Minify: new whitespace between the tokens of the person's JSON, and nothing else changed.
import assert from "node:assert/strict";
import { describe, test } from "node:test";
import { pretty, reindent } from "./format.ts";
import { MAX_INPUT } from "./limits.ts";

const STRIPE = { error: { type: "card_error", code: "card_declined", decline_code: "insufficient_funds", charge: "ch_1", param: null } };

describe("pretty", () => {
  test("writes JSON as JSON.stringify does with two spaces", () => {
    const value = { a: [1, 2, { b: true }], c: { d: null, e: "x" }, f: [[], {}], g: [{}] };
    assert.equal(pretty(JSON.stringify(value)), JSON.stringify(value, null, 2));
    assert.equal(pretty(JSON.stringify(STRIPE)), JSON.stringify(STRIPE, null, 2));
    assert.equal(pretty(`[1,"a",[2]]`), JSON.stringify([1, "a", [2]], null, 2));
  });

  test("keeps every token as written: numbers, escapes, duplicate keys and spaces inside strings", () => {
    const text = `{"amount":10.50,"big":12345678901234567890,"e":1E+3,"text":"a, b: {c} [d] \\"e\\" \\u00e9\\\\","a":1,"a":2}`;
    assert.equal(
      pretty(text),
      [
        "{",
        '  "amount": 10.50,',
        '  "big": 12345678901234567890,',
        '  "e": 1E+3,',
        '  "text": "a, b: {c} [d] \\"e\\" \\u00e9\\\\",',
        '  "a": 1,',
        '  "a": 2',
        "}",
      ].join("\n"),
    );
  });

  test("reads past whitespace around the JSON and between its tokens", () => {
    assert.equal(pretty(`\n  { "a" :\t[ 1 ,\r\n 2 ] , "b" : { } }  \n`), '{\n  "a": [\n    1,\n    2\n  ],\n  "b": {}\n}');
  });

  test("gives nothing for text Format leaves alone", () => {
    for (const text of ["", "2001", '"2001"', "true", "null", "{}", "[]", " [ ] ", '{"a":1', '{"a":1}}', "{'a':1}", "[1,]", "processorResponseCode=2001"]) {
      assert.equal(pretty(text), undefined, text);
    }
    assert.equal(pretty(`[${"1,".repeat(MAX_INPUT / 2)}1]`), undefined);
  });
});

describe("reindent", () => {
  test("with no indent, takes out every space between tokens and keeps those in strings", () => {
    const text = JSON.stringify(STRIPE, null, 2);
    assert.equal(reindent(text, ""), JSON.stringify(STRIPE));
    assert.equal(reindent('{ "a b" : [ "c, d" , { } , [ ] ] }', ""), '{"a b":["c, d",{},[]]}');
  });

  test("Format and Minify undo each other", () => {
    const compact = `{"a":[1,{"b":"x y"}],"c":{},"d":[]}`;
    assert.equal(reindent(reindent(compact, "  "), ""), compact);
    const formatted = JSON.stringify(JSON.parse(compact), null, 2);
    assert.equal(reindent(reindent(formatted, ""), "  "), formatted);
  });
});
