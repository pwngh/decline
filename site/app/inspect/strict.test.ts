// The strict value rule: which keys name something personal, and which values may be written out.
import assert from "node:assert/strict";
import { test } from "node:test";
import operations from "../../../clients/operations.json" with { type: "json" };
import { sensitiveKey, strictCode, strictValue } from "./strict.ts";
import { bindings } from "./vocabulary.ts";

const FRAGMENTS = `name email phone address street line1 line2 city locality region province zip postal country ip device fingerprint
bin iin last4 last_4 exp cvv cvc pan number account routing iban token secret key password id reference ref url href
uri description message text note comment memo customer payer holder company business metadata custom user login
dob birth ssn tax national plan subscriber`.split(/\s+/u);

test("each fragment is sensitive as a whole key", () => {
  for (const fragment of FRAGMENTS) assert.equal(sensitiveKey(fragment), true, fragment);
});

test("keys are read as words", () => {
  for (const key of ["firstName", "billing_city", "last_4", "customerId", "ipAddress", "cardBin", "billingcity", "username"]) {
    assert.equal(sensitiveKey(key), true, key);
  }
  for (const key of ["provider", "valid", "paid", "shipping", "recipient", "combined", "expected", "ccexp", "status", "decline_code"]) {
    assert.equal(sensitiveKey(key), false, key);
  }
  assert.equal(sensitiveKey("avsPostalCodeResponseCode"), true);
});

test("a binding field is never sensitive under its own operation", () => {
  for (const key of ["transactionResponse.cvvResultCode", "messages.message[].code"]) {
    assert.equal(sensitiveKey(key, "authorize.net transaction"), false, key);
    assert.equal(sensitiveKey(key), true, key);
  }
  assert.equal(sensitiveKey("messages.message[0].code", "authorize.net transaction"), false);
  for (const [name, binding] of Object.entries(operations)) {
    const operation = `${binding.processor} ${name.split(".")[1]}`;
    for (const field of bindings(binding.processor, name.split(".")[1]!)) assert.equal(sensitiveKey(field, operation), false, `${operation} ${field}`);
  }
});

test("only values shaped like codes pass", () => {
  for (const value of ["Ada Quillfeather", "4111111111111111", "tok_private_test", "ada.quillfeather@example.com", "+1 (555) 010-9999"]) {
    assert.equal(strictCode(value), false, value);
  }
  for (const value of ["192.168.0.1", "2001:db8::1", "123e4567-e89b-12d3-a456-426614174000", "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9", "ab12cd34ef56"]) {
    assert.equal(strictCode(value), false, value);
  }
  for (const value of ["customer_1735", "order-20931", "user4411"]) assert.equal(strictCode(value), false, value);
  for (const value of ["", " 2001", "a".repeat(25), true, null, {}]) assert.equal(strictCode(value), false, String(value));
  for (const value of ["2001", "R10", "do_not_honor", 21, "05", "PMT-1004", "ERR_2001"]) assert.equal(strictCode(value), true, String(value));
});

test("a code must match its field's pattern", () => {
  assert.equal(strictCode("M", "[A-Z]"), true);
  assert.equal(strictCode("MM", "[A-Z]"), false);
  assert.equal(strictCode("E00027", "[EI][0-9]{5}"), true);
});

test("any other value also needs a key that names nothing personal", () => {
  assert.equal(strictValue("Declined", "status"), true);
  assert.equal(strictValue(false, "approved"), true);
  assert.equal(strictValue("gold", "plan"), false);
  assert.equal(strictValue("Declined", "customer.status"), false);
  assert.equal(strictValue("Ada Quillfeather", "status"), false);
});
