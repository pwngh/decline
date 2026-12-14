import assert from "node:assert/strict";
import test from "node:test";
import { decline, lookup, processors } from "@pwngh/decline";

const invalid = { error: "invalid_input" };
const portico = "http://Hps.Exchange.PosGateway";
const soap = `<s:Envelope xmlns:s="http://schemas.xmlsoap.org/soap/envelope/"><s:Body>
  <PosResponse xmlns="${portico}"><Ver1.0><Header><GatewayRspCode>00</GatewayRspCode></Header></Ver1.0></PosResponse>
</s:Body></s:Envelope>`;

const cases = [
  ["authorizeNet", "transaction", "authorize.net", "json", "transactionResponse.responseCode", "4",
    { messages: { resultCode: "Ok", message: [{ code: "I00001" }] }, transactionResponse: { responseCode: "4" } }],
  ["stripe", "error", "stripe", "v1", "error.decline_code", "insufficient_funds",
    { error: { type: "card_error", code: "card_declined", decline_code: "insufficient_funds" } }],
  ["nmi", "payment", "nmi", "direct-post", "response_code", "201", "response=2&response_code=201"],
  ["affiniPay", "charge", "affinipay", "chargeio-v1", "messages[].code", "card_declined_insufficient_funds",
    { messages: [{ code: "card_declined_insufficient_funds", level: "error", facility: "payment_processor" }] }],
  ["square", "error", "square", "v2", "errors[].code", "INSUFFICIENT_FUNDS",
    { errors: [{ code: "INSUFFICIENT_FUNDS", category: "PAYMENT_METHOD_ERROR" }] }],
  ["paypal", "order", "paypal", "orders-v2", "status", "COMPLETED",
    { status: "COMPLETED", purchase_units: [{ payments: { captures: [{ status: "DECLINED", processor_response: { response_code: "5120" } }] } }] }],
  ["usaEpay", "transaction", "usaepay", "rest-v2", "result_code", "D", { result_code: "D" }],
  ["stax", "transaction", "stax", "stax-pay", "status", "FAILED", { status: "FAILED", success: false }],
  ["adyen", "payment", "adyen", "checkout-v72-payments", "resultCode", "Refused", { resultCode: "Refused", refusalReasonCode: "12" }],
  ["braintree", "transaction", "braintree", "node", "status", "processor_declined",
    { success: false, transaction: { status: "processor_declined", processorResponseType: "soft_declined", processorResponseCode: "2001" } }],
  ["checkout", "payment", "checkout.com", "payments-201", "response_code", "20051", { status: "Declined", response_code: "20051" }],
  ["dwolla", "transfer", "dwolla", "ach-transfers", "status", "failed", { status: "failed" }],
  ["worldpay", "payment", "worldpay", "access-card-payments-v7", "outcome", "refused", { outcome: "refused" }],
  ["plaid", "authError", "plaid", "auth-get-2020-09-14", "error_code", "ITEM_LOGIN_REQUIRED",
    { error_type: "ITEM_ERROR", error_code: "ITEM_LOGIN_REQUIRED" }],
  ["quickbooks", "error", "quickbooks", "payments-v4", "errors[].code", "PMT-1000", { errors: [{ code: "PMT-1000" }] }],
  ["clover", "chargeError", "clover", "ecommerce-v1", "error.code", "card_declined", { error: { type: "card_error", code: "card_declined" } }],
  ["heartland", "gateway", "heartland", "portico-soap-v1", "Header.GatewayRspCode", "0", soap],
  ["fiserv", "payment", "fiserv", "ipg-rest-v2", "transactionResult", "DECLINED", { transactionResult: "DECLINED", transactionState: "DECLINED" }],
  ["elavon", "sale", "elavon", "converge-xml-v1", "ssl_result_message", "PARTIAL APPROVAL",
    "<txn><ssl_result>0</ssl_result><ssl_result_message>PARTIAL APPROVAL</ssl_result_message></txn>"],
  ["jpmorgan", "payment", "jpmorgan", "online-payments-v2", "responseCode", "INSUFFICIENT_FUNDS",
    { responseStatus: "DENIED", transactionState: "DECLINED", responseCode: "INSUFFICIENT_FUNDS" }],
  ["nuvei", "sale", "nuvei", "rest-v2-card-sale", "result.status", "approved",
    { transactionType: "Sale", result: { status: "approved" } }],
  ["nacha", "returnEntry", "nacha", "ach", "returnCode", "R01", { returnCode: "R01" }],
  ["iso8583", "response1987", "iso8583", "iso8583tool-spec87ascii", "39", "05", { mti: "0110", fields: { "39": "05" } }],
  ["visa", "declineResponse", "visa", "core-rules-2026-10-24", "responseCode", "N7", { responseCode: "N7" }],
];

test("The public examples cover every catalog provider and standard", () => {
  assert.deepEqual(new Set(cases.map(row => row[2])), new Set(processors().map(profile => profile.processor)));
});

for (const [provider, method, processor, api, field, code, body] of cases) {
  test(`${provider}.${method} returns the full qualified lookup`, () => {
    const expected = lookup({ processor, api, field, code });
    assert.ok(expected.sources?.length);
    assert.deepEqual(decline[provider][method](body), expected);
  });
}

test("Authorize.net keeps the hold, envelope, verification, and individual errors distinct", () => {
  const match = (field, code) => lookup({ processor: "authorize.net", api: "json", field, code });
  const body = {
    messages: { resultCode: "Error", message: [{ code: "E00027" }] },
    transactionResponse: { responseCode: "4", avsResultCode: "N", errors: [{ errorCode: "153" }, { errorCode: "155" }] },
  };
  const field = "transactionResponse.errors[].errorCode";
  assert.deepEqual(decline.authorizeNet.transaction(body), match("transactionResponse.responseCode", "4"));
  assert.deepEqual(decline.authorizeNet.transaction(body, { field: "transactionResponse.avsResultCode" }), match("transactionResponse.avsResultCode", "N"));
  assert.deepEqual(decline.authorizeNet.transaction(body, { field }), { error: "multiple_matches", field, count: 2 });
  assert.deepEqual(decline.authorizeNet.transaction(body, { field, index: 1 }), match(field, "155"));
  assert.deepEqual(decline.authorizeNet.transaction(body, { field, index: 2 }), invalid);
  assert.deepEqual(decline.authorizeNet.transaction({ messages: body.messages }), match("messages.message[].code", "E00027"));
  assert.deepEqual(decline.authorizeNet.transaction({ transactionResponse: { responseCode: "04" } }), match("transactionResponse.responseCode", "04"));
  assert.deepEqual(decline.authorizeNet.transaction({ transactionResponse: { responseCode: 4 } }), invalid);
});

test("Stripe keeps the original spelling and returns only the lookup result", () => {
  const body = { error: { type: "card_error", code: "card_declined", decline_code: "future_example", message: "private-synthetic-value" } };
  const match = (field, code) => lookup({ processor: "stripe", api: "v1", field, code });
  assert.deepEqual(decline.stripe.error(body), match("error.decline_code", "future_example"));
  assert.deepEqual(decline.stripe.error({ error: { type: "card_error", code: "card_declined" } }), match("error.code", "card_declined"));
  assert.deepEqual(decline.stripe.error({ error: { type: "card_error" } }), match("error.type", "card_error"));
  assert.deepEqual(decline.stripe.error({ error: { decline_code: 4, message: "private-synthetic-value" } }), invalid);
  assert.deepEqual(decline.stripe.error(body, { field: "error.message" }), invalid);
  assert.deepEqual(decline.stripe.error({ nested: body }), invalid);
});

test("PayPal leaves each payment in its purchase unit and distinguishes the order status", () => {
  const field = "processor_response.response_code";
  const capture = { status: "DECLINED", processor_response: { response_code: "5120" } };
  const authorization = { status: "CREATED", processor_response: { response_code: "0000" } };
  const order = { status: "COMPLETED", purchase_units: [{ payments: { captures: [capture] } }, { payments: { authorizations: [authorization] } }] };
  const match = code => lookup({ processor: "paypal", api: "orders-v2", field, code });
  assert.deepEqual(decline.paypal.order(order, { field }), { error: "multiple_matches", field, count: 2 });
  assert.deepEqual(decline.paypal.order(order, { field, index: 0 }), match("5120"));
  assert.deepEqual(decline.paypal.order(order, { field, index: 1 }), match("0000"));
});

test("Providers use only fields in the selected response contract", () => {
  const txn = { status: "settlement_declined", processorResponseCode: "1000", processorSettlementResponseCode: "4001" };
  assert.deepEqual(decline.braintree.transaction(txn), lookup({ processor: "braintree", api: "node", field: "status", code: "settlement_declined" }));
  assert.deepEqual(decline.braintree.transaction({ success: false, verification: { status: "gateway_rejected" } }), invalid);
  assert.deepEqual(decline.nuvei.sale({ result: { status: "declined", errors: { code: "1000.1167" } } }, { field: "result.errors.code" }),
    lookup({ processor: "nuvei", api: "rest-v2-card-sale", field: "result.errors.code", code: "1000.1167" }));
  assert.deepEqual(decline.nuvei.sale({ result: { errors: [{ code: "1000.1167" }] } }, { field: "result.errors.code" }), invalid);
  for (const transactionType of ["Auth", "Refund"]) {
    assert.deepEqual(decline.nuvei.sale({ transactionType, result: { status: "approved" } }), invalid);
  }
  assert.deepEqual(decline.heartland.gateway(soap.replace(portico, "urn:unrelated")), invalid);
  assert.deepEqual(decline.elavon.sale("<txn><errorCode>3000</errorCode><ssl_result_message>APPROVAL</ssl_result_message></txn>"),
    lookup({ processor: "elavon", api: "converge-xml-v1", field: "errorCode", code: "3000" }));
  assert.deepEqual(decline.jpmorgan.payment({ responseStatus: "SUCCESS", transactionState: "AUTHORIZED" }),
    lookup({ processor: "jpmorgan", api: "online-payments-v2", field: "transactionState", code: "AUTHORIZED" }));
});

test("Nacha return records and ISO field 39 preserve their wire spellings", () => {
  const record = "799R01" + "0".repeat(15) + " ".repeat(6) + "0".repeat(8) + " ".repeat(44) + "0".repeat(15);
  assert.equal(record.length, 94);
  assert.deepEqual(decline.nacha.returnEntry(record + "\r\n"), lookup({ processor: "nacha", api: "ach", field: "returnCode", code: "R01" }));
  assert.deepEqual(decline.nacha.returnEntry(record.slice(1)), invalid);
  assert.deepEqual(decline.iso8583.response1987({ mti: "0110", fields: { "39": 5 } }), invalid);
});

test("Wire conversions are specific to the provider field", () => {
  assert.deepEqual(decline.usaEpay.transaction({ errorcode: 155 }, { field: "errorcode" }),
    lookup({ processor: "usaepay", api: "rest-v2", field: "errorcode", code: "155" }));
  assert.deepEqual(decline.stax.transaction({ success: false }, { field: "success" }),
    lookup({ processor: "stax", api: "stax-pay", field: "success", code: "false" }));
  assert.deepEqual(decline.adyen.payment({ resultCode: "Refused", refusalReasonCode: 12 }, { field: "refusalReasonCode" }), invalid);
});

test("Authorize.net approval requires a successful request envelope", () => {
  const transactionResponse = { responseCode: "1" };
  const field = "transactionResponse.responseCode";
  assert.deepEqual(decline.authorizeNet.transaction({ transactionResponse }), invalid);
  assert.deepEqual(decline.authorizeNet.transaction({ transactionResponse }, { field }), invalid);
  assert.deepEqual(decline.authorizeNet.transaction({ transactionResponse, messages: { resultCode: "Error" } }, { field }), invalid);
  assert.deepEqual(decline.authorizeNet.transaction(Object.assign(Object.create({ messages: { resultCode: "Ok" } }), { transactionResponse })), invalid);
  assert.deepEqual(decline.authorizeNet.transaction({ transactionResponse, messages: { resultCode: "Error" } }),
    lookup({ processor: "authorize.net", api: "json", field: "messages.resultCode", code: "Error" }));
  assert.deepEqual(decline.authorizeNet.transaction({ transactionResponse, messages: { resultCode: "Ok" } }),
    lookup({ processor: "authorize.net", api: "json", field: "transactionResponse.responseCode", code: "1" }));
  assert.deepEqual(decline.authorizeNet.transaction({ messages: { resultCode: "Ok" } }), invalid);
});

test("Authorize.net reporting reads the transaction lifecycle status from Get Transaction Details", () => {
  const { getTransactionDetails } = decline.authorizeNet;
  const match = (field, code) => lookup({ processor: "authorize.net", api: "json", field, code });
  const field = "transaction.transactionStatus";
  for (const transactionStatus of ["authorizedPendingCapture", "settledSuccessfully", "FDSPendingReview"]) {
    const body = {
      messages: { resultCode: "Ok", message: [{ code: "I00001" }] },
      transaction: { transactionStatus, responseReasonCode: "1", transId: "synthetic-private-id" },
    };
    const result = getTransactionDetails(JSON.stringify(body));
    assert.deepEqual(result, match(field, transactionStatus));
    assert.ok(result.sources.length);
    assert.deepEqual(getTransactionDetails(body, { field: "transaction.responseReasonCode" }), match("transaction.responseReasonCode", "1"));
    assert.deepEqual(decline.authorizeNet.transaction(body), invalid);
    assert.deepEqual(getTransactionDetails(body, { field: "transaction.transId" }), invalid);
  }
  assert.deepEqual(getTransactionDetails({ transaction: { transactionStatus: "FdsPendingReview" } }), match(field, "FdsPendingReview"));
  for (const body of [
    { transactionStatus: "FDSPendingReview" },
    { transactionResponse: { transactionStatus: "FDSPendingReview" } },
    { messages: { resultCode: "Error" }, transaction: { transactionStatus: "settledSuccessfully" } },
    { transaction: { transactionStatus: 4 } },
  ]) assert.deepEqual(getTransactionDetails(body), invalid);
});

test("Named response options reject malformed input and unrelated fields", () => {
  const read = decline.square.error;
  const good = { errors: [{ code: "INSUFFICIENT_FUNDS", detail: "private-synthetic-value" }] };
  const expected = lookup({ processor: "square", api: "v2", field: "errors[].code", code: "INSUFFICIENT_FUNDS" });
  for (const body of [null, [], "{", '{"errors":[]}', { errors: { code: "INSUFFICIENT_FUNDS" } },
    { errors: [Object.create({ code: "INSUFFICIENT_FUNDS" })] }]) assert.deepEqual(read(body), invalid);
  for (const options of [null, [], { index: -1 }, { index: "0" }, { index: 0.1 }, { index: 1 },
    { field: "errors[].detail" }, { field: undefined }, { body: good }]) assert.deepEqual(read(good, options), invalid);
  assert.deepEqual(read(JSON.stringify(good), { field: "errors[].code", index: 0 }), expected);
  assert.deepEqual(read(Object.create({ errors: good.errors })), invalid);
});

test("Secondary operations select their own resource and field", () => {
  const match = (processor, api, field, code) => lookup({ processor, api, field, code });
  assert.deepEqual(decline.paypal.captureError({ details: [{ issue: "PREVIOUS_REQUEST_IN_PROGRESS" }] }),
    match("paypal", "orders-v2-capture", "details[].issue", "PREVIOUS_REQUEST_IN_PROGRESS"));
  assert.deepEqual(decline.dwolla.failure({ code: "R01" }), match("dwolla", "ach-transfers", "code", "R01"));
  assert.deepEqual(decline.dwolla.event({ topic: "transfer_failed" }), match("dwolla", "ach-failure-events", "topic", "transfer_failed"));
  const callback = { messages: { resultCode: "Ok", message: [{ code: "I_WC_01" }] }, opaqueData: { dataValue: "test-only" } };
  assert.deepEqual(decline.authorizeNet.acceptJs(callback), match("authorize.net", "accept-js", "messages.resultCode", "Ok"));
  assert.deepEqual(decline.authorizeNet.transaction(callback), invalid);
});

test("Sparse payment fields preserve source indices and report actual matches", () => {
  const field = "processor_response.response_code";
  const read = (captures, options = {}) => decline.paypal.order({ purchase_units: [{ payments: { captures } }] }, { field, ...options });
  assert.deepEqual(read([{}, {}]), invalid);
  const declined = { processor_response: { response_code: "5120" } };
  const match = lookup({ processor: "paypal", api: "orders-v2", field, code: "5120" });
  assert.deepEqual(read([{}, declined]), match);
  assert.deepEqual(read([{}, declined], { index: 0 }), invalid);
  assert.deepEqual(read([{}, declined], { index: 1 }), match);
  assert.deepEqual(read([{}, declined, {}, declined]), { error: "multiple_matches", field, count: 2, indices: [1, 3] });
});

test("Nullable Stripe details fall back to the next documented field", () => {
  const error = { type: "card_error", code: "card_declined", decline_code: null };
  const match = (field, code) => lookup({ processor: "stripe", api: "v1", field, code });
  assert.deepEqual(decline.stripe.error({ error }), match("error.code", "card_declined"));
  assert.deepEqual(decline.stripe.error({ error: { ...error, code: null } }), match("error.type", "card_error"));
  assert.deepEqual(decline.stripe.error({ error }, { field: "error.decline_code" }), invalid);
});

test("Free text and request frames cannot become a named payment result", () => {
  const sale = "<txn><ssl_result>1</ssl_result><ssl_result_message>Customer Sample</ssl_result_message></txn>";
  assert.deepEqual(decline.elavon.sale(sale), lookup({ processor: "elavon", api: "converge-xml-v1", field: "ssl_result", code: "1" }));
  assert.deepEqual(decline.elavon.sale(sale, { field: "ssl_result_message" }), invalid);
  for (const mti of ["0100", "1210", 110, "four"]) {
    assert.deepEqual(decline.iso8583.response1987({ mti, fields: { "39": "00" } }), invalid);
  }
});

test("Checkout.com accepts both published five-digit encodings", () => {
  const match = code => lookup({ processor: "checkout.com", api: "payments-201", field: "response_code", code });
  for (const response_code of ["10000", 10000]) {
    assert.deepEqual(decline.checkout.payment({ response_code }), match("10000"));
  }
  assert.deepEqual(decline.checkout.payment({ response_code: "00001" }), match("00001"));
  assert.deepEqual(decline.checkout.payment({ response_code: "200N7" }), match("200N7"));
  for (const response_code of [1, 1000, 10000.5, 100000]) {
    assert.deepEqual(decline.checkout.payment({ response_code }), invalid);
  }
});

test("A transaction decline takes precedence over the generic request error", () => {
  const field = "transactionResponse.responseCode";
  const body = { messages: { resultCode: "Error", message: [{ code: "E00027" }] },
    transactionResponse: { responseCode: "2", errors: [{ errorCode: "2" }] } };
  const payment = decline.authorizeNet.transaction(body);
  assert.deepEqual(payment, lookup({ processor: "authorize.net", api: "json", field, code: "2" }));
  assert.equal(payment.reason, "payment_declined");
});
