import assert from "node:assert/strict";
import test from "node:test";
import { decodeBody } from "../clients/javascript/wire.mjs";

const portico = "http://Hps.Exchange.PosGateway";
const soap11 = "http://schemas.xmlsoap.org/soap/envelope/";
const soap12 = "http://www.w3.org/2003/05/soap-envelope";

test("JSON preserves decoded types, amount-independent codes, and exact strings", () => {
  const response = { error_code: "00047", status: "Sent for Settlement", success: false, errorcode: 47 };
  assert.deepEqual(decodeBody(`\uFEFF${JSON.stringify(response)}`, "json"), response);
  assert.equal(decodeBody(response, "json"), response);
  assert.equal(decodeBody("[]", "json"), undefined);
  assert.equal(decodeBody("null", "json"), undefined);
  assert.equal(decodeBody("{", "json"), undefined);
});

test("form decoding preserves significant spaces, leading zeros, and repeated keys", () => {
  const payload = "UMerrorcode=00012&UMavsResultCode=XX%20&UMresult=D&UMresult=A&UMresult=P&literal=%2B+&__proto__=entry";
  for (const body of [payload, new URLSearchParams(payload)]) {
    const response = decodeBody(body, "form");
    assert.equal(response.UMerrorcode, "00012");
    assert.equal(response.UMavsResultCode, "XX ");
    assert.deepEqual(response.UMresult, ["D", "A", "P"]);
    assert.equal(response.literal, "+ ");
    assert.equal(response.__proto__, "entry");
  }
  const decoded = { UMerrorcode: "00012", UMavsResultCode: "   " };
  assert.equal(decodeBody(decoded, "form"), decoded);
  assert.equal(decodeBody(["UMresult=A"], "form"), undefined);
});

test("Portico finds the provider body in SOAP 1.1 and 1.2 and accepts a bare PosResponse", () => {
  const providerBody = `<p:PosResponse xmlns:p="${portico}">
    <p:Ver1.0>
      <p:Header><p:GatewayRspCode> +000 </p:GatewayRspCode></p:Header>
      <p:Transaction><p:CheckQuery><p:TransactionStatus>Reinitiated</p:TransactionStatus></p:CheckQuery></p:Transaction>
    </p:Ver1.0>
  </p:PosResponse>`;
  const expected = { Header: { GatewayRspCode: "0" }, CheckQuery: { TransactionStatus: "Reinitiated" } };
  assert.deepEqual(decodeBody(providerBody, "heartland"), expected);
  for (const namespace of [soap11, soap12]) {
    const envelope = `<s:Envelope xmlns:s="${namespace}"><s:Header/>
      <s:Body>${providerBody}</s:Body></s:Envelope>`;
    assert.deepEqual(decodeBody(envelope, "heartland"), expected);
  }
  const decoded = { PosResponse: { "Ver1.0": { Header: { GatewayRspCode: 0 }, Transaction: expected } } };
  assert.deepEqual(decodeBody(decoded, "heartland"), expected);
  assert.deepEqual(decodeBody({ Header: { GatewayRspCode: "-000" } }, "heartland"), { Header: { GatewayRspCode: "0" } });
});

test("Portico ignores unrelated tags and rejects invalid namespaces and integer spellings", () => {
  const response = (value) => `<PosResponse xmlns="${portico}">
    <Ver1.0><Header><GatewayRspCode>${value}</GatewayRspCode></Header></Ver1.0>
  </PosResponse>`;
  assert.deepEqual(decodeBody(response("-2147483648"), "heartland"), { Header: { GatewayRspCode: "-2147483648" } });
  for (const value of ["0.0", "1e2", "2147483648", "0 0", "&#160;0", "<nested>0</nested>"]) {
    assert.equal(decodeBody(response(value), "heartland"), undefined);
  }
  assert.equal(decodeBody(response("0").replace(portico, "urn:unrelated"), "heartland"), undefined);
  assert.equal(decodeBody(`<Envelope><Body>${response("0")}</Body></Envelope>`, "heartland"), undefined);
  assert.equal(decodeBody(`<Wrapper>${response("0")}</Wrapper>`, "heartland"), undefined);
  assert.equal(decodeBody(`<PosResponse xmlns="${portico}"><Ver1.0><Transaction><CreditSale>
    <RspCode>00</RspCode></CreditSale></Transaction></Ver1.0></PosResponse>`, "heartland"), undefined);
});

test("Converge reads only direct txn fields and preserves provider spelling", () => {
  const input = "<?xml version='1.0'?><txn><ssl_result>0</ssl_result><ssl_result_message><![CDATA[PARTIAL APPROVAL]]></ssl_result_message><ssl_issuer_response>00</ssl_issuer_response><detail><errorCode>4000</errorCode></detail></txn>";
  assert.deepEqual(decodeBody(input, "elavon"), { ssl_result: "0", ssl_result_message: "PARTIAL APPROVAL", ssl_issuer_response: "00" });
  assert.deepEqual(decodeBody("<txn><ssl_result_message> A &amp; B </ssl_result_message></txn>", "elavon"), { ssl_result_message: " A & B " });
  assert.deepEqual(decodeBody("<txn><errorCode>4000</errorCode></txn>", "elavon"), { errorCode: "4000" });
  for (const invalid of [
    "<txn xmlns='urn:unrelated'><ssl_result>0</ssl_result></txn>",
    "<other><txn><ssl_result>0</ssl_result></txn></other>",
    "<txn><detail><ssl_result>0</ssl_result></detail></txn>",
    "<txn><ssl_result>0</ssl_result><ssl_result>1</ssl_result></txn>",
    "<txn><ssl_result>0</txn>",
    "<!DOCTYPE txn><txn><ssl_result>0</ssl_result></txn>",
    "<!DOCTYPE txn [<!ENTITY x SYSTEM 'urn:untrusted'>]><txn><ssl_result>&x;</ssl_result></txn>",
  ]) assert.equal(decodeBody(invalid, "elavon"), undefined);
});

test("Nacha extracts only bytes 4–6 of a single 94-byte 799 addenda", () => {
  const record = `799R01${" ".repeat(88)}`;
  for (const input of [record, `${record}\n`, `${record}\r\n`, { returnCode: "R01", unrelated: "R02" }]) {
    assert.deepEqual(decodeBody(input, "nacha"), { returnCode: "R01" });
  }
  for (const invalid of [
    "R01", record.slice(1), record.replace("799", "798"), record.replace("R01", "r01"),
    `${record}\n\n`, `${record}\n${record}`, { returnCode: 1 }, { other: "R01" },
  ]) assert.equal(decodeBody(invalid, "nacha"), undefined);
});

test("ISO 8583 uses decoded string field 39 and ignores annotation text and other fields", () => {
  const body = { mti: "0110", fields: { "2": "omitted", "39": "05" }, decoded: [{ path: "39", value: "00" }] };
  assert.deepEqual(decodeBody(JSON.stringify(body), "iso"), { "39": "05" });
  assert.deepEqual(decodeBody({ "39": "00" }, "iso"), { "39": "00" });
  assert.equal(decodeBody({ fields: { "39": 5 } }, "iso"), undefined);
  assert.equal(decodeBody({ decoded: body.decoded }, "iso"), undefined);
  assert.equal(decodeBody("0110000000000200000005", "iso"), undefined);
});
