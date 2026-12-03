# Catalog coverage

Every key combines a processor, API, field and exact code. The local [coverage endpoint](http://127.0.0.1:3000/v1/processors) reports counts by field. A lookup that misses returns the original valid code and `reason: "unknown"`.

## Authorize.net JSON

| Response field | Published entries |
| --- | ---: |
| `messages.resultCode` | 2 |
| `messages.message[].code` | 71 |
| `transactionResponse.responseCode` | 5 |
| `transactionResponse.messages[].code` | 4 |
| `transactionResponse.errors[].errorCode` | 16 |
| `transactionResponse.avsResultCode` | 13 |
| `transactionResponse.cvvResultCode` | 5 |
| `transactionResponse.cavvResultCode` | 10 |
| `transaction.responseReasonCode` (Get Transaction Details) | 192 |

Codes 1–4 cover standard transaction statuses. Status 5 describes pending consent in the Authorize.net PayPal flow. The address, card-code and cardholder-authentication fields describe individual checks. CAVV values `5` and `6` are reserved and return unknown. Each entry links to evidence for its particular field. [Standard transaction statuses](https://developer.authorize.net/api/reference/features/credit-card-tutorial.html#Response_Code) · [Source notices](../THIRD_PARTY_NOTICES.md)

Version `0.8.0-dev.1` adds 15 subscription and seven mobile-device message codes to the API envelope. Six more codes have evidence in transaction errors and one in transaction messages. The numeric reporting field is separate from the response status and the error and message arrays returned when a transaction is created. [ARB parser](https://github.com/simplegeo/authorize/blob/7135f3ccc1a9a12ea7557a7033f30bf228b99cd3/authorize/arb.py#L29-L42) · [Mobile responses](https://github.com/badu/authorize.net/blob/bb8dda0e1d9156ebb77f7db414cc4036d6153e69/mobile.go#L40-L49) · [Get Transaction Details](https://developer.authorize.net/api/reference/index.html#transaction-reporting-get-transaction-details)

Version `0.21.0-dev.1` adds ten customer-profile errors, three subscription errors and two Accept Hosted token-request errors to `messages.message[].code`. For example, `E00144` directs the merchant to review the subscription’s last transaction before reactivation. `E00119` directs the developer to let the hosted form collect the payment details. [Response fields](https://developer.authorize.net/support/faqs.html) · [Subscription update](https://developer.authorize.net/api/reference/index.html#recurring-billing-update-a-subscription) · [Accept Hosted](https://developer.authorize.net/api/reference/features/accept-hosted.html)

The current reporting field points to the publisher’s numeric reason list. A historical reporting parser binds the field to a 192-member enum. This release uses 182 of those assignments and ten additional reasons from the Perl AIM lookup. All 192 published reporting identifiers also appear in an independent Go wire decoder. Some meanings concern legacy integrations or specific processors. Lookup describes the recorded transaction and does not establish whether a retired integration still accepts new payments. The enum’s fallback `0` and nine assignments whose historical and current sources disagree remain unknown in reporting. [Official reporting reference](https://developer.authorize.net/api/reference/index.html#transaction-reporting-get-transaction-details) · [Historical reporting conversion](https://github.com/AuthorizeNet/sdk-java/blob/8ff2789a64f8e4c09f628164edacffafb6e4a116/src/main/java/net/authorize/reporting/Result.java#L195-L200) · [JSON reporting fixture](https://github.com/stymiee/authnetjson/blob/05ba850df3a2b9d5c92f78bd5ffa5dc0b99ec27e/tests/Authnetjson/AuthnetJsonReportingTest.php#L650-L655) · [Licenses and source scope](../THIRD_PARTY_NOTICES.md)

The December 3, 2026 feed has 479 distinct identifiers, including one development placeholder. Of the 478 production identifiers, 266 have evidence in at least one published JSON field and 212 await further JSON-field evidence. Each column below counts distinct identifiers, once per row. The response columns cover the API envelope and transaction detail arrays. [Publisher’s code search and feed](https://developer.authorize.net/api/reference/responseCodes.html)

| Feed identifiers | Response only | Reporting only | Both | Unmapped | Placeholder |
| --- | ---: | ---: | ---: | ---: | ---: |
| Informational I codes | 6 | 0 | 0 | 5 | 1 |
| API E codes | 65 | 0 | 0 | 96 | 0 |
| Numeric reasons | 3 | 175 | 17 | 111 | 0 |

Run `python3 scripts/build_authorizenet.py --check` to reproduce 236 assignments from the reviewed sources. Use `--upstream-dir PATH` with copies named as in the script for offline verification. Run `python3 scripts/audit_authorizenet.py /path/to/responseCodes.json` to reproduce the table with a local copy of the public feed, adding `--missing` for unresolved identifiers.

An empty authentication-test request returned `messages.resultCode=Error` and `messages.message[].code=E00003` in the Authorize.net sandbox on December 3, 2026. Reproduce both with `python3 scripts/check_authorizenet_sandbox.py`. This check requires no account and creates no transaction.

## Authorize.net PayPal Express Checkout using AIM

For a historical delimited AIM response, use `authorize.net / aim-paypal-express / responseReasonCode` with the third field. Field 1 gives the overall transaction status. Field 58 holds PayPal’s raw response code. Version `0.24.0-dev.1` covers all 20 assignments in Table 18 of the September 2017 guide, `2000`–`2009` and `2100`–`2109`. Eighteen of these had no published Authorize.net JSON mapping. The JSON-only audit above remains at 266 production identifiers. For example, `2003` confirms that Get Details succeeded. Check the payment record separately for authorization or capture. [Response columns](https://www.authorize.net/content/dam/anet-redesign/documents/PayPal_NVP_guide.pdf#page=36) · [Raw PayPal field](https://www.authorize.net/content/dam/anet-redesign/documents/PayPal_NVP_guide.pdf#page=37) · [Reasons, page 40](https://www.authorize.net/content/dam/anet-redesign/documents/PayPal_NVP_guide.pdf#page=40) · [Reasons, page 41](https://www.authorize.net/content/dam/anet-redesign/documents/PayPal_NVP_guide.pdf#page=41) · [AIM upgrade guide](https://developer.authorize.net/api/upgrade_guide.html)

The source check reads Table 18 from the hash-verified PDF with `pypdf` (verified with version 6.16.1) and checks each identifier against a pinned Go decoder. Run `python3 -B scripts/build_aim_paypal.py --check`. For offline verification, pass `--upstream-dir DIRECTORY` containing `PayPal_NVP_guide.pdf` and `badu-errors.go`. [Independent decoder and license](../THIRD_PARTY_NOTICES.md#authorizenet-transaction-reporting)

## Nacha ACH

Version `0.3.0-dev.1` adds 70 US ACH returns to `nacha / ach / returnCode`. The December 3, 2026 inventory covers R01–R47, R50–R53, R61–R62, R67–R77 and R80–R85. These include federal enrollment, interbank and international returns. R63–R66 are retired. R90 is scheduled for March 17, 2028. R16 still covers returns on OFAC instructions. [Pinned source table](https://github.com/moov-io/ach/blob/b35eac073a8e16283bb4448372108d895215b8be/addenda99.go#L343) · [IRS retired codes](https://www.irs.gov/irm/part3/irm_03-017-277) · [R90 and R16](https://www.nacha.org/rules/new-return-reason-code-sanctions-compliance-obligations)

For R01 and R09, qualifying debits allow at most two reinitiations within 180 days of original settlement. Entry type, authorization and prior attempts matter. Reinitiating an R08 debit requires separate authorization obtained after the return and must fall within 180 days of original settlement. R10 and R11 both start with a dispute. For R11, an eligible correction under the original authorization must be sent within 60 days of return settlement. The lookup offers no automatic reinitiation. [Nacha bulletin, pp. 6–7](https://www.nacha.org/system/files/2023-03/ACH-Operations-Bulletin-%231-2014%20Questionable%20ACH%20Debit%20Origination_0.pdf#page=6) · [R10 and R11](https://www.nacha.org/rules/differentiating-unauthorized-return-reasons)

To verify the published group, run `python3 -B scripts/build_nacha.py --check`. The generator validates the pinned Moov source digest before comparing assignments, explanations and the index with the combined catalog. Pass `--upstream /path/to/addenda99.go` to use a local copy, or `--write` to update only this field. Each public citation quotes only the identifier. Independent explanations include dated rule changes where verified. [R06 and R17 changes](https://www.nacha.org/rules/risk-management-topics-october-1-2024) · [R17 clarification](https://www.nacha.org/rules/minor-topics-rule-changes) · [Moov notices](../THIRD_PARTY_NOTICES.md#moov-ach)

## ISO 8583 field 39

The 1987 ASCII profile in iso8583tool assigns 37 two-character response codes. Use `processor=iso8583`, `api=iso8583tool-spec87ascii`, and `field=39`. Preserve leading zeros. The profile leaves network-specific tokens such as `N7` and `R1` unmapped. [Source and reproduction](iso8583.md)

## Stripe decline codes

Look up `error.decline_code` on a failed Stripe v1 API request with `processor=stripe` and `api=v1`. Version `0.5.0-dev.1` covers all 50 identifiers in Stripe’s card decline table as of December 3, 2026. Stripe’s pinned Go SDK declares 47. A separate typed library declares the three additional values, `authentication_not_handled`, `incorrect_address`, and `mobile_device_authentication_required`. The card reference marks `do_not_try_again` and `try_again_later` as deprecated. The current API schema allows an open string, so an unfamiliar valid token returns unknown. `error.code`, `error.network_decline_code`, and `error.advice_code` have separate meanings. [Card decline reference](https://docs.stripe.com/declines/codes#card-decline-codes) · [SDK field bindings](https://github.com/stripe/stripe-go/blob/72538799401181ad4fee5fc98d2f198faa4acd1e/error.go#L390-L406)

Version `0.10.0-dev.1` covers all 27 local payment method decline identifiers in the same reference. Six also apply to cards, for a total of 71 unique values in `error.decline_code`. The typed library supplies 13 of the additional values. A payment adapter recognizes the other eight. The catalog uses their identifiers and gives its own explanations. Stripe shows three different charge outcomes for `klarna_payment_declined`. When a Charge exists, its `outcome.reason` distinguishes a provider decline, cancellation or expired checkout. Otherwise check the original payment or checkout status. [Local payment method reference](https://docs.stripe.com/declines/codes#lpm-decline-codes) · [Source notices](../THIRD_PARTY_NOTICES.md#stripe-local-payment-methods)

Run `python3 -B scripts/build_stripe.py --check` to fetch the pinned sources, verify their digests and compare the published field with the generated inventory. For offline verification, pass `--upstream` with a directory containing the pinned `error.go`, `StripeDeclineCode.cs`, and `decline-codes.ts`. Stripe sandbox observations are pending.

## NMI Direct Post

The form-encoded Payment API (`/api/transact.php`) exposes four independent fields. The lookup profile is `nmi / direct-post`. Data version `0.6.0-dev.1` adds 71 exact assignments reviewed on December 3, 2026. [Direct Post field bindings](https://github.com/CarrotCat-Corp/PaymentGatewayDotnet/blob/4e290df0694e9f351f12c2ff2f7c8da0be063793/PaymentGatewayDotnet/PaymentApi/Response/PaymentApiResponse.cs#L110-L121) · [NMI response tables](https://docs.nmi.com/reference/response-codes)

| Field | Count | String format |
| --- | ---: | --- |
| `response` | 3 | One digit |
| `response_code` | 35 | Three digits |
| `avsresponse` | 28 | One uppercase letter or digit |
| `cvvresponse` | 5 | One uppercase letter |

A successful `1` / `100` pair can represent a partial approval. Compare the authorized amount with the amount requested. Code `200` is a generic processor decline. The gateway assigns `301` to its body-level rate limit. An HTTP 429 is a separate transport status. Check the transaction status before acting on an issuer referral (`240`), gateway rejection (`300`), processor error (`400`), communication failure (`420` or `421`), duplicate (`430`) or processor format error (`440`). For `240`, follow the acquirer’s issuer-referral procedure after verifying status. Codes `261` and `262` stop all affected recurring payments and the particular program respectively. Code `264` conveys timing advice, which requires additional context before a merchant can act. [Partial approvals](https://docs.nmi.com/docs/partial-approvals) · [Payment API rate limits](https://docs.nmi.com/reference/rate-limiting) · [Detailed processing outcomes](https://docs.nmi.com/reference/response-codes)

NMI lists AVS `B` twice, for an address-only match and for an unavailable address check. Its lookup therefore reports `avs_ambiguous`. The separate CVV field describes security-code verification. Neither check alone establishes whether money moved. [Payment API verification tables](https://docs.nmi.com/reference/response-codes)

Run `python3 -B scripts/build_nmi.py --check` to verify this profile against the two pinned Apache-licensed client source files. Supply `--source-dir /path/to/PaymentGatewayDotnet/Shared` for offline verification. Omit `--check` to emit the generated group to standard output. Capturing a payment or chargeback in a live or sandbox account is outside this source check. [Source notices](../THIRD_PARTY_NOTICES.md#paymentgatewaydotnet)

## AffiniPay / LawPay

Use processor `affinipay` with the `chargeio-v1` gateway profile. Data version `0.17.0-dev.1` covers 66 `messages[].code` values, seven `messages[].sub_code` values, seven `failure_code` values, five charge `status` values, all 18 documented `avs_result` values and all eight `cvv_result` values. A completed charge may still be settling. Address and security-code results describe individual verification checks. [8am gateway reference](https://developers.8am.com/reference/api.html#gateway-messages-and-errors)

The 19 new message codes include 14 eCheck errors, three recurring schedule errors and two general gateway errors shown in JSON responses. For duplicate or uncertain outcomes, check the original transaction before taking further action. For a rejected recurring update, cancel the recurring charge explicitly if the intent is to stop future collection. A recurring schedule and its occurrences have their own status fields. [eCheck messages](https://developers.8am.com/reference/api.html#echeck-processing-messages) · [Recurring errors](https://developers.8am.com/reference/api.html#recurring-charge-messages) · [Cancellation](https://developers.8am.com/reference/api.html#cancel-recurring-charge)

Use `messages[].sub_code` with an `invalid_data` message. Read `context` on that same message to identify the affected field. [Validation context](https://developers.8am.com/reference/api.html#invalid_data)

Read `failure_code` from the stored failed transaction. The recurring-occurrence example shows `card_declined` on a charge inside `data.transactions[]`. The charge record also carries the four later eCheck failures reported by the account holder or their bank. A deferred eCheck refund can fail when its parent charge fails to settle. Read that code on the refund record. The country-policy error still awaits evidence for its exact stored field. [Recorded card decline](https://developers.8am.com/reference/api.html#recurring_chargeoccurrencefailed) · [Charge schema](https://developers.8am.com/reference/api.html#charge) · [Later eCheck failures](https://developers.8am.com/reference/api.html#ach_not_authorized) · [Refund schema](https://developers.8am.com/reference/api.html#refund) · [Deferred refund failure](https://developers.8am.com/reference/api.html#ach_deferred_refund_rejected_charge_failed) · [Country policy](https://developers.8am.com/reference/api.html#not_authorized_country_denied)

Run `python3 -B scripts/build_affinipay.py --check` to verify the published profile. The generator checks the pinned code sources and a digest of the reviewed gateway examples, descriptions and stored field definitions. For an offline check, point `--upstream` at a directory containing the four pinned Summit PHP files, the LawPay `charge.dto.ts` and the reviewed 8am reference saved as `docs.html`. [Source notices](../THIRD_PARTY_NOTICES.md#affinipay-and-lawpay)

## Square v2 errors

Version `0.9.0-dev.1` covers all 164 `errors[].code` values and eight `errors[].category` values in Square’s November 18, 2026 v2 OpenAPI release. Enter one identifier from one error object. The category groups errors across endpoints. The code identifies the specific issue. A payment can have multiple error objects, and a bulk response can include errors for individual operations. [Common error responses](https://developer.squareup.com/docs/build-basics/general-considerations/handling-errors) · [OpenAPI field bindings](https://github.com/square/connect-api-specification/blob/674f83e43690f385ef89896309fa9f5d612f312a/api.json#L25345-L25361)

For duplicate, pending or uncertain outcomes, check the original payment, refund or request before deciding what to do. Issuer referrals call for checking the original payment before directing the cardholder to their issuer. The lookup takes a code alone and provides no automatic retry rule. [CreatePayment response](https://developer.squareup.com/reference/square/payments-api/create-payment) · [Square Python SDK 46.1.0.20261118 field bindings](https://github.com/square/square-python-sdk/blob/27e0343f88057d1274af88c9150b3e149b9d9489/src/square/types/error.py#L19-L26)

Run `python3 -B scripts/build_square.py --check` to fetch the pinned specification, verify its SHA-256 digest, and compare the published profile. Use `--upstream /path/to/api.json` for an offline check. Square sandbox observations are pending. [Reviewed release](https://github.com/square/connect-api-specification/commit/674f83e43690f385ef89896309fa9f5d612f312a) · [Source notice](../THIRD_PARTY_NOTICES.md#square-connect-api-specification)

## PayPal Orders v2

Version `0.11.0-dev.1` adds 212 entries to `paypal / orders-v2`. The order’s top-level `status` has six values. Within a purchase unit’s authorization or capture, `processor_response.response_code` has 154 values, `processor_response.avs_code` has 24, `processor_response.cvv_code` has 13 and `processor_response.payment_advice_code` has 15. Preserve leading zeros. Check the individual payment before fulfillment, even when order status is `COMPLETED`. [Order status](https://developer.paypal.com/api/orders/v2/definitions/order) · [Purchase unit and processor response](https://developer.paypal.com/api/orders/v2/definitions/purchase_unit)

Maestro’s exact string `"Null"` represents a missing AVS result. An absent field or JSON null supplies no lookup code. The CVV table’s “All others” row labels unlisted results. Network context matters for address results and for advice codes `02` and `03`. A lookup based on one code authorizes no retry. [Card check tables](https://developer.paypal.com/platforms/checkout/advanced/customize/card-decline-errors/) · [AVS string definition](https://github.com/paypal/paypal-rest-api-specifications/blob/90e8041ffe02d80c452d2b476bedd59a8d219bdc/openapi/checkout_orders_v2.json#L11590-L11617)

Run `python3 -B scripts/build_paypal.py --check` to fetch the pinned Orders specification, verify its SHA-256 and compare the published entries. Add `--upstream /path/to/checkout_orders_v2.json` for an offline check. Sandbox observations are pending. [Source notice](../THIRD_PARTY_NOTICES.md#paypal-rest-api-specifications)

## USAePay CGI Transaction API

Version 0.12.0-dev.1 adds 67 entries to the `usaepay / transaction-api` profile. The versioned CGI protocol returns URL-encoded fields. [USAePay field definitions](https://help.usaepay.com/developer/transaction-api/#cgi-result-variables)

| Wire field | Entries | Interpretation |
| --- | ---: | --- |
| `UMerrorcode` | 20 | Five-digit value, including leading zeroes. Read `UMresult` for the operation outcome. |
| `UMresult` | 5 | Operation result. For partial authorization (`P`), `UMauthAmount` gives the actual amount. Verification (`V`) requires cardholder authentication. |
| `UMcvv2ResultCode` | 6 | A single-letter security-code check result. |
| `UMavsResultCode` | 36 | The 15 published AVS codes and their 21 distinct platform alternatives. |

The error inventory combines 16 codes in the MIT Active Merchant decoder with four additional codes found in MIT Omnipay fixtures. A separate LGPL adapter has 119 numeric lookup keys spanning gateway, console and client-library conditions. For example, PHP can produce `10132` locally when it cannot interpret a response. This release leaves that number unknown in the CGI wire field. REST and SOAP use their own field names and representations. [Active Merchant lookup](https://github.com/activemerchant/active_merchant/blob/a0214be588f12b03ca2cf5b6cf989730f5baa227/lib/active_merchant/billing/gateways/usa_epay_transaction.rb#L23-L40) · [Omnipay fixtures](https://github.com/ilanco/omnipay-usaepay/tree/2e41416ea3062af9af25bb67a922ae153491a7a4/tests/Mock) · [PHP fallback](https://github.com/usaepay/usaepay-php/blob/5f7ead44488ab41eb9c37d0cd1acc5eaac678b72/usaepay.php#L518-L539)

An address or security-code match describes that individual check. The publisher lists all 36 unpadded AVS tokens. Two more byte sequences appear in public fixtures: `XX%20` and `%20%20%20` in their URL-encoded form. Each returns unknown with its original spaces preserved. The published security-code table also describes an absent value, which is outside the nonempty lookup contract. [Verification definitions](https://help.usaepay.com/developer/transaction-api/#address-verification-system) · [Padded AVS fixture](https://github.com/ilanco/omnipay-usaepay/blob/2e41416ea3062af9af25bb67a922ae153491a7a4/tests/Mock/AuthorizeFailure.txt#L12) · [Three-space fixture](https://github.com/ilanco/omnipay-usaepay/blob/2e41416ea3062af9af25bb67a922ae153491a7a4/tests/Mock/RefundSuccess.txt#L11)

Run `python3 scripts/build_usaepay.py --check` to reproduce the profile. Add `--upstream PATH` to use local copies of the hash-checked sources named in the script. Source fixtures and sandbox credentials are unnecessary for lookups. [Source notices](../THIRD_PARTY_NOTICES.md)

## Stax Pay transactions

Use `processor=stax` and `api=stax-pay` for the Stax Pay merchant REST API at `apiprod.fattlabs.com`. Data version `0.13.0-dev.1` includes all three documented transaction `status` values. `PENDING` can describe a queued terminal payment or an unresolved gateway response. Check the original transaction before taking further action. `SUCCESS` applies to the requested operation, which could be an authorization, capture, refund or void. [Payment status](https://docs.staxpayments.com/docs/payment-status) · [Queued terminal charges](https://docs.staxpayments.com/reference/charge-queue)

The other three assignments cover JSON boolean `success` and the top-level `message` token `terminalservice.waiting`. Pass boolean values to the lookup as the strings `true` or `false`. Direct and queued terminal charges can both return HTTP 200 with `success=false` and `message=terminalservice.waiting`. The customer may be interacting with the terminal or the charge may still be queued. Check the status of the original transaction. The message lookup accepts structured `terminalservice.` tokens. Use the original transaction’s `status` for other gateway messages. The live terminal-status route has its own response format. Processor-specific numeric codes, free-form text and historical Omni gateway mappings are outside this inventory. [Direct response](https://docs.staxpayments.com/reference/charge) · [Queued response](https://docs.staxpayments.com/reference/charge-queue) · [Transaction details](https://docs.staxpayments.com/reference/get-a-transactions-information) · [Terminal status](https://docs.staxpayments.com/reference/get-transaction-status)

Run `python3 -B scripts/build_stax.py --check` to compare the catalog with the reviewed sources. For offline verification, pass `--upstream` with the reviewed source documents saved as `payment-status.md`, `get.md`, `direct.md`, `queue.md` and the pinned `StaxTransaction.swift`. The generator checks source digests, field types and both terminal examples. Stax sandbox verification is pending.

## Adyen Checkout v72 payments

Use `adyen / checkout-v72-payments` for `/payments` and `/payments/details`. Data version `0.14.0-dev.1` covers all 14 declared `resultCode` values and all 42 published online authorization `refusalReasonCode` values. For code `0`, read the result first. Adyen directs merchants to ignore it on an authorised payment. Reconcile the payment record or webhook before fulfillment. Check the actual amount for a partial authorization, and capture separately when using manual capture. [Payments response](https://docs.adyen.com/api-explorer/Checkout/72/post/payments) · [Refusal reasons](https://docs.adyen.com/development-resources/refusal-reasons/#refusal-responses)

The gateway’s mapped reason can represent several underlying network responses. Test trigger numbers such as `1` and `13` are inputs to the simulator. The lookup accepts the code returned in the named field. [Test inputs and responses](https://docs.adyen.com/development-resources/testing/result-codes/)

Rebuild this group with `python3 -B scripts/build_adyen.py --check`. For offline verification, supply `--upstream DIR` containing the pinned `CheckoutService-v72.json` and the reviewed `refusals.md` from Adyen’s Markdown documentation. Changes to the refusal table stop the build for review. [Source notice](../THIRD_PARTY_NOTICES.md#adyen-openapi)

## Braintree Node transactions

Version `0.18.0-dev.1` adds 15 Mastercard merchant advice codes to the Braintree Node transaction profile, bringing its coverage to 1,084 field-qualified values.

| Transaction field | Entries |
| --- | ---: |
| `status` | 13 |
| `gatewayRejectionReason` | 9 |
| `processorResponseType` | 3 |
| `processorResponseCode` | 1,007 |
| `processorSettlementResponseCode` | 16 |
| `avsPostalCodeResponseCode` and `avsStreetAddressResponseCode` | 6 each |
| `avsErrorResponseCode` | 2 |
| `cvvResponseCode` | 7 |
| `merchantAdviceCode` | 15 |

A gateway rule can reject a transaction before or after authorization. A processor authorization can be partial, and the refund response `1005` means the refund proceeded to settlement despite an authorization decline. Check the original transaction and its settlement result before acting on either. The numeric authorization result includes `processorDeclineType` when Braintree classifies it as hard or soft. This classification alone provides no retry authorization. Authorization codes 2109 through 2999 share a processor-decline meaning. Each lookup returns the submitted four digits and a citation for the inclusive range. [Node transaction fields](https://developer.paypal.com/braintree/docs/reference/response/transaction/node) · [Authorization codes](https://developer.paypal.com/braintree/docs/reference/general/processor-responses/authorization-responses) · [Settlement codes](https://developer.paypal.com/braintree/docs/reference/general/processor-responses/settlement-responses) · [Gateway rules](https://developer.paypal.com/braintree/articles/control-panel/transactions/gateway-rejections) · [Transaction lifecycle](https://developer.paypal.com/braintree/docs/reference/general/statuses)

The top-level `merchantAdviceCode` carries Mastercard advice. Preserve the leading zero in `01`–`04`. Code `03` stops another attempt on the declined payment, and `21` stops the recurring payment in scope. Code `02` has no specified interval. Codes `24`–`30` give waiting periods. A code alone gives no automatic retry rule. [Braintree advice table](https://developer.paypal.com/braintree/docs/reference/general/merchant-responses/merchant-advice-codes) · [Node field](https://developer.paypal.com/braintree/docs/reference/response/transaction/node#merchant_advice_code)

Future coverage includes `networkResponseCode` for network details and `achReturnCode` for ACH returns received by webhook. [Network response](https://developer.paypal.com/braintree/docs/reference/response/transaction/node#network_response_code) · [ACH returns](https://developer.paypal.com/braintree/docs/reference/response/transaction/node#ach_return_code)

Run `python3 -B scripts/build_braintree.py --check` to compare the catalog with the pinned MIT Node SDK and Braintree’s public field and code references. The generator checks the digest of the table cells to flag changes in meanings or assignments. For an offline check, place the SDK’s `transaction.js` and `transaction_gateway_spec.js` in one directory with the Node, authorization, settlement, lifecycle and advice pages as `tx.html`, `auth.html`, `settlement.html`, `statuses.html` and `advice.html`, then pass `--upstream DIRECTORY`. Sandbox observations are pending. [SDK source and license](../THIRD_PARTY_NOTICES.md#braintree-node-sdk)

## Checkout.com Payments API

Use `checkout.com / payments-201` for the top-level fields in an HTTP 201 `PaymentResponse` from `POST /payments`. Version `0.19.0-dev.1` covers 50 `response_code` strings and all five documented `status` values. Pass the exact response code as a string. The downloadable OpenAPI example shows the number `10000`, while its schema and the SDK response fixtures use strings. An HTTP 201 body can report approval or decline. Confirm capture before fulfillment and check the original payment when its outcome is pending or a retry is scheduled. [Payments reference](https://api-reference.checkout.com/tag/payments) · [OpenAPI schema](https://api-reference.checkout.com/v1/swagger.json)

The vendor table contains 258 identifiers across approvals, declines, risk responses, payouts and refunds. This group covers `10000`, 34 soft declines and 15 hard declines with payment authorization evidence. The lookup shows Checkout.com’s hard or soft classification and a next step for each decline. Other well-formed five-character codes return unknown. The 202 response union, action arrays, scheme responses, recommendations and API error arrays have separate meanings. Test cards and amounts are sandbox inputs. The lookup uses the response’s `response_code` string. [Published response codes](https://www.checkout.com/docs/developer-resources/codes/api-response-codes) · [Sandbox tests](https://www.checkout.com/docs/developer-resources/testing/test-cards)

The hard section lists 26 codes. `30016`–`30019` and `30045` describe payouts or original credit transactions. `30401`–`30403` describe capture or overcapture. `30404` and `30405` describe sub-merchant and billing descriptor problems. The payment and capture requests share related fields, and the table does not identify which operation returned those two codes. `30020` describes an invalid amount without evidence tying it to initial authorization. These eleven return unknown in the initial-payment profile. The hard classification by itself supplies no instruction to retry or to retain a physical card. [Hard decline table](https://www.checkout.com/docs/developer-resources/codes/api-response-codes#30xxx_Hard_declines) · [Payment and capture request fields](https://api-reference.checkout.com/tag/payments) · [Checkout.com retry guidance](https://support.checkout.com/hc/en-us/articles/25482040901394-When-can-I-retry-a-declined-transaction)

The soft group uses issuer responses, documented card-payment test outcomes and payment incident reports. Interim codes such as `20009`, reversal codes such as `20109`, and refund codes such as `20158` remain outside the profile. `20152` describes an incomplete 3D Secure session. `20154` describes an authorization requiring 3D Secure and belongs in this group. Check the original payment after a timeout, and verify the scope of any issuer stop order before attempting further collection. Visa’s stop-payment service can return `20012`, `200R1` or `200R3`. [Soft decline table](https://www.checkout.com/docs/developer-resources/codes/api-response-codes#20xxx_Soft_declines) · [3D Secure authorization declines](https://www.checkout.com/blog/how-and-when-to-retry-sca-related-soft-declined-transactions) · [Visa stop-payment instructions](https://support.checkout.com/hc/en-us/articles/29172429613970-What-is-the-Visa-Stop-Payment-Service-VSPS)

Run `python3 -B scripts/build_checkout.py --check` to verify the reviewed schema, published table rows and cited card-test outcomes against the catalog. For offline verification, pass `--upstream DIR` containing `swagger.json`, `response-codes.html`, `test-cards.html`, `requestPayment.js` and `decline-codes.ts`. The SDK and adapter inputs are pinned. Sandbox observations are pending. [Source notice](../THIRD_PARTY_NOTICES.md#checkoutcom-payments-api)

## Dwolla ACH transfers

Use `dwolla / ach-transfers` to look up the four `status` values on a transfer or the top-level `code` on its linked failure resource. Version `0.20.0-dev.1` includes all 25 returns in Dwolla’s common ACH failure tables. An ACH transfer can be returned after it reaches `processed`, including when wallet funds were available. On a failure, follow its link and check events for the actual customer and funding-source changes. Other ACH network returns can be looked up separately under `nacha`. [Transfer lifecycle](https://developers.dwolla.com/docs/transfer-lifecycle#transfer-statuses) · [Failure tables](https://developers.dwolla.com/docs/transfer-failures#list-of-possible-return-codes-descriptions-and-actions)

Run `python3 -B scripts/build_dwolla.py --check` for a source comparison. For offline verification, pass `--upstream DIR` with the pinned OpenAPI files `Transfer.yml` and `retrieveTransferFailureReason.yml`, Moov’s `addenda99.go`, and the provider Markdown guides saved as `lifecycle.md` and `failures.md`. [Source notice](../THIRD_PARTY_NOTICES.md#dwolla-ach-transfers)

## Worldpay Access Card Payments v7

Use `worldpay / access-card-payments-v7` for the HTTP 201 authorization responses from `POST /cardPayments/customerInitiatedTransactions` and `POST /cardPayments/merchantInitiatedTransactions`. Data version `0.22.0-dev.1` covers all three `outcome` values and the 13 published refusal `advice.code` values. Preserve the capital letters and spaces in `Sent for Settlement`. An `authorized` outcome can carry a partial authorization. Check the authorized amount and the latest payment status before completing the order. [Customer-initiated payments](https://docs.worldpay.com/access/products/card-payments/authorize-a-payment#response) · [Merchant-initiated payments](https://docs.worldpay.com/access/products/card-payments/repeat-payments#response) · [Partial authorizations](https://docs.worldpay.com/access/products/card-payments/features/partial-authorizations)

Refusal advice is available on Mastercard or Maestro when the acquirer supports it and the scheme returns a code. Worldpay documents an MCC 7995 exception for Mastercard. Preserve leading zeros. Code `03` stops attempts on the declined payment, `21` stops the recurring or installment arrangement in scope, and `22` stops further attempts on the declined installment payment. Check merchant enrollment before offering the product for future payments. Worldpay gives a 72-hour interval for `02` and specific intervals for `24`–`30`. Confirm eligibility and the original payment status before considering another authorization. The lookup encodes no retry rule. [Refusal advice](https://docs.worldpay.com/access/products/reference/refusal-response#refusal-advice-codes)

The account’s configuration determines whether `refusalCode` carries a Worldpay code or a raw scheme or acquirer code. For merchants configured to receive raw scheme codes, Worldpay documents its own extended code in `gatewayRefusalCode`. Those fields, the older `refusalAdvice.code`, incremental authorizations, payment queries and the separate Payments API have their own response context. [Raw refusal codes](https://docs.worldpay.com/access/products/reference/refusal-response/scheme-codes) · [V7 migration](https://docs.worldpay.com/access/products/card-payments/v7-migration-guide#response-field-name-changes) · [Additional refusal code](https://docs.worldpay.com/access/products/card-payments/changelog#additional-refusal-code-in-response-27-february-2026)

Run `python3 -B scripts/build_worldpay.py --check` to verify the v7 OpenAPI bindings, the published advice table and its scope notes, and the corroborating PayPal enum. For an offline check, pass `--upstream DIR` with the reviewed `card-payments-v7.json`, `refusal-response.html` and `checkout_orders_v2.json`. [OpenAPI download](https://docs.worldpay.com/access/products/card-payments/openapi) · [Source notice](../THIRD_PARTY_NOTICES.md#worldpay-access-card-payments)

## Plaid Auth

Version `0.23.0-dev.1` covers six common Item errors and two institution outages on `POST /auth/get`. Use `plaid / auth-get-2020-09-14 / error_code` for the code from the root of the failed response. These errors describe access to account data before a payment. For `ITEM_LOGIN_REQUIRED`, ask the account holder to reauthenticate the existing connection in Link update mode. For `PRODUCT_NOT_READY` during microdeposit verification, check whether verification has finished before requesting the data again. [Common errors by product](https://plaid.com/docs/errors/#most-common-errors) · [Item error examples](https://plaid.com/docs/errors/item/) · [Institution error examples](https://plaid.com/docs/errors/institution/) · [Link update mode](https://plaid.com/docs/link/update-mode/)

Run `python3 -B scripts/build_plaid.py --check` to reproduce the assignments. For an offline check, pass `--upstream DIRECTORY` with `overview.md`, `item.md`, `institution.md` and the five SDK files named in the generator.

## QuickBooks Payments v4

Use `quickbooks / payments-v4 / errors[].code` for the code on an individual error object returned by the Payments API. Version `0.25.0-dev.1` includes 19 exact PMT assignments. Intuit lists 18 in its specific-code table and returns `PMT-10305` in its general JSON error example. Each of the four fraud warnings describes a charge that processed and an automatic refund that failed. Check the original charge and refund records before issuing a manual refund on a captured charge. An authorization-only charge cannot be refunded. The four fraud errors report cancellation under the merchant’s fraud settings. Intuit lists `0` separately as a success sentinel. A well-formed code outside the catalog, such as `PMT-1004`, returns unknown. [Intuit’s general error object](https://static.developer.intuit.com/output_html/qbpayments/docs/develop/troubleshooting/error-codes.html#fault-and-error-elements) · [Specific codes](https://static.developer.intuit.com/output_html/qbpayments/docs/develop/troubleshooting/error-codes.html#error-codes) · [Payments v4 workflow](https://static.developer.intuit.com/output_html/qbpayments/docs/workflows/process-a-payment.html)

Run `python3 -B scripts/build_quickbooks.py --check` to compare the profile with the reviewed Intuit tables and the pinned MIT Active Merchant adapter, which maps 15 of the 19 identifiers. The entries use original wording and documented behavior. For an offline check, pass `--upstream-dir DIRECTORY` containing `errors.html` and `quickbooks.rb`. [Adapter field binding](https://github.com/activemerchant/active_merchant/blob/a0214be588f12b03ca2cf5b6cf989730f5baa227/lib/active_merchant/billing/gateways/quickbooks.rb#L343-L349) · [MIT license](https://github.com/activemerchant/active_merchant/blob/a0214be588f12b03ca2cf5b6cf989730f5baa227/MIT-LICENSE)

## Clover Ecommerce Create Charge

Use `clover / ecommerce-v1 / error.code` for the nested identifier returned by `POST /v1/charges` in the United States or Canada. Version `0.26.0-dev.1` covers the 11 codes that the published tables scope to Create Charge, Charge, or Any request. This includes shared API and iframe rows that apply to charges. Token-only, capture, refund, and order-only identifiers are outside this profile. Check the original charge before acting on a processing error or a used token. An optional `error.decline_code` carries distinct issuer detail. Charge-object fields such as `failure_code` have their own response context. [Regional API](https://docs.clover.com/dev/docs/ecommerce-api-tutorials) · [Create Charge](https://docs.clover.com/dev/reference/createcharge) · [Assigned codes](https://docs.clover.com/dev/docs/ecommerce-error-codes) · [Response fields](https://docs.clover.com/dev/docs/create-a-charge#possible-responses)

The same profile supports all seven `error.type` values declared by the Create Charge error schema. These categories help direct troubleshooting. For instance, `card_error` points to the details of a card-related problem and `authentication_error` points to API credentials. Check the original charge after a connection or idempotency error. A Create Charge request with `capture=false` can leave an authorization awaiting capture. [Create Charge error schema](https://docs.clover.com/dev/reference/createcharge#response-schemas) · [Charge options and diagnostics](https://docs.clover.com/dev/docs/create-a-charge#request-parameters)

Run `python3 -B scripts/build_clover.py --check` to compare the catalog with the official error tables and Create Charge schema and the pinned Clover WooCommerce integration. For an offline check, pass `--upstream-dir DIRECTORY` with the official tables saved as `errors.html`, the reference as `createcharge.html`, and the three pinned PHP files named in the generator. [Source notice](../THIRD_PARTY_NOTICES.md#clover-ecommerce)

## Heartland US Portico SOAP

Version `0.27.0-dev.1` covers nine values of `heartland / portico-soap-v1 / Header.GatewayRspCode` in the `DoTransaction` response. Heartland’s SecureSubmit SDKs identify eight gateway exceptions and the successful header value `0`. For a credit sale or authorization, read the separate transaction-body `RspCode` for the issuer result. When a credit request times out, check whether the integration already issued a reversal. [SOAP operation](https://cert.api2.heartlandportico.com/Hps.Exchange.PosGateway/PosGatewayService.asmx?wsdl=wsdl1) · [Gateway exceptions](https://github.com/hps/heartland-ruby/blob/fe58db2fa3c8b955b8ba6f482ce86d859475ac20/lib/hps/infrastructure/exceptions.json#L217-L292) · [Credit response handling](https://github.com/hps/heartland-nodejs/blob/3e9c216007d037e281a7e1c39a50aee1492460f7/lib/services/secure-submit/hps-credit-service.js#L736-L767)

The header carries an XML Schema `int`. Pass the decoded integer as a canonical decimal string. For example, XML `<GatewayRspCode>00</GatewayRspCode>` decodes to integer zero, so use lookup code `"0"`. With a schema-aware SOAP client, use `String(header.GatewayRspCode)` when the property is numeric. Other fields keep their own formats. [Header definition](https://cert.api2.heartlandportico.com/gateway/porticosoapschema/build/default/PosGateway_xsd~e-PosResponse~e-Ver1.0~e-Header~e-GatewayRspCode.html) · [XML integer lexical forms](https://www.w3.org/TR/xmlschema-2/#integer-lexical-representation)

Use `CheckQuery.TransactionStatus` for the optional status of a check transaction returned by `CheckQuery`. All seven case-sensitive schema values are covered. For example, `Processed` describes processing, and `Reinitiated` means another initiation already occurred. Use the transaction record for settlement or the reason for a return. [CheckQuery response](https://cert.api2.heartlandportico.com/gateway/porticosoapschema/build/default/PosGateway_xsd~c-PosCheckQueryRspType.html) · [Seven status values](https://cert.api2.heartlandportico.com/gateway/porticosoapschema/build/default/PosGateway_xsd~s-CheckTransactionStatus.html)

Run `python3 -B scripts/build_heartland.py --check` to verify the profile. Pass `--upstream-dir DIRECTORY` to verify saved copies of the five inputs listed in the script.
