import assert from "node:assert/strict";
import {createHash} from "node:crypto";
import test from "node:test";
import {decide, inspect, lookup} from "@pwngh/decline";
import {storedEntries} from "../clients/javascript/catalog-format.mjs";
import catalog from "../data/catalog.json" with {type: "json"};
import {decodeReference, encodeReference} from "../docs/share-inspection.mjs";

const stripe = error => ({processor: "stripe", operation: "error", response: {error}});
const scope = {processor: "stripe", api: "v1", field: "error.decline_code", code: "stolen_card"};
const parameters = row => Object.fromEntries(Object.keys(scope).map(key => [key, row[key]]));
const bytes = value => Buffer.from(JSON.stringify(value));
const optional = (key, value) => value === null ? {} : {[key]: value};

function* privacyValues() {
  const alphabet = [..."Aa1@%+/\\éβ漢😀\u2028\u0000"];
  for (let index = 0; index < 128; index++) {
    const seed = createHash("sha512").update(String(index)).digest();
    const text = Array.from({length: index}, (_, n) => alphabet[seed[n % seed.length] % alphabet.length]).join("");
    yield {
      customer_name: `Test ${text}`,
      pan: "400000" + String(seed.readUInt32BE()).padStart(10, "0"),
      email: `${text}@example.invalid`,
      token: `tok_${text}`,
    };
  }
}

test("retirement is monotone under mapped and unmapped secondary signals", () => {
  const cases = [
    {
      prefix: "stripe|v1|", primary: "error.decline_code", fields: ["error.code", "error.type"],
      unknown: ["future_gateway_code", "future_gateway_type"],
      make: (code, first, second) => stripe({decline_code: code, ...optional("code", first), ...optional("type", second)}),
    },
    {
      prefix: "braintree|node|", primary: "processorResponseCode", fields: ["merchantAdviceCode", "cvvResponseCode"],
      unknown: ["99", "Z"],
      make: (code, first, second) => ({processor: "braintree", operation: "transaction", response: {
        status: "processor_declined", processorResponseCode: code,
        ...optional("merchantAdviceCode", first), ...optional("cvvResponseCode", second),
      }}),
    },
    {
      prefix: "nmi|direct-post|", primary: "response_code", fields: ["avsresponse", "cvvresponse"],
      unknown: ["9", "Z"],
      make: (code, first, second) => ({processor: "nmi", operation: "payment",
        response: new URLSearchParams({response_code: code, ...optional("avsresponse", first),
          ...optional("cvvresponse", second)}).toString()}),
    },
  ];
  for (const {prefix, primary, fields, unknown, make} of cases) {
    const entries = field => catalog.entriesByScope[prefix + field].exact;
    const [processor, api] = prefix.split("|");
    const [first, second] = fields.map((field, index) => {
      const code = unknown[index];
      assert.equal(lookup({processor, api, field, code}).reason, "unknown");
      return [null, ...Object.keys(entries(field)), code];
    });
    for (const [code, row] of Object.entries(entries(primary))) {
      if (row.cardStatus !== "retire") continue;
      const baseline = decide(make(code, null, null)).primaryDecision;
      assert.equal(baseline.cardStatus, "retire");
      for (const a of first) {
        for (const b of second) {
          const request = make(code, a, b);
          const actual = decide(request).primaryDecision;
          assert.deepEqual(actual, baseline, JSON.stringify(request));
          assert.ok(!["retry", "no_action"].includes(actual.action));
        }
      }
    }
  }
});

test("unmapped repeated errors never authorize retry or no action", () => {
  const request = errors => ({processor: "square", operation: "error", response: {errors}});
  const retire = {code: "CARD_EXPIRED"};
  assert.equal(decide(request([retire])).primaryDecision.cardStatus, "retire");
  for (let ordinal = 0; ordinal < 64; ordinal++) {
    const missing = {code: `UNMAPPED_${ordinal}`};
    for (const errors of [[retire, missing], [missing, retire]]) {
      const result = decide(request(errors));
      assert.ok(result.report.signals.some(signal => signal.result.cardStatus === "retire"));
      assert.ok(!["retry", "no_action"].includes(result.primaryDecision?.action));
    }
  }
});

test("unbound private data changes zero bytes, including the sanitized reference", () => {
  const baseline = stripe({decline_code: "stolen_card", code: "card_declined"});
  const report = inspect(baseline);
  const inspected = bytes(report);
  const decided = bytes(decide(baseline));
  const lookedUp = bytes(lookup(scope));
  const reference = encodeReference(catalog, report.signals);
  assert.match(reference, /^#inspect=/u);
  const decoded = decodeReference(catalog, reference);
  assert.deepEqual(decoded.map(({result}) => parameters(result)), report.signals.map(({result}) => parameters(result)));
  for (const privateFields of privacyValues()) {
    const noisy = stripe({...baseline.response.error, ...privateFields, metadata: privateFields});
    noisy.response.customer = privateFields;
    for (const response of [noisy.response, JSON.stringify(noisy.response)]) {
      const request = {...noisy, response};
      const actual = inspect(request);
      assert.deepEqual(bytes(actual), inspected);
      assert.deepEqual(bytes(decide(request)), decided);
      assert.deepEqual(bytes(lookup(parameters(actual.primary))), lookedUp);
      assert.equal(encodeReference(catalog, actual.signals), reference);
      const enriched = actual.signals.map(signal => ({...signal, ...privateFields,
        result: {...signal.result, ...privateFields}}));
      assert.equal(encodeReference(catalog, enriched), reference);
    }
    assert.deepEqual(lookup({...scope, ...privateFields}), {error: "invalid_input"});
    assert.deepEqual(decide({...scope, ...privateFields}), {error: "invalid_input", issue: "invalid_parameters"});
  }
});

test("catalog rows and response decisions are referentially transparent", () => {
  for (const row of storedEntries(catalog)) {
    if (row.cardStatus !== "retire") continue;
    const field = Object.freeze(parameters(row));
    assert.equal(lookup(field).cardStatus, "retire");
    for (const operation of [lookup, decide]) {
      const first = operation(field);
      const reference = bytes(first);
      first.sources[0].quote = "modified result";
      assert.deepEqual(bytes(operation({...field})), reference);
    }
  }
  const request = stripe({decline_code: "stolen_card"});
  const input = bytes(request);
  for (const operation of [inspect, decide]) {
    const first = operation(request);
    const reference = bytes(first);
    const report = first.report ?? first;
    report.primary.sources[0].quote = "modified result";
    report.signals.length = 0;
    assert.deepEqual(bytes(operation(structuredClone(request))), reference);
    assert.deepEqual(bytes(request), input);
  }
});

test("invalid inputs return only the public error shape", () => {
  const invalid = {error: "invalid_input"};
  const parametersError = {...invalid, issue: "invalid_parameters"};
  for (const value of [null, 0, 1.2, true, [], [null], "Error at /private/input.mjs", {path: "/tmp/x"}]) {
    assert.deepEqual(lookup({...scope, code: value}), invalid);
    const error = typeof value === "string" ? {...invalid, issue: "invalid_lookup"} : parametersError;
    assert.deepEqual(decide({...scope, code: value}), error);
    const request = {...stripe({}), response: JSON.stringify([value])};
    assert.deepEqual(inspect(request), invalid);
    assert.deepEqual(decide(request), invalid);
  }
  const fail = () => { throw new Error("private path /tmp/internal.mjs"); };
  const throwingLookup = Object.defineProperty({...scope}, "code", {get: fail});
  const throwingInspection = stripe(Object.defineProperty({}, "decline_code", {get: fail}));
  const {proxy, revoke} = Proxy.revocable({...scope}, {});
  revoke();
  assert.deepEqual(lookup(throwingLookup), invalid);
  assert.deepEqual(lookup(proxy), invalid);
  assert.deepEqual(inspect(throwingInspection), invalid);
  assert.deepEqual(decide(throwingInspection), invalid);
});
