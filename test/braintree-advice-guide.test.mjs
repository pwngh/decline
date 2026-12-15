import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";
import { inspect, lookup } from "@pwngh/decline";
import { readMerchantAdvice } from "../docs/examples/braintree-advice.mjs";

const suite = JSON.parse(readFileSync(new URL("../docs/merchant-test-vectors.json", import.meta.url)));
function transaction(id) {
  return suite.cases.find(entry => entry.id === "braintree-" + id).input.response.transaction;
}

const debit = { merchantAccountId: "account-1", transactionId: "txn-1", agreementId: "agreement-1" };
const declined = { ...transaction("processor-declined-advice-21"), type: "sale",
  merchantAccountId: debit.merchantAccountId, id: debit.transactionId };
function verify(sale, record, target) {
  const output = readMerchantAdvice(sale, record);
  const report = inspect({ processor: "braintree", operation: "transaction", response: sale });
  assert.deepEqual(output.report, report);
  assert.deepEqual(output.advice, report.signals?.find(signal => signal.field === "merchantAdviceCode")?.result ?? null);
  assert.deepEqual(output.appliesTo, target);
  return output;
}

test("the published usage snippet imports its downloadable example", () => {
  const page = readFileSync(new URL("../docs/usage.html", import.meta.url), "utf8");
  const section = page.split('id="braintree-advice">')[1].split("</pre>")[0];
  assert.ok(section.includes('href="examples/braintree-advice.mjs" download'));
  const code = section.split("<pre><code>")[1].replace(/<[^>]+>/g, "");
  assert.equal(code, 'import { readMerchantAdvice } from "./braintree-advice.mjs";\n\n' +
    'const { report, advice, appliesTo } = readMerchantAdvice(\n  result,\n  recurringDebit,\n);');
  for (const kind of ["inspection", "merchant-advice", "advice-target"]) {
    assert.ok(section.includes(`data-fields="${kind}"`) && page.includes(`<template id="fields-${kind}">`));
  }
});

test("03 identifies this payment and 21 requires an attributable recurring debit", () => {
  for (const recurring of [true, false]) {
    const sale = { success: false, transaction: { ...declined, merchantAdviceCode: "03", recurring } };
    const { report, advice } = verify(sale, undefined, { transactionId: debit.transactionId });
    assert.equal(report.primary.reason, "insufficient_funds");
    assert.equal(report.primary.baseAction, "contact_customer");
    assert.deepEqual(advice, lookup({ processor: "braintree", field: "merchantAdviceCode", code: "03" }));
  }
  for (const fields of [{}, {recurring: true}, {processorResponseType: "soft_declined"}]) {
    const { advice } = verify({ success: false, transaction: { ...declined, ...fields } }, debit,
      { agreementId: debit.agreementId });
    assert.deepEqual(advice, lookup({ processor: "braintree", field: "merchantAdviceCode", code: "21" }));
  }
  for (const wrongRecord of [undefined, {}, { ...debit, transactionId: "other" },
    { ...debit, merchantAccountId: "different-account" }, { ...debit, merchantAccountId: undefined },
    { ...debit, agreementId: " " }]) {
    verify({ success: false, transaction: { ...declined, recurring: true } }, wrongRecord, null);
  }
});

test("unsupported and contradictory evidence stays observable without an action target", () => {
  for (const changes of [
    { type: undefined }, { type: "unexpected" }, { status: undefined }, { status: "authorized" },
    { processorResponseCode: undefined }, { processorResponseCode: "9999" }, { processorResponseCode: "1000" },
    { processorResponseCode: "2035" }, { processorResponseType: "approved" }, { processorResponseType: "new" },
    { processorResponseType: "hard_declined" }, { gatewayRejectionReason: "cvv" },
    { processorSettlementResponseCode: "4001" }, transaction("settlement-declined"),
    transaction("refund-authorization-declined"), { id: " " }, { merchantAccountId: undefined }, { recurring: false },
    { merchantAdviceCode: null }, { merchantAdviceCode: "02" }, { merchantAdviceCode: "99" },
  ]) {
    verify({ success: false, transaction: { ...declined, ...changes } }, debit, null);
  }
  for (const sale of [null, {}, { success: true, transaction: declined }, { transaction: declined },
    { success: false, transaction: { merchantAdviceCode: "21" } }]) {
    verify(sale, debit, null);
  }
});
