# Catalog coverage

A lookup identifies one processor, API, response field and code. Use the spelling, case and leading zeros from that field. When two APIs share a field name, specify the API. The [coverage endpoint](http://127.0.0.1:3000/v1/processors) lists each profile and its counts by field.

A valid unlisted code returns `reason: "unknown"`. Offline lookups keep the original code. HTTP, CLI and MCP results omit it. An invalid field or a code in the wrong format returns `invalid_input`.

## Authorize.net JSON

Use `authorize.net / json` for server responses. Start with the field for the question you need to answer.

| Question | Response field | Values |
| --- | --- | ---: |
| Did the API request succeed? | `messages.resultCode` | 2 |
| Which messages did the gateway return? | `messages.message[].code` | 95 |
| What happened to this payment attempt? | `transactionResponse.responseCode` | 5 |
| What detail accompanied it? | `transactionResponse.messages[].code` / `transactionResponse.errors[].errorCode` | 4 / 21 |
| What did each verification check report? | `transactionResponse.avsResultCode` / `transactionResponse.cvvResultCode` / `transactionResponse.cavvResultCode` | 13 / 5 / 10 |
| What reason and lifecycle state does the stored transaction report? | `transaction.responseReasonCode` / `transaction.transactionStatus` | 192 / 19 |

In a [create-transaction response](https://developer.authorize.net/api/reference/features/credit-card-tutorial.html#Response_Code), `1` means approved, `2` declined, `3` errored and `4` held for review. Status `5` identifies pending consent in the PayPal flow. If the payment is held, retrieve it before submitting again.

AVS, card-code and cardholder-authentication results each describe a single check. Reserved CAVV values `5` and `6` return unknown.

Read the [gateway messages](https://developer.authorize.net/support/faqs.html) for profile, subscription, token and merchant access problems. For example, `E00144` calls for reviewing the last transaction before reactivating a subscription. `E00119` directs the caller to collect payment details through [Accept Hosted](https://developer.authorize.net/api/reference/features/accept-hosted.html).

The [Apple Pay table](https://support.authorize.net/knowledgebase/Knowledgearticle/?code=000002395) lists five numeric transaction errors. One published authorization returns `153` in the [transaction error](https://developer.authorize.net/support/faqs.html), `3` in the payment status and `E00027` in the envelope.

[Get Transaction Details](https://developer.authorize.net/api/reference/index.html#transaction-reporting-get-transaction-details) returns `transaction.transactionStatus`. Its table names 18 states and its response example also shows `pendingFinalSettlement`. The standalone schema enum includes other spellings, such as `pendingSettlement` and `chargeback`, that remain unknown on this field.

The [merchant status definitions](https://support.authorize.net/knowledgebase/Knowledgearticle/?code=KA-08229) distinguish a fraud hold before authorization (`FDSPendingReview`) from one after authorization (`FDSAuthorizedPendingReview`). The states `approvedReview`, `underReview` and `failedReview` concern eChecks.

The stored `transaction.responseReasonCode` has 192 supported numeric reasons. A historical reporting parser, published reason lists and a [wire example](https://github.com/stymiee/authnetjson/blob/05ba850df3a2b9d5c92f78bd5ffa5dc0b99ec27e/tests/Authnetjson/AuthnetJsonReportingTest.php#L650-L655) bind them to that field. The fallback `0` and nine reasons whose sources disagree remain unknown here. Older reasons can describe processor-specific outcomes or discontinued integrations.

## Authorize.net Accept.js tokenization

Use `authorize.net / accept-js` for the [browser callback](https://developer.authorize.net/api/reference/features/acceptjs.html#Handling_the_Response). Its `messages.resultCode` is `Ok` or `Error`. The [message table](https://developer.authorize.net/api/reference/features/acceptjs.html#Appendix_Error_Codes) covers 22 errors and the success code `I_WC_01`. Success returns a nonce for the next server operation.

To determine whether a payment was authorized, look up the subsequent transaction response. On error, inspect each `messages.message[].code`. Both message paths also exist in the server JSON API, so unqualified lookups return HTTP 400.

## Authorize.net payment webhooks

Match the complete [event name](https://developer.authorize.net/api/reference/features/webhooks.html#Webhooks_and_Reporting_Considerations) before interpreting `payload.responseCode`. The payload contains a JSON integer. For lookup, use its decimal string. Retrieve the transaction by `payload.id` to see its current state.

| Event after `net.authorize.payment.` | API profile | Code | Meaning when delivered |
| --- | --- | --- | --- |
| `authcapture.created` | `webhook-authcapture-created` | `0` | Payment outcome unconfirmed. The example’s `deliveryStatus` concerns notification delivery. |
| `authcapture.created` | `webhook-authcapture-created` | `1` | Authorization and capture were approved. Check settlement separately. |
| `fraud.held` | `webhook-fraud-held` | `4` | Fraud review holds the transaction. |
| `fraud.approved` | `webhook-fraud-approved` | `1` | A previously held transaction passed fraud review. |

## Authorize.net PayPal Express Checkout using AIM

For a delimited Express Checkout response, use `authorize.net / aim-paypal-express / responseReasonCode`. [Column 3](https://www.authorize.net/content/dam/anet-redesign/documents/PayPal_NVP_guide.pdf#page=36) holds the reason, column 1 the overall status and [column 58](https://www.authorize.net/content/dam/anet-redesign/documents/PayPal_NVP_guide.pdf#page=37) PayPal’s raw code.

[Table 18](https://www.authorize.net/content/dam/anet-redesign/documents/PayPal_NVP_guide.pdf#page=40) assigns `2000`–`2009` and `2100`–`2109`. For example, `2003` confirms the Get Details operation succeeded. Read the payment record for authorization or capture.

## Authorize.net Merchant Boarding XML

In `merchant-boarding-xml`, paths start below the response root. [Boarding responses](https://www.authorize.net/content/dam/documents/en/mb-guide.pdf#page=48) return `messages/resultCode` for the request and `messages/message/code` for individual messages. Coverage includes both result states, the success message and 22 [common errors](https://www.authorize.net/content/dam/documents/en/mb-guide.pdf#page=50).

With `E00046`, check whether the merchant already exists before resubmitting. The guide gives conflicting comparisons for buy and sell rates under `E00050`. Verify the reseller’s pricing terms before changing a rate.

## Authorize.net ARB XML in February 2007

Use `arb-xml-2007-02` for this edition of Automated Recurring Billing. It shares both XML message paths with Merchant Boarding. In a [successful create response](https://web.archive.org/web/20070216083655id_/http://www.authorize.net:80/support/ARB_guide.pdf#page=16), `messages/resultCode=Ok` confirms the subscription operation and the response includes a subscription ID. Read the scheduled transactions for charge outcomes.

`messages/message/code` covers success `I00001` and [38 common errors](https://web.archive.org/web/20070216083655id_/http://www.authorize.net:80/support/ARB_guide.pdf#page=18). In this edition `E00023` rejects schedules longer than three years. The [September 2007 rule change](https://www.smith-consulting.com/Portals/0/authorize.net_ARB_guide.pdf#page=4) permitted subscriptions without an end date.

## Historical Authorize.net transaction reasons

| API profile | Field | Supported response |
| --- | --- | --- |
| `adc-relay-v3` | `x_response_reason_code` | All 35 [ADC Relay reasons](https://health.uconn.edu/information-technology/wp-content/uploads/sites/45/2015/10/09inauth.pdf#page=24) on the returned HTML form. `3` requests a voice referral. |
| `card-present-nvp` | `Response Code` | All four overall outcomes in the September 2012 guide. [Response table](https://web.archive.org/web/20131010181037id_/http://www.authorize.net/support/CP_guide.pdf#page=38) |
| `card-present-nvp` | `Reason Code` | Twelve reasons, including `1`–`4` and the terminal, reader, ACH and VPOS reasons. [Detailed reasons](https://web.archive.org/web/20131010181037id_/http://www.authorize.net/support/CP_guide.pdf#page=39) |
| `sim-hosted` | `x_response_reason_code` | `312` means the challenge answer did not match. `313` means the customer requested a new prompt. In a [split tender](https://www.authorize.net/content/dam/anet-redesign/documents/SIM_guide.pdf#page=89), select the relevant transaction’s value from the pipe-separated field. |
| `in-person-emv` | `Response Reason Code` | The [Android](https://github.com/AuthorizeNet/inperson-sdk-android/blob/ccfc0757450eae6e4387bb0b461595e8f09650a2/README.md#L923-L932) and [iOS](https://github.com/AuthorizeNet/inperson-sdk-ios/blob/4e79ad2435f2605dd6e43e307aeabde9296b577d/README.md#L1209-L1218) SDKs list `355`–`362` in column 3. `361` means invalid version and `362` means missing version. |

Use the exact printed field label. The SIM and ADC profiles require an explicit API on their shared path. [ADC assigns reason `32`](https://health.uconn.edu/information-technology/wp-content/uploads/sites/45/2015/10/09inauth.pdf#page=25), the later [SIM guide reserves it](https://www.authorize.net/content/dam/anet-redesign/documents/SIM_guide.pdf#page=79), and the covered Card-Present table leaves it unassigned.

In delimited Card-Present replies (`x_response_format=1`), position 1 holds the version, position 2 holds `Response Code`, and position 3 holds `Reason Code`. Response `3` reports a processing error and reason `3` is an issuer referral. Response `4` is a review hold. Reason `4` accompanies a decline for a card reported lost or stolen, and the guide directs the merchant to the issuer for resolution. [Field order](https://web.archive.org/web/20131010181037id_/http://www.authorize.net/support/CP_guide.pdf#page=34) · [Detailed reasons](https://web.archive.org/web/20131010181037id_/http://www.authorize.net/support/CP_guide.pdf#page=39)

## Nacha ACH

Use `nacha / ach / returnCode` for 70 [US ACH returns](https://github.com/moov-io/ach/blob/b35eac073a8e16283bb4448372108d895215b8be/addenda99.go#L343). The inventory covers R01–R47, R50–R53, R61–R62, R67–R77 and R80–R85. R63–R66 are retired. The [Nacha rule change](https://www.nacha.org/rules/new-return-reason-code-sanctions-compliance-obligations) schedules R90 for March 17, 2028 and retains R16 for OFAC-directed returns.

From 0.75.0, `detectAndInspect` recognizes a decoded return that has a non-null `traceNumber` and a `returnCode` of `R` and two digits, as in the [Addenda99 JSON](https://github.com/moov-io/ach/blob/b35eac073a8e16283bb4448372108d895215b8be/addenda99.go#L44-L65) of moov-io/ach. Inspection reads only `returnCode`. A bare `returnCode` still needs explicit inspection.

Under the [Nacha reinitiation rules](https://www.nacha.org/system/files/2023-03/ACH-Operations-Bulletin-%231-2014%20Questionable%20ACH%20Debit%20Origination_0.pdf#page=6), eligible R01 and R09 debits allow at most two reinitiations within 180 days of original settlement. R08 requires separate authorization after the return and the same settlement-based deadline. Entry type, timing, authorization and prior attempts determine eligibility.

[R10 and R11](https://www.nacha.org/rules/differentiating-unauthorized-return-reasons) both start with a dispute. For R11, an eligible correction under the original authorization must be sent within 60 days of return settlement.

## ISO 8583 field 39

Use `iso8583 / iso8583tool-spec87ascii / 39` for the 37 two-character responses assigned by the [1987 ASCII profile](iso8583.md). Keep leading zeros. Network-specific tokens such as `N7` and `R1` remain unmapped in this profile. Visa’s are in the [Visa profile](#visa-decline-response-codes).

## Visa decline response codes

Use `visa / core-rules-2026-10-24 / responseCode` for the 40 decline response codes in [Table 7-2 of Visa’s published rules](https://usa.visa.com/dam/VCOM/download/about-visa/visa-rules-public.pdf#page=547), 24 October 2026 edition. Use it when the acquirer identifies the transaction as Visa and passes the network’s code through unchanged. Keep leading zeros. `decline.visa.declineResponse(body)` reads the code from `responseCode`. The profile name carries the edition the table was read from.

Each entry carries Visa’s category as `networkDeclineCategory` and names it in its text. After a category 1 code, a merchant must never resubmit an authorization or account verification with the same payment credential. Categories 2 and 3 limit reattempts to 20 in 30 days. Category 4 is every decline code the table does not list, under the same limit. Those codes return unknown here, and so do approvals. Mobility and transport transactions follow [separate rules](iso8583.md#check-a-proposed-visa-reattempt).

`R1` and `R3` answer a stop payment instruction, and `R0` stops a single payment. `N7` reports a failed CVV2 check. The card status is `retire` only where the code says the card or account itself is unusable. Visa lists `70` and `1A` for its CEMEA and Europe regions, and `83` from 25 July 2026.

## Stripe decline codes

Use `stripe / v1 / error.decline_code` for failed card and local payment method requests. The [card table](https://docs.stripe.com/declines/codes#card-decline-codes) lists 50 identifiers and the [local payment method table](https://docs.stripe.com/declines/codes#lpm-decline-codes) lists 27, with six shared values.

Preserve the exact string. An unfamiliar, valid identifier returns unknown. Stripe deprecated `do_not_try_again` and `try_again_later` as decline codes. Both remain current [card advice](https://docs.stripe.com/declines/card).

### Stripe card advice

Starting in 0.74.0, `inspect` reads `error.advice_code` from a `card_error` with `code` equal to `card_declined`, absent or null. The same rule applies to the last payment error in a PaymentIntent or its failed snapshot event. Advice is a separate signal. It never replaces the primary decline.

| Advice | Action |
| --- | --- |
| `do_not_try_again` | `stop` for this transaction. Read `stops` even if the primary code is unknown. |
| `confirm_card_data` | `reverify_card` with the customer. |
| `try_again_later` | `check_status_first`. Check the payment and other restrictions before asking the customer to try again. |

From 0.75.0, a failed Charge supplies the same fields. `failure_code` is read as `error.code`. When `outcome.type` is `issuer_declined` and `payment_method_details` has a `card`, `outcome.reason` is read as `error.decline_code`, and `outcome.advice_code` as `error.advice_code` when `failure_code` is `card_declined`, null or absent. [Stripe](https://docs.stripe.com/declines/card) says the outcome `reason` uses decline codes to explain an issuer decline, and lists the three advice values above for the outcome `advice_code`. An invalid Charge, a card-present payment and a local payment method are read only from `failure_code`. A Charge blocked by Radar or Adaptive Acceptance (`outcome.type` is `blocked`) is also read only from `failure_code`, so its `outcome.advice_code` is not read and no stop comes from it. Radar reasons such as `highest_risk_level` are not decline codes, and the [local payment method table](https://docs.stripe.com/declines/codes#lpm-decline-codes) lists different Charge reasons for some decline codes.

`detectAndInspect` recognizes a Charge with `object: "charge"`, `status: "failed"`, a non-null `outcome.type` and a non-empty `payment_method_details` object, and a v1 `charge.failed` event with `object: "event"` that carries such a Charge in `data.object`. The Charge also needs a non-null `failure_code`, or a non-null `outcome.reason` that is read as above.

The raw `network_advice_code` and `network_decline_code` fields use different values and remain outside this mapping.

For `klarna_payment_declined`, a Charge’s `outcome.reason` distinguishes a provider decline, cancellation or expired checkout. If no Charge exists, check the original payment or checkout. Network decline codes and advice have separate fields.

### General API errors

`error.type` has four categories and `error.code` covers 185 values from Stripe’s [error directory](https://docs.stripe.com/error-codes). A single response can carry `type=card_error`, `code=card_declined` and a more specific `decline_code`.

For [`terminal_reader_timeout`](https://docs.stripe.com/terminal/payments/collect-card-payment?terminal-sdk-platform=server-driven#reader-timeout), check the reader and original PaymentIntent before starting another collection. A reader may receive a command even when acknowledgment times out.

## NMI Direct Post

Use `nmi / direct-post` for the form-encoded response from `/api/transact.php`. The [Payment API](https://docs.nmi.com/reference/response-codes) exposes four independent fields.

| Field | Values | Interpretation |
| --- | ---: | --- |
| `response` | 3 | One-digit overall result. |
| `response_code` | 35 | Three-digit gateway result. |
| `avsresponse` | 28 | One uppercase letter or digit for address verification. |
| `cvvresponse` | 5 | One uppercase letter for security-code verification. |

A successful `1` / `100` pair can be a [partial approval](https://docs.nmi.com/docs/partial-approvals). Compare authorized and requested amounts. `200` is a generic processor decline and `301` is a body-level rate limit. HTTP 429 describes the request transport.

Check the original transaction after a referral (`240`), a duplicate (`430`) or an uncertain processor response. NMI documents both a format error and a [Nuvei decline](https://support.nmi.com/hc/en-gb/articles/360033371552-Processor-Errors) for `440`. Read the accompanying text.

`261` stops all affected recurring payments and `262` stops the particular program. `264` conveys timing advice that requires context. The [verification table](https://docs.nmi.com/reference/response-codes) assigns AVS `B` both an address-only match and an unavailable check, so the lookup returns `avs_ambiguous`.

## NMI Classic Query

Use `nmi / classic-query` for a `transaction` in the [`nm_response` XML document](https://docs.nmi.com/reference/query) returned by `/api/query.php`. Each `action` is one operation in its history.

| Field | Values | Interpretation |
| --- | ---: | --- |
| `transaction.condition` | 8 | Current state. `pending` awaits capture, `pendingsettlement` awaits settlement and the literal `unknown` is a documented indeterminate state. |
| `transaction.action.action_type` | 5 | `auth`, `sale`, `void`, `level3` or `settle`. |
| `transaction.action.success` | 2 | `0` or `1` for this action. A transaction can contain both results. |
| `transaction.action.response_code` | 12 | `100`, `200` and ten documented processor-error mappings. |

Read the action’s text for ambiguous `440`. The [settlement example](https://support.nmi.com/hc/en-gb/articles/360033371552-Processor-Errors) has a separate `processor_response_code` alongside gateway code `100`.

The request filter `action_type=return` selects check returns and chargebacks. The published response examples establish neither that literal in the returned action field nor a machine-readable Nacha reason. Use the Nacha profile when you have an independently identified ACH return code.

## NMI gateway return and chargeback webhooks

`nmi / gateway-webhooks` covers four `event_type` values and three `event_body.action.action_type` values. The [check-status examples](https://docs.nmi.com/reference/check-status) pair `transaction.check.status.return` with `check_return` and `transaction.check.status.latereturn` with `check_late_return`.

An ordinary return precedes merchant funding. A late return withdraws previously deposited funds. Both example transactions are `failed`, even with action `success="1"` and `response_code="100"`.

The [`chargeback.batch.complete` payload](https://docs.nmi.com/reference/chargeback-events) describes a batch. Read `event_body.chargebacks[]` for individual cases. Each example reason is display text containing a numeric prefix. It supplies no network reason dictionary or case outcome.

## NMI Payments Sign-Up dispute notifications

Use `nmi / payments-signup-webhooks / event_type` for these merchant notifications. [`merchant.retrieval.added`](https://docs.nmi.com/reference/sendmerchantretrievaladdedevent) announces a retrieval. [`merchant.chargeback.added`](https://docs.nmi.com/reference/sendmerchantchargebackaddedevent) announces a chargeback and carries its amount and date. Both NMI webhook profiles share `event_type`, so specify the API.

## AffiniPay / LawPay

`affinipay / chargeio-v1` covers 66 `messages[].code` values, seven `messages[].sub_code` values, seven stored `failure_code` values and five charge `status` values. The [gateway reference](https://developers.8am.com/reference/api.html#gateway-messages-and-errors) also assigns 18 `avs_result` and eight `cvv_result` values for individual verification checks. A completed charge may still be settling.

Read a message’s `sub_code` together with `code=invalid_data` and its `context` to identify the affected input. Read `failure_code` from the recorded charge or refund. In [recurring occurrences](https://developers.8am.com/reference/api.html#recurring_chargeoccurrencefailed), the failed charge can appear inside `data.transactions[]`.

A deferred eCheck refund can fail if its parent charge fails to settle. A rejected schedule update can leave future charges active. Use the explicit [cancellation operation](https://developers.8am.com/reference/api.html#cancel-recurring-charge) to stop collection.

### Gateway transaction events

Use `affinipay / chargeio-events-v1 / type` on the outer event, including each item in the Events API’s `results`. Seven [event types](https://developers.8am.com/reference/api.html#event-types-list) are covered. Record the outer `id` when [handling redelivery](https://developers.8am.com/reference/api.html#receiving-events).

`transaction.completed` marks capture and the start of settlement. Read `data.type` to identify the affected transaction. The published completion example is a refund. `transaction.failed` can carry a stored `data.failure_code`.

Use `chargeio-list-occurrences-v1 / results[].status` for an individual scheduled payment. Of the five [occurrence states](https://developers.8am.com/reference/api.html#recurring_charge_occurrence), `PENDING` precedes the first attempt, `PAYING` means authorization is underway and `PAID` means collection succeeded. The [list example](https://developers.8am.com/reference/api.html#list-occurrences) shows a paid occurrence with an authorized charge. Its `transactions` give the subsequent charge status or cause of failure.

## Square v2 errors

`square / v2` covers all 164 `errors[].code` values and eight `errors[].category` values in the reviewed [OpenAPI specification](https://github.com/square/connect-api-specification/blob/674f83e43690f385ef89896309fa9f5d612f312a/api.json#L25345-L25361). Select the error object first. The code identifies the specific problem and the category groups errors across endpoints. A response can have several errors, and a bulk response can include errors for individual operations.

When [handling a duplicate, referral or uncertain outcome](https://developer.squareup.com/docs/build-basics/general-considerations/handling-errors), check the original payment, refund or request before deciding whether further action is appropriate. Square’s [CreatePayment response](https://developer.squareup.com/reference/square/payments-api/create-payment) can carry an error independently of a payment object.

## PayPal Orders v2

`paypal / orders-v2` covers six top-level `status` values. In a purchase unit’s authorization or capture, `processor_response` contains `response_code` (154 values), `avs_code` (24), `cvv_code` (13) and `payment_advice_code` (15). Preserve leading zeros. Even when the [order status](https://developer.paypal.com/api/orders/v2/definitions/order) is `COMPLETED`, inspect the individual [payment](https://developer.paypal.com/api/orders/v2/definitions/purchase_unit) before fulfillment. From 0.74.0, `decide` and `inspect` never report `COMPLETED` as the outcome of an order with a refused payment.

In PayPal’s [card verification tables](https://developer.paypal.com/platforms/checkout/advanced/customize/card-decline-errors/), Maestro’s literal AVS string `"Null"` means a missing result. A missing field or JSON null provides no lookup key. The CVV table labels unlisted results “All others.” Network context matters for address checks and advice `02` and `03`.

### Capture Order error details

Use `paypal / orders-v2-capture / details[].issue` for errors from `POST /v2/checkout/orders/{id}/capture`. The [capture table](https://developer.paypal.com/api/orders/v2/error-messages) assigns 97 issues. The operation’s [error example](https://github.com/paypal/paypal-rest-api-specifications/blob/90e8041ffe02d80c452d2b476bedd59a8d219bdc/openapi/checkout_orders_v2.json#L2710-L2718) also shows `ACTION_DOES_NOT_MATCH_INTENT` when an order was created with `AUTHORIZE` intent. An error with only a `name` supplies no detail key.

For `ORDER_ALREADY_CAPTURED`, [check each purchase unit’s capture status and amount](https://developer.paypal.com/api/orders/v2/definitions/order_status/) before fulfillment. For `ORDER_COMPLETION_IN_PROGRESS`, PayPal is still capturing the approved order on the merchant’s behalf. Use the Orders profile for processor responses or the order’s current state.

## USAePay CGI Transaction API

`usaepay / transaction-api` accepts decoded URL-encoded fields from the [CGI response](https://help.usaepay.com/developer/transaction-api/#cgi-result-variables).

| Wire field | Values | Interpretation |
| --- | ---: | --- |
| `UMerrorcode` | 20 | Five-digit error. Preserve leading zeros and read `UMresult` for the operation outcome. |
| `UMresult` | 5 | `P` is partial authorization, with the actual amount in `UMauthAmount`. `V` requires cardholder authentication. |
| `UMcvv2ResultCode` | 6 | Single-letter security-code result. |
| `UMavsResultCode` | 36 | Fifteen address-verification codes and 21 platform alternatives. |

Keep significant spaces when decoding AVS. [Fixtures](https://github.com/ilanco/omnipay-usaepay/blob/2e41416ea3062af9af25bb67a922ae153491a7a4/tests/Mock/AuthorizeFailure.txt#L12) contain `XX%20` and [three spaces](https://github.com/ilanco/omnipay-usaepay/blob/2e41416ea3062af9af25bb67a922ae153491a7a4/tests/Mock/RefundSuccess.txt#L11), both valid unlisted values. An absent security-code result supplies no key.

The [PHP client](https://github.com/usaepay/usaepay-php/blob/5f7ead44488ab41eb9c37d0cd1acc5eaac678b72/usaepay.php#L518-L539) can generate `10132` locally after an unreadable reply. It remains unknown in this CGI field.

## Stax Pay transactions

Use `stax / stax-pay` for merchant REST transactions. The three [transaction statuses](https://docs.staxpayments.com/docs/payment-status) describe the requested operation. `SUCCESS` can refer to an authorization, capture, refund or void.

`PENDING` can mean a queued terminal payment or an unresolved gateway response. Retrieve the original transaction to see whether it finished.

Stax can return HTTP 200 with `success=false` and `message=terminalservice.waiting` during both [direct](https://docs.staxpayments.com/reference/charge) and [queued](https://docs.staxpayments.com/reference/charge-queue) terminal charges. The customer may still be using the terminal.

For lookup, convert JSON booleans to `true` or `false` strings. The message field accepts structured `terminalservice.` tokens. Free-form gateway messages, processor numbers and the separate terminal-status route have other formats.

## Adyen Checkout v72 payments

`adyen / checkout-v72-payments` covers the 14 `resultCode` values for `/payments` and `/payments/details` and 42 `refusalReasonCode` values for online authorization. Interpret [the result](https://docs.adyen.com/api-explorer/Checkout/72/post/payments) first. Adyen says to ignore refusal code `0` on an authorised payment.

For partial authorization, compare the approved amount. Manual capture still requires a separate capture. Reconcile the payment record or webhook before fulfillment.

If `additionalData.merchantAdviceCode` is present, check [Adyen’s Mastercard guidance](https://docs.adyen.com/development-resources/raw-acquirer-responses/#mastercard-merchant-advice-codes) separately. Both `03` and `21` prohibit retrying the payment. Code `21` concerns a canceled recurring agreement. The v72 schema specifies a string, but the published payment examples do not establish whether that string includes the label. The SDK recipe marks the result incomplete and retains any independently mapped refusal instructions. The source audit flags new response examples for review.

An Adyen [refusal reason](https://docs.adyen.com/development-resources/refusal-reasons/#refusal-responses) can represent several network responses. [Simulator inputs](https://docs.adyen.com/development-resources/testing/result-codes/) such as `1` and `13` trigger test scenarios. Use the code actually returned in the named field.

## Braintree Node transactions

`braintree / node` describes fields on the Node SDK’s [Transaction](https://developer.paypal.com/braintree/docs/reference/response/transaction/node). Select the response field for the stage you are investigating.

| Transaction field | Values |
| --- | ---: |
| `status` / `gatewayRejectionReason` / `processorResponseType` | 13 / 10 / 3 |
| `processorResponseCode` / `processorSettlementResponseCode` | 1,007 / 16 |
| `avsPostalCodeResponseCode` / `avsStreetAddressResponseCode` | 6 each |
| `avsErrorResponseCode` / `cvvResponseCode` | 2 / 7 |
| `merchantAdviceCode` | 15 |
| `achReturnCode` | 71 |

A gateway rule can reject a transaction before or after authorization. Read the affected stage and amount. Refund code `1005` means the refund proceeded to settlement despite an authorization decline. Check the [settlement response](https://developer.paypal.com/braintree/docs/reference/general/processor-responses/settlement-responses).

[Authorization codes](https://developer.paypal.com/braintree/docs/reference/general/processor-responses/authorization-responses) `2109`–`2999` share one processor-decline meaning. Each lookup returns the submitted four digits. When Braintree classifies a decline, `processorDeclineType` records hard or soft. Any decision to retry requires additional context.

Nine gateway rejection reasons come from the Node SDK and its reference. The tenth, `excessive_retry`, is named by Braintree’s [PHP SDK](https://github.com/braintree/braintree_php/blob/5b201c452ece50dc96c2125f76843a5a76ef6022/lib/Braintree/Transaction.php#L185), its Ruby, Python, Java and .NET SDKs and the [GraphQL enum](https://developer.paypal.com/braintree/graphql/reference/types/gateway-rejection-reason). The Node SDK returns the gateway’s string unchanged, so a Node integration can receive it. Braintree publishes no description of the value. The entry tells the merchant to stop resubmitting and claims no card-network retry rule.

For `avs`, `cvv` and `avs_and_cvv` the action stays `inspect_response`. A merchant can [configure a rejection](https://developer.paypal.com/braintree/articles/guides/fraud-tools/basic/avs-cvv-rules) for a check that was not provided, not verified or not supported by the issuer, so the reason alone does not establish a mismatch. Read the individual AVS and CVV results, which inspection reports as separate signals.

`unrecognized` stays unmapped for both `status` and `gatewayRejectionReason`. The Ruby, Java and .NET SDKs define it for both fields as the placeholder they substitute for a value they do not know. The PHP SDK defines it for `status`. The Node SDK, the transaction references and the [status reference](https://developer.paypal.com/braintree/docs/reference/general/statuses) do not list it, so it is an SDK-side fallback and not a gateway status. Evidence checked 2026-12-14.

`achReturnCode` is present when a webhook reports a returned ACH transaction. It covers all 70 returns in `nacha / ach / returnCode`, each with that profile’s meaning and action, and `RJCT`, which the bank processor uses to [reject a transaction](https://developer.paypal.com/braintree/articles/guides/payment-methods/ach#rejects) for an error in its details. Braintree’s [ACH guide](https://developer.paypal.com/braintree/articles/guides/payment-methods/ach#returns) lists seven common returns and refers to Nacha for the rest, so an entry for an unlisted code cites that referral. `achRejectReason` is free text describing a reject and is never looked up. `networkResponseCode` is out of scope: Braintree states that `processorResponseCode` is the source of truth.

Preserve the leading zero in Mastercard `merchantAdviceCode` values `01`–`04`. In Braintree’s [advice table](https://developer.paypal.com/braintree/docs/reference/general/merchant-responses/merchant-advice-codes), `03` stops attempts on this payment and `21` stops the recurring payment in scope. Codes `24`–`30` specify waiting periods, while `02` gives no interval.

## Checkout.com Payments API

`checkout.com / payments-201` describes the top-level HTTP 201 response to `POST /payments`. An HTTP 201 body can report approval or decline. Use `response_code` for 76 supported identifiers and `status` for five payment states.

Pass the code to lookup as an exact string. The [operation example](https://api-reference.checkout.com/v1/swagger.json) shows numeric `10000`, while the schema and SDK examples use strings. For a pending payment or scheduled retry, retrieve the original payment. Confirm capture before fulfilling an order.

The [response-code table](https://www.checkout.com/docs/developer-resources/codes/api-response-codes) includes payouts, captures and refunds. The initial-payment profile covers approval `10000`, 34 soft declines, 15 hard declines and 26 risk responses with payment evidence. Other valid five-character identifiers remain unknown.

Starting in 0.74.0, `inspect` also reads [follow-up guidance](https://www.checkout.com/docs/developer-resources/codes/recommendation-codes) on a response with `approved: false` and `status: "Declined"`. Preserve leading zeros and field names. The POST /payments schema and guidance use strings. An authorized response example includes the number `2`. Never infer a string code by padding a number. Code `"03"` in `processing.recommendation_code` or `processing.partner_merchant_advice_code` means `stop`. Mastercard `"21"` in the latter field also means `stop`. Confirm the cancellation scope before changing future billing. These signals never replace the primary outcome or authorize a retry.

Codes `30016`–`30019` concern payouts or original credits, and `30401`–`30403` concern capture. Results under HTTP 202 and codes inside action, scheme or API-error objects have their own response contracts.

`20154` signals an authorization requiring 3D Secure. Visa [stop instructions](https://support.checkout.com/hc/en-us/articles/29172429613970-What-is-the-Visa-Stop-Payment-Service-VSPS) can arrive as `20012`, `200R1` or `200R3`. Check their scope before further collection.

For a client or entity [risk decision](https://www.checkout.com/docs/developer-resources/codes/api-response-codes#Client-level_response_codes), inspect the payment’s risk assessment. For global rules, inspect the declined event. `42206` names an email-domain list, but the publisher gives conflicting indications of who owns it.

## Dwolla ACH transfers

`dwolla / ach-transfers` covers four transfer `status` values and 25 `code` values on the linked failure resource. The [transfer lifecycle](https://developers.dwolla.com/docs/transfer-lifecycle#transfer-statuses) allows a return after `processed`, including when wallet funds were available.

Follow the [failure link](https://developers.dwolla.com/docs/transfer-failures#list-of-possible-return-codes-descriptions-and-actions) for the actual return code. From 0.75.0, `detectAndInspect` recognizes the [failure resource](https://github.com/Dwolla/dwolla-openapi/blob/607e27de881aacf06c3e3a7dd267952cc10504da/specs/resources/transfers/retrieveTransferFailureReason.yml#L56-L79) when its `_links.self.href` is `https://api.dwolla.com/transfers/{id}/failure` or `https://api-sandbox.dwolla.com/transfers/{id}/failure`, its `code` is `R` and two digits and its `description` is not null. Without that link, call `inspect` with `operation: "failure"`. Check related events for changes to the customer or funding source. For a code outside Dwolla’s transfer-failure table, the [Python example](javascript.md#ach-returns-in-python) keeps the Dwolla result and looks up an independently confirmed ACH return under Nacha.

### ACH failure event topics

Use `dwolla / ach-failure-events / topic` on the top level of a webhook delivery or [retrieved Event](https://github.com/Dwolla/dwolla-openapi/blob/607e27de881aacf06c3e3a7dd267952cc10504da/specs/resources/events/retrieveEvent.yml#L78-L84). Three [transfer failure topics](https://developers.dwolla.com/docs/transfer-failures#retrieving-the-reason-for-a-failed-bank-transfer) identify the affected transfer. Four others report customer or funding-source changes.

A customer can also be deactivated manually, and a funding source can be removed on request. Check the related transfer before attributing either event to an ACH return.

## Worldpay Access Card Payments v7

Use `worldpay / access-card-payments-v7` for HTTP 201 responses to [customer-initiated](https://docs.worldpay.com/access/products/card-payments/authorize-a-payment#response) and [merchant-initiated](https://docs.worldpay.com/access/products/card-payments/repeat-payments#response) authorizations. `outcome` has three values. Preserve capitalization and spaces in `Sent for Settlement`.

An `authorized` outcome can be partial. Compare the authorized amount and current payment status before completing the order.

Worldpay documents 13 [refusal advice codes](https://docs.worldpay.com/access/products/reference/refusal-response#refusal-advice-codes) for supported Mastercard or Maestro payments. `03` stops attempts on this payment, `21` stops the recurring or installment arrangement in scope, and `22` stops this declined installment.

`advice.code` gives 72 hours for `02` and specific intervals for `24`–`30`. Preserve leading zeros and check acquirer support, eligibility and the payment state.

Read `riskFactors[].type` (three values), `.risk` (four) and `.detail` (two) from the same [risk factor](https://docs.worldpay.com/access/products/card-payments/authorize-a-payment#riskfactors). For example, `avs`, `postcode` and `notChecked` mean the postal code went unchecked. An authorized payment can have risk factors. Read `outcome` for the decision.

Account configuration controls whether [`refusalCode`](https://docs.worldpay.com/access/products/reference/refusal-response/scheme-codes) is a Worldpay, scheme or acquirer code.

## Plaid Auth

`plaid / auth-get-2020-09-14 / error_code` describes six Item errors, two institution outages and an invalid access token on `POST /auth/get`. These [Auth errors](https://plaid.com/docs/errors/#most-common-errors) affect access to account data before a payment. For `ITEM_LOGIN_REQUIRED`, have the account holder reauthenticate the existing connection in [Link update mode](https://plaid.com/docs/link/update-mode/). For `PRODUCT_NOT_READY` during microdeposit verification, check whether verification has finished before requesting the data again.

The same nine codes describe a stored Item error. Inspection reads `item.error.error_code` from an [`/item/get` response](https://plaid.com/docs/api/items/#itemget) and `error.error_code` from an [Item webhook](https://plaid.com/docs/api/items/#error) with `webhook_type = ITEM` and `webhook_code = ERROR`. A null or missing Item error yields no signal. An `error` member on any other webhook is left unread. A body with more than one of these shapes is invalid input, even when only one of them holds an error. Plaid has two operations. Inspection uses `authError` when `operation` is omitted.

`plaid / auth-webhooks-2020-09-14` covers four [Auth webhooks](https://plaid.com/docs/api/products/auth/#webhooks). Pass `operation: "authWebhook"`. The body must carry `webhook_type = AUTH`, so another product’s `DEFAULT_UPDATE` is rejected as invalid input. `webhook_code` reads `AUTOMATICALLY_VERIFIED`, `VERIFICATION_EXPIRED`, `DEFAULT_UPDATE` and `SMS_MICRODEPOSITS_VERIFICATION`. For an SMS microdeposit webhook, `status` carries the result as `MANUALLY_VERIFIED` or `VERIFICATION_FAILED` and becomes the primary result. A missing or unlisted status leaves the verification unresolved. A verified account or refreshed Auth data says nothing about whether a transfer settled.

With two profiles, an exact Plaid lookup names its field, for example `field: "error_code"`.

## QuickBooks Payments v4

`quickbooks / payments-v4 / errors[].code` covers 19 PMT identifiers. Intuit’s [specific-code table](https://static.developer.intuit.com/output_html/qbpayments/docs/develop/troubleshooting/error-codes.html#error-codes) lists 18 and its [general error response](https://static.developer.intuit.com/output_html/qbpayments/docs/develop/troubleshooting/error-codes.html#fault-and-error-elements) shows `PMT-10305`. Select a single error object. `0` is a separate success sentinel and a valid unlisted code such as `PMT-1004` returns unknown.

Four fraud warnings describe a processed charge whose automatic refund failed. Follow the [payment workflow](https://static.developer.intuit.com/output_html/qbpayments/docs/workflows/process-a-payment.html) to confirm the charge was captured and check the refund record before issuing a manual refund. An authorization-only charge cannot be refunded. The four fraud errors describe cancellation under the merchant’s fraud settings.

## Clover Ecommerce Create Charge

`clover / ecommerce-v1` applies to `POST /v1/charges` in the US or Canada. The nested `error.code` covers 11 entries scoped by the [published tables](https://docs.clover.com/dev/docs/ecommerce-error-codes) to Create Charge, Charge or Any request. The optional `error.decline_code` carries separate issuer detail. Token-only, capture, refund and order-only codes fall outside this operation.

The [charge error schema](https://docs.clover.com/dev/reference/createcharge#response-schemas) also declares seven `error.type` categories. `card_error` directs you to the card-related details. `authentication_error` points to API credentials.

For a used token or an uncertain connection, processing or idempotency error, check the original charge. A request with `capture=false` can leave an authorization awaiting capture.

## Heartland US Portico SOAP

`heartland / portico-soap-v1 / Header.GatewayRspCode` covers successful header `0` and eight gateway exceptions from `DoTransaction`. Pass the [XML integer](https://cert.api2.heartlandportico.com/gateway/porticosoapschema/build/default/PosGateway_xsd~e-PosResponse~e-Ver1.0~e-Header~e-GatewayRspCode.html) as a decimal string. For example, `<GatewayRspCode>00</GatewayRspCode>` decodes to integer zero, so use `"0"`.

On a [credit sale or authorization](https://github.com/hps/heartland-nodejs/blob/3e9c216007d037e281a7e1c39a50aee1492460f7/lib/services/secure-submit/hps-credit-service.js#L736-L767), the transaction-body `RspCode` gives the separate issuer result. After a timeout, check whether the integration already issued a reversal.

`CheckQuery.TransactionStatus` is optional on a [check inquiry](https://cert.api2.heartlandportico.com/gateway/porticosoapschema/build/default/PosGateway_xsd~c-PosCheckQueryRspType.html) and supports seven exact [status strings](https://cert.api2.heartlandportico.com/gateway/porticosoapschema/build/default/PosGateway_xsd~s-CheckTransactionStatus.html). `Processed` describes processing and `Reinitiated` means another initiation already occurred. Read the transaction record for settlement or a return reason.

## Fiserv EMEA Internet Payment Gateway

Use `fiserv / ipg-rest-v2` on top-level fields in HTTP 200, 409 or 422 JSON responses to [`POST /payments`](https://docs.fiserv.dev/public/reference/submitprimarytransaction) or [`GET /payments/{transaction-id}`](https://docs.fiserv.dev/public/reference/transactioninquiry). `transactionResult` has seven [values](https://docs.fiserv.dev/public/docs/moto-restapi#transaction-result-values) for the requested operation.

For `CREATED` or `WAITING`, follow the continuation and check the original `ipgTransactionId`. For `PARTIAL`, compare approved amount and currency and confirm the checkout can collect the remainder. For `FRAUD`, stop the attempt and follow the merchant’s review procedure.

`transactionState` has 12 [documented values](https://docs.fiserv.dev/public/docs/response-handling-restapi#overall-result). `AUTHORIZED`, `CAPTURED` and `SETTLED` describe different stages. `COMPLETED_GET` confirms an inquiry retrieved details. `TEMPLATE` means a payment URL was created.

Fiserv says to ignore `CHECKED`, `INITIALIZED`, `PENDING` and `READY` when interpreting this field. The older `transactionStatus` is deprecated. Raw `processor.responseCode` depends on the acquiring route.

## PayPal Classic NVP transaction details

Use `paypal / nvp-get-transaction-details` for decoded [inquiry fields](https://developer.paypal.com/api/nvp-soap/get-transaction-details-nvp/#payment-information-fields) from `METHOD=GetTransactionDetails`. The four `ACK` values describe the inquiry. The 13 `PAYMENTSTATUS` values describe the underlying payment, so a successful inquiry can report a pending payment.

`PENDINGREASON` covers 14 spellings. The 16 `REASONCODE` values distinguish reasons for reversal, including complaints, chargebacks, merchant refunds and administrative reversals.

Preserve the exact spelling. PayPal lists `none` and `multi-currency`, while retrieved inquiries also show `None` on a [completed payment](https://gist.github.com/xcommerce-gists/3814391/082cafdc66c257671c9af3e194709d10f0e282e7#file-gettransactiondetails) and `multicurrency` on a [pending payment](https://stackoverflow.com/a/27436975). A missing or empty field supplies no key. `PENDING_REASON` is used by a separate Direct Payment operation.

## PayPal Payflow gateway results and transaction states

`paypal / payflow-gateway / RESULT` covers 74 [gateway results](https://developer.paypal.com/api/nvp-soap/payflow/integration-guide/transaction-responses/#result-values-and-respmsg-text) of one to four digits. Read the transaction type and `RESPMSG` alongside `0`. A verification can be for zero dollars, and an approval can be partial. An inquiry returns the original result in `ORIGRESULT`.

Reconcile the original transaction after `103`, `104` or `109`. `126` means authorized and held for fraud review before settlement. SDK communication errors, `HOSTCODE` and `SUCCESSWITHWARNING` have separate meanings.

`TRANSSTATE` covers 18 [states](https://developer.paypal.com/api/nvp-soap/payflow/integration-guide/transaction-responses/#credit-card-transaction-responses) reported by inquiries and fraud filters. State `0` can be account verification or an approved void. For `1`, read the filter result or inquiry’s original result.

States `6`, `7` and `8` distinguish scheduled, ongoing and successful settlement. The profile includes documented void examples `1003` and `1006` and accepts up to four digits.

For normalized verification, use Payflow’s [gateway response fields](https://developer.paypal.com/api/nvp-soap/payflow/integration-guide/transaction-responses/#credit-card-transaction-responses) `AVSADDR`, `AVSZIP` and `CVV2MATCH`. Each returns `Y` for match, `N` for mismatch and `X` for indeterminate. `IAVS` uses the same letters for international, US or undetermined address verification. Look up a flag only when supplied.

Use `paypal / payflow-paypal-processor` for the raw high-verbosity PayPal processor fields. [`PROCAVS`](https://developer.paypal.com/api/nvp-soap/payflow/integration-guide/transaction-responses/#address-verification-service-responses-from-paypal) has 17 values and [`PROCCVV2`](https://developer.paypal.com/api/nvp-soap/payflow/integration-guide/transaction-responses/#normalized-card-security-code-results) six. Raw `PROCAVS=X` means both address checks matched. Raw `PROCCVV2=M` maps to normalized `CVV2MATCH=Y`.

AVS `R` calls for another address check. Check payment status separately.

## USAePay REST v2

`usaepay / rest-v2` covers five transaction `result_code` values, 11 `status_code` values, 36 `avs.result_code` values and six `cvc.result_code` values. A partial approval (`result_code=P`) gives `auth_amount`. `V` requires cardholder authentication.

A declined sale can still have `status_code=P`. In the [lifecycle table](https://help.usaepay.info/developer/reference/transactioncodes/#transaction-status-codes), `R` can mean a returned check or released card authorization. Keep the three-space AVS token from the [refund example](https://help.usaepay.info/api/rest/#credit-debit-open-refund) intact. It returns unknown.

Eight transaction errors use `error_code`. The [approved transaction example](https://gitlab.com/usaepay/sdk/java/-/blob/0dc35bf20a8d00976d3192a31948b8a7977ef870/src/test/java/usaepay/batchesbatchkeytransactionsgetTest.java#L30-33) pairs `"12"` with `result_code=A`. Check the original authorization.

API request errors use `errorcode`, including JSON integers 47, 155 and 156. On either field, preserve strings exactly and convert a JSON integer to a decimal string. Both fields accept one to six digits. The transaction field `error_code` preserves leading zeros. The request field `errorcode` requires canonical decimal spelling. Local PHP diagnostics `10129`–`10132` remain unknown here.

## USAePay PHP SDK 1.7.1

`usaepay / php-sdk-1.7.1 / errorcode` describes four local diagnostics in [`umTransaction::Process()`](https://github.com/usaepay/usaepay-php/blob/5f7ead44488ab41eb9c37d0cd1acc5eaac678b72/usaepay.php#L403-L413). REST shares the field name, so specify the API. Cast the PHP property to string to preserve any forwarded leading zeros. If USAePay returned the value in a CGI reply, use `transaction-api / UMerrorcode` for its gateway meaning.

`10129` means local validation failed. `10130` and `10131` can occur during transport setup, before sending.

The SDK’s [response handler](https://github.com/usaepay/usaepay-php/blob/5f7ead44488ab41eb9c37d0cd1acc5eaac678b72/usaepay.php#L508-L561) can return `10132` when the connection never opened, the reply was unreadable or a parsed reply lacked `UMerrorcode`. An approval can therefore carry this diagnostic. Read `resultcode` and check the original transaction.

## USAePay Payment Engine payrequests

Use `usaepay / payment-engine-payrequests` for `GET /api/v2/paymentengine/payrequests/{key}`. Its 15 `status` strings track terminal progress. The [pending example](https://docs.paymentengine.io/cloud/payments/get-payrequests-key/#pending-payment) has `sent to device` and no transaction yet.

For `transaction complete`, read `transaction.result_code` for the payment outcome. The terminal can still process the payment if polling stops early or a [timeout occurs](https://help.usaepay.info/api/paymentengine/#timeout-handling).

Top-level `complete` is a string, `"true"` or `"false"`. A processed payment can still require a signature. The [approved response](https://docs.paymentengine.io/cloud/payments/get-payrequests-key/#payment-approved-with-tokenization) also contains boolean `transaction.complete: true` and `transaction.error_code: "00000"`.

Pass lookup string `true` for that observed nested value. Nested `false` returns unknown. Preserve all five zeros in the error code.

## Elavon Converge XML card sales

`elavon / converge-xml-v1` covers the [direct children](https://developer-uat.elavon.com/products/converge/v1/ccsale#response) of the `<txn>` response to `ccsale`. Use `ssl_result` for two overall results and `ssl_result_message` for 27 exact messages. The [gateway and issuer tables](https://developer.elavon.com/products/xml-api/v1/error-codes) supply ten `errorCode` and 15 `ssl_issuer_response` values.

Preserve spaces, punctuation, capitalization and leading zeros. Merchants can customize gateway error text.

Read the [sale examples](https://developer-uat.elavon.com/products/converge/v1/ccsale#examples) before interpreting `ssl_result=0` as full approval. It accompanies both `APPROVAL` and `PARTIAL APPROVAL`. A request for 10.10 can yield authorization of 10.05 and `ssl_balance_due` of 0.05.

A legacy receipt also pairs `0` with `DECLINED`. Check the original authorization and balance before fulfillment.

Uppercase `DECLINED` is an [authorization message](https://developer.elavon.com/products/xml-api/v1/response-codes#credit-card). Mixed-case `Declined` identifies a [merchant fraud rule](https://developer.elavon.com/products/xml-api/v1/3d-secure-2#fraud-prevention-matrix). `APPROBAT` is French for approval. The published label `MUST SETTLE MMDD` is supported literally, and numeric date suffixes remain unverified.

Issuer `11` remains unknown because the sources disagree between partial success and VIP approval. Check, void and recurring-maintenance messages have their own operation contexts.

## J.P. Morgan Online Payments v2

`jpmorgan / online-payments-v2` covers the top-level response from `POST /api/v2/payments`. `responseStatus` has three values and `transactionState` six. HTTP 200 can carry a denial.

In the [partial approval example](https://developer.payments.jpmorgan.com/docs/commerce/online-payments/capabilities/online-payments/how-to/auth-and-capture-payment#partial-authorization-support), a request for 1,234 minor units returns `SUCCESS` and `CLOSED` with only 1,000 approved and captured. `AUTHORIZED` identifies an uncaptured authorization. `CLOSED` identifies a captured payment being sent to the financial institution.

`transactionState=PENDING` requires a further step. The [3-D Secure table](https://developer.payments.jpmorgan.com/api/commerce/online-payments/online-payments/error-codes#successful-responses-200299) shows `responseStatus=PENDING` even though the [response-status enum](https://developer.payments.jpmorgan.com/api/oas/commerce/online-payments/online-payments/online-payments/v2/openapi.json#/components/schemas/responseStatus) lists only `SUCCESS`, `DENIED` and `ERROR`. That disputed response-status spelling returns unknown.

`responseCode` covers 19 exact denial identifiers bound to this operation by the [Australian test cases](https://developer.payments.jpmorgan.com/docs/commerce/online-payments/testing#payment-response-1). For a generic `DECLINED`, read the payment’s `responseMessage`.

The [card network advice field](https://developer.payments.jpmorgan.com/api/oas/commerce/online-payments/online-payments/online-payments/v2/openapi.json#/components/schemas/additionalData/properties/merchantAdviceCode) accepts exact two-digit strings. Advice `03` stops the indicated payment and `21` stops recurring payments covered by the instruction. Inspection keeps this field separate from the payment outcome.

For `responseCode`, lookup accepts 2–50 ASCII letters or underscores or an exact two-digit string. Unlisted `APPROVED` and `00` return unknown here. The [response example](https://developer.payments.jpmorgan.com/api/oas/commerce/online-payments/online-payments/online-payments/v2/openapi.json#/paths/~1payments/post/responses/200/content/application~1json/examples/Success) places network `00` in `paymentMethodType.card.networkResponse.networkResponseCode`.

## Nuvei REST 2.0 card sales

Use `nuvei / rest-v2-card-sale` for synchronous, non-3DS `Sale` responses from `POST /payment-api/payments`. Read `result.status` first. The [approved example](https://docs.nuvei.com/documentation/additional-links/rest-2-0/features/card-flows-operations/non-3d-secure/#example-payments-non-3ds-response) returns the requested amount and currency.

Use settlement records to confirm receipt of funds. Nuvei’s [`Auth` flow](https://docs.nuvei.com/documentation/additional-links/rest-2-0/features/financial-operations/auth-and-settle/) has separate authorization and settlement operations.

When `result.status` is `declined`, inspection reports the recognized `result.errors.code` as primary. Code `1000.1162` means an invalid transaction and `1000.1167` means a formatting problem. Both the status and the detail appear in `signals`. The status stays primary if the detail is missing, unknown or malformed, or if the sale was approved.

Nuvei groups both under [HTTP 200 issuer declines](https://docs.nuvei.com/documentation/additional-links/rest-2-0/integration/response-handling/#1000-decline-statuses-with-http-status-code-200), while the operation’s [OpenAPI definition](https://docs.nuvei.com/api/v2/main/downloads/json/Payments-API.json) lists 201 as its only successful HTTP status. The Decline fixtures reconstruct those two cases from the [Nuvei test-card scenarios](https://docs.nuvei.com/documentation/additional-links/rest-2-0/integration/testing-cards/#cards-that-return-declined) and the issuer-code table. Nuvei’s HTTP status and dotted codes have yet to be observed together in a test response.

## Reproducing & Auditing the Dataset

When the field-specific code count changes, run `python3 -B scripts/render_social_card.py` with the browser tests’ Playwright and Chromium, then check the full image and thumbnail before rebuilding the site.

### Audit lookup and inspection coverage

Run either report from the repository root. Omit `--processor` to audit every provider.

```sh
python3 -B scripts/audit_coverage.py fields --processor authorize.net
python3 -B scripts/audit_coverage.py decisions --processor authorize.net
```

`fields` lists each catalog field, its stored entries, its reachable code count, and the named operations that inspect it. A blank inspection column means the field is available through exact lookup. The code-only status shortcut has its own column.

`decisions` compares stored entries where one processor uses the same normalized reason with different actions, card statuses, error kinds or audiences. Read the specific API, field, code and its citations before changing guidance. The optional `rangeLast` column gives the inclusive upper bound of a stored range. For example, a Braintree merchant advice code can stop recurring payments while a separate authorization code explains the decline.

### Compare catalog snapshots

Run `python3 -B scripts/diff_catalog.py before.json after.json` to compare two indexed catalog snapshots from 0.67.0 onward. The files group rows by `processor|api|field`. Exact codes are object keys, ranges store inclusive bounds, and each row resolves its `sourceIds` against the shared `sources` array. For earlier snapshots, run the comparison tool from their checkout.

The JSON report identifies each file by its data version and SHA-256 hash. Changed entries show the old and new values, including accompanying source edits. The classification distinguishes evidence (`sources`, `tested`), description (`processorText`), and behavior. Field profiles report lookup patterns and declared counts. Each stored range appears once, with any exact-code overrides listed separately when they change.

The self-hosted API’s `GET /v1/version` links to the changelog for its installed catalog. Bundled reports begin with `0.65.0-dev.1`. After updating the catalog, run `python3 -B scripts/build_changelog.py` in a checkout with full history. Use `--check` to verify the committed report byte for byte. In a shallow checkout or source archive, supply the preceding snapshot with `--before path/to/previous-catalog.json`. An archive preserves its existing report if the supplied snapshot differs.

An existing checkout with Git’s automatic CRLF conversion may keep the old line endings after an upgrade, causing a SHA-256 mismatch. Move `data/catalog.json` aside as a backup, then run `git restore --worktree -- data/catalog.json` to recreate it with LF endings. Run `python3 -B scripts/build_changelog.py --check` to verify the repair.

Run `bash test/install-clients.sh` to verify the catalog bytes in the npm tarball, Python source distribution and wheel, and Composer ZIP. It prints their shared catalog version and SHA-256 digest.

### Build a tested package bundle

From a Git checkout, run the following with Git, Node/npm, Python/pip/venv, PHP and Composer installed.

```sh
python3 -B scripts/build_release.py ../decline-packages
```

The command builds committed `HEAD` in a clean local checkout and installs all four archives before writing the bundle to a new directory. Its `manifest.json` identifies the source commit, local tags pointing to it, the catalog version and digest, and the filename, package identity, byte size and SHA-256 of each archive. Composer’s version is `null` when its package metadata omits it. The digests identify the files in this bundle. On POSIX the build preserves Git’s executable bits, sets tracked file timestamps to the commit time and runs packaging in UTC. Rebuilding the same commit with the same package tools and compression libraries produces matching archives in the tested environments. Different toolchains can produce different bytes.

### Verify a cited passage

New and edited entries need at least one descriptive publisher quote. Keep the identifier when it binds the field to the code and add the shortest excerpt that explains the result. Run `git show origin/main:data/catalog.json | python3 -B scripts/check_citation_floor.py` before opening a PR. This checks the shape of the quote. Review the source separately. For supplemental excerpts, update `scripts/citation_excerpts.tsv` and rerun the relevant builder.

The weekly citation report checks excerpts in commit-pinned GitHub line ranges, Stripe error-code rows and Dwolla ACH return-code tables. For Stripe, the fragment must identify a unique first-column cell under the Error code and Description headers. The audit reads the complete identifier from its code element in the server-rendered HTML. It decodes entities and joins text across optional word breaks. Forced line breaks split an identifier. The parser reads static HTML. It preserves visible text marked `aria-hidden` and skips identifier cells containing omitted or hidden markup. A quoted description must appear in the row for each cited Stripe or Dwolla code. A reviewer still checks whether the passage supports the guidance. The summary counts each source separately and includes pairs outside the pilot, such as PDF citations. Download the JSON artifact for affected fields and codes. [Weekly citation report](https://github.com/pwngh/decline/actions/workflows/citation-audit.yml) · [Stripe error codes](https://docs.stripe.com/error-codes)

Dwolla return codes must appear in the Code column under the cited Administrative, Unauthorized or General Returns heading. The weekly check follows the visible HTML table on the [transfer-failure guide](https://developers.dwolla.com/docs/transfer-failures).

Run `python3 -B scripts/audit_citations.py` locally, or add `--json` for the full report. A quote found outside its cited lines or in another supported provider row is reported as `outside_anchor`. Missing or ambiguous targets are reported as `invalid_anchor`, and a changed excerpt at a valid target as `missing_quote`. Any of these findings sets the audit status to `contradicted`.

The workflow saves the report, then fails unless the status is `passed`. If a source cannot be read, the status is `unavailable`. An unrecognized Stripe or Dwolla table gives `unsupported`. If any of the three groups has no citations to check, the status is `incomplete`. When issues overlap, the report keeps all counts and gives priority to `contradicted`, then `unavailable`, `unsupported` and `incomplete`.

Unsupported pinned GitHub formats and out-of-scope URLs count toward the unsupported pair total without failing the workflow. A reviewer updates `checkedAt` after confirming the passage supports the mapping.

The weekly source audit also checks the Stripe decline and advice tables, the Adyen Mastercard guidance, and the two Checkout.com processing advice tables. It verifies the corresponding API response definitions. These checks run separately from the weekly citation report.

### Rebuild a processor dataset

From the repository root, `npm test` checks the bundled catalog and shared lookup vectors without submitting payments. To compare one group with its source, run the named Python script with `--check`. For example:

```sh
python3 -B scripts/build_square.py --check
python3 -B scripts/build_square.py --check --upstream /path/to/api.json
```

The first command reads the pinned specification. The second reads your local copy. The table lists the corresponding checker for each group, any extra option, and the offline input it expects.

Each checker identifies its own source URLs and filenames in the [build scripts](https://github.com/pwngh/decline/tree/main/scripts). Sources, licenses and the scope of the extracted identifiers are listed in the [third-party notices](../THIRD_PARTY_NOTICES.md). The AIM PayPal, Boarding, historical Authorize.net and Visa PDF checks use `pypdf`.

| Group | Checker in `scripts/` (add `--check`) | Offline option and input |
| --- | --- | --- |
| Authorize.net JSON | `build_authorizenet.py` | `--upstream-dir DIR` with the named sources, including `in-app.html`, `apple-pay-153-fields.json` and the receipt guide `AIM_guide_XML_2015.pdf`. |
| Get Transaction Details statuses | `build_anet_reporting_status.py` | `--upstream-dir DIR` with `api-reference.html`, `AnetApiSchema.xsd`, `node-contracts.js` and `transaction-status-support.html`. |
| Accept.js | `build_acceptjs.py` | `--upstream-dir DIR` with `acceptjs.html`. |
| Authorize.net webhooks | `build_anet_webhooks.py` | `--upstream-dir DIR` with `webhooks.html` and `credit-card-tutorial.html`. |
| AIM PayPal | `build_aim_paypal.py` | `--upstream-dir DIR` with `PayPal_NVP_guide.pdf` and `badu-errors.go`. |
| Merchant Boarding | `build_boarding.py` | `--upstream-dir DIR` with `mb-guide.pdf`, `responseCodes.json` and `badu-errors.go`. |
| Historic Authorize.net and ARB (102 assignments across seven fields) | `build_anet_legacy.py` | `--upstream-dir DIR` with `09inauth.pdf`, `ARB_2007_guide.pdf`, `CP_guide.pdf`, `AuthorizeNetCP.php`, `SIM_guide.pdf`, `inperson-android.md`, `inperson-ios.md` and `badu-errors.go`. |
| Nacha / ISO 8583 | `build_nacha.py` / `build_de39.py` | `--upstream FILE` with `addenda99.go` or `annotate.go` respectively. See the [ISO wire check](iso8583.md#reproduce). |
| Stripe declines | `build_stripe.py` | `--upstream DIR` with `error.go`, `StripeDeclineCode.cs` and `decline-codes.ts`. |
| Stripe general errors | `build_stripe_errors.py` | `--upstream-dir DIR` with `codes.md`, `spec3.json` and `error.go`. |
| NMI Direct Post | `build_nmi.py` | `--source-dir DIR` pointing to `PaymentGatewayDotnet/Shared`. |
| NMI Query and webhooks | `build_nmi_reporting.py` | `--source-dir DIR` with its `INPUTS` files. |
| AffiniPay | `build_affinipay.py` | `--upstream DIR` with the four Summit PHP files, `charge.dto.ts` and `docs.html`. Run again with `--events` and `--occurrences` separately for those profiles. Each needs only `docs.html`. |
| Square errors | `build_square.py` | `--upstream FILE` with `api.json`. |
| PayPal Orders | `build_paypal.py` | `--upstream FILE` with `checkout_orders_v2.json`. |
| PayPal Capture Order | `build_paypal_capture.py` | `--upstream DIR` with `checkout_orders_v2.json` and `orders-errors.html`. |
| PayPal Classic NVP / Payflow | `build_paypal_nvp.py` / `build_payflow.py` | `--upstream DIR`. NVP uses its six `INPUTS` files. Payflow uses `responses.md`, `TransactionResponse.cs` and `WPPPF_Guide.pdf`. |
| USAePay CGI / PHP SDK | `build_usaepay.py` | `--upstream DIR` with the named sources. Run separately with `--php` and pinned `usaepay.php` for the SDK. |
| USAePay REST / terminal requests | `build_usaepay_rest.py` / `build_usaepay_payrequests.py` | `--upstream DIR` with each checker’s named inputs. |
| Visa | `build_visa.py` | `--upstream DIR` with `visa-rules-public.pdf`. |
| Stax | `build_stax.py` | `--upstream DIR` with `payment-status.md`, `get.md`, `direct.md`, `queue.md` and `StaxTransaction.swift`. |
| Adyen | `build_adyen.py` | `--upstream DIR` with `CheckoutService-v72.json` and `refusals.md`. |
| Braintree | `build_braintree.py` | `--upstream DIR` with `transaction.js`, `transaction_gateway_spec.js`, `tx.html`, `auth.html`, `settlement.html`, `statuses.html`, `advice.html`, `ach.html`, `gateway-rejection-reason.html`, the PHP SDK’s `Transaction.php` and Moov’s `addenda99.go`. |
| Checkout.com | `build_checkout.py` | `--upstream DIR` with `swagger.json`, `response-codes.html`, `test-cards.html`, `requestPayment.js` and `decline-codes.ts`. |
| Dwolla | `build_dwolla.py` | `--upstream DIR` with `Transfer.yml`, `retrieveTransferFailureReason.yml`, `addenda99.go`, `lifecycle.md` and `failures.md`. Run separately with `--events` using `Event.yml`, `failures.md` and `webhook-events.md`. |
| Worldpay | `build_worldpay.py` | `--upstream DIR` with `card-payments-v7.json`, `authorize-a-payment.html`, `repeat-payments.html`, `refusal-response.html` and `checkout_orders_v2.json`. |
| Plaid | `build_plaid.py` | `--upstream DIR` with `overview.md`, `item.md`, `institution.md`, `invalid-input.md` and the five named SDK files. Add `--webhooks` for the Auth webhook profile, with `auth-api.md` and the four webhook SDK files named in the builder. |
| QuickBooks / Clover / Heartland | `build_quickbooks.py` / `build_clover.py` / `build_heartland.py` | `--upstream-dir DIR`. QuickBooks uses `errors.html` and `quickbooks.rb`. Clover uses `errors.html`, `createcharge.html` and three PHP files. Heartland uses the five files in `SOURCES`. |
| Fiserv | `build_fiserv.py` | `--upstream DIR` with `primary.md`, `inquiry.md`, `moto.md` and `response-handling.md`. |
| Elavon / J.P. Morgan | `build_elavon.py` / `build_jpmorgan.py` | `--upstream DIR` with the inputs in each checker. |
| Nuvei | `build_nuvei.py` | `--upstream DIR` with `Payments-API.json`, `sale.html`, `response-handling.html` and `testing-cards.html`. |

The Authorize.net audit covers 478 production identifiers and one development placeholder in the [gateway feed](https://developer.authorize.net/api/reference/responseCodes.html). Of those production identifiers, 293 have a verified JSON field and 338 have a verified field in at least one supported profile. The remaining 140 await field evidence.

The table counts distinct identifiers in JSON responses and transaction reports. Verification fields, webhook statuses and Accept.js messages have separate inventories.

| Feed group | Response only | Reporting only | Both | Unmapped in JSON | Placeholder |
| --- | ---: | ---: | ---: | ---: | ---: |
| Informational I codes | 6 | 0 | 0 | 5 | 1 |
| API E codes | 89 | 0 | 0 | 72 | 0 |
| Numeric reasons | 6 | 174 | 18 | 108 | 0 |

Point both commands at your local copy of the feed. The first checks JSON coverage. The second includes all supported Authorize.net profiles and lists production identifiers without a verified field.

```sh
python3 -B scripts/audit_authorizenet.py /path/to/responseCodes.json
python3 -B scripts/audit_authorizenet.py /path/to/responseCodes.json --all-profiles --missing
```

The [Catalog lifecycle workflow](../.github/workflows/catalog-lifecycle.yml) checks end dates each Monday. To reproduce a report locally, run `python3 -B scripts/audit_lifecycle.py --as-of YYYY-MM-DD --json`. The last effective day counts as current. The report flags dates ending today, in the next 30 days, or already past. A rule date applies only to that entry’s rule reference. An issue requests source review before a maintainer changes a mapping.

The optional Authorize.net checks below make read-only calls to the sandbox. Enable `replay_sandbox` on a manual run of the same workflow to save the results of all four fixtures, including any changed or unavailable responses. The empty authentication request returned `messages.resultCode=Error` and `E00003`. A fictional Account Updater merchant returned `E00007`.

The merchant-auth checks returned `E00059` for a subscription status request using a password and `E00124` for a merchant details request using an invalid OAuth token. These observations do not establish how a live payment will be processed.

```sh
python3 -B scripts/check_authorizenet_sandbox.py
python3 -B scripts/check_authorizenet_sandbox.py --account-updater
python3 -B scripts/check_authorizenet_sandbox.py --merchant-auth
python3 -B scripts/check_authorizenet_sandbox.py --all --json
```

Two more checks authorize a test payment and need a sandbox merchant. Set `AUTHORIZENET_API_LOGIN_ID` and `AUTHORIZENET_TRANSACTION_KEY`, then run the command below, or add both as repository secrets and enable `replay_sandbox_payments` on a manual run. One payment expects `transactionResponse.responseCode` `1`. The other is billed to ZIP code 46282, which the [testing guide](https://developer.authorize.net/hello_world/testing_guide.html) declines, and expects `2`. With fictional credentials the sandbox accepts both requests and stops at sign-in with `E00007`. Neither payment has been replayed with a real sandbox merchant.

```sh
python3 -B scripts/check_authorizenet_sandbox.py --payments
```

### Compare current publisher definitions

The [weekly source audit](https://github.com/pwngh/decline/actions/workflows/source-audit.yml) runs every provider checker in `scripts/build_*.py` with `--check`, including the profiles selected by a flag. Each checker reads its publisher sources as they are now, verifies the pinned digests and reproduces its catalog profile. A changed source needs review even when the change is outside the catalog’s fields. A distinct set of changed sources opens one review issue. A source that cannot be read is reported as unavailable and fails the run without opening an issue.

Run `python3 -B scripts/audit_sources.py` for the summary or add `--json` for each checker’s command and finding. Four checkers read PDFs and need `pypdf`.

The [weekly Square audit](https://github.com/pwngh/decline/actions/workflows/square-audit.yml) compares the reviewed and current revisions of Square’s OpenAPI specification for `errors[].code` and `errors[].category`. Its JSON report identifies additions, removals, and changes to published definitions. A distinct change set opens one review issue. Feed errors appear in the workflow history.

Run `python3 -B scripts/audit_square.py` for the summary or add `--json` to inspect the changes. The report records both source revisions and the observation time.

The [weekly Stripe audit](https://github.com/pwngh/decline/actions/workflows/stripe-audit.yml) compares the four reviewed `stripe / v1 / error.type` values with the enum in Stripe’s current OpenAPI specification. Run `python3 -B scripts/audit_stripe.py --json` for membership changes and catalog coverage, or pass `--revision <commit>` to replay a publisher revision. An unavailable specification or unrecognized binding produces an incomplete report.

The [weekly Adyen audit](https://github.com/pwngh/decline/actions/workflows/adyen-audit.yml) compares the optional `resultCode` in the HTTP 200 JSON responses from Checkout v72 `POST /payments` and `POST /payments/details`. It tracks enum membership and the descriptions Adyen supplies for individual codes. The reviewed spec lists 14 codes and supplies 13 descriptions, leaving `Success` without one. If the routes diverge, the report identifies the difference and marks the check incomplete. Run `python3 -B scripts/audit_adyen.py --json` to see the report. Refusal reasons are reviewed separately from Adyen’s refusal table.

The [weekly Braintree audit](https://github.com/pwngh/decline/actions/workflows/braintree-audit.yml) compares the Node SDK’s static transaction constants for `status` and `gatewayRejectionReason`. The [reviewed Node source](https://github.com/braintree/braintree_node/blob/5a28ddb21445e36e4b5dc5bae8d6115a23553d37/lib/braintree/transaction.js#L88-L145) lists 13 statuses and nine gateway rejection reasons. Each coverage count refers to the corresponding SDK list. The gateway can return values outside these lists, and other SDKs maintain their own constants. The catalog maps one such value, `excessive_retry`, so its count for `gatewayRejectionReason` is ten. Run `python3 -B scripts/audit_braintree.py --json` or pass `--revision <commit>` to replay a Node SDK revision. An unfamiliar declaration or an unavailable source produces an incomplete report.

The weekly Authorize.net audit observes the publisher’s unversioned response-code download. It compares identifiers and the exact decoded strings in `text`, `description`, `integration_suggestions` and `other_suggestions`. A missing description differs from an empty one. Row order and JSON property order have no effect. Each added, removed or changed identifier lists the catalog’s existing API profile and field assignments. A feed entry alone supplies no evidence that a code appears in a particular response field. [Weekly Authorize.net audit](https://github.com/pwngh/decline/actions/workflows/authorizenet-audit.yml) · [Publisher directory](https://developer.authorize.net/api/reference/responseCodes.html)

The first successful observation starts a baseline. Later runs compare against the most recent saved observation on the default branch, including an earlier attempt of a rerun. A failed issue notification leaves that observation available for the next comparison. The `authorizenet-observation` artifact contains identifiers and hashes. The `authorizenet-report` artifact records coverage counts, changed property names and both observation digests when a comparison was possible. The workflow opens one review issue per pair of observation digests and checks both open and closed issues for duplicates. Use **Re-run failed jobs** to retry issue delivery.

Artifacts are retained for 90 days. A full workflow rerun can remove an earlier attempt’s artifacts. The audit keeps a second copy in the Actions cache under the exact run ID and file hashes. A rerun verifies the files against the original job’s recorded SHA-256 hashes and restores any missing artifacts. GitHub can evict the cache.

If a pre-cache baseline is lost, maintainers can dispatch `recover_legacy` as `missingRunId/substituteRunId/observationDigest`. Use independently verified evidence of the missing report’s `currentDigest`, the SHA-256 of its canonical field fingerprints. The substitute must be an earlier completed observation of this feed with identical content. The report and summary identify both runs and record the substitute’s observation date. If recovery is impossible, a fresh dispatch with `reset_baseline` records the gap and starts a new baseline.

To replay a comparison, download and unpack the previous run’s `authorizenet-observation` artifact and supply your saved copy of the publisher feed. Omit `--feed` to fetch the current download. Running without `--previous` creates an initial observation.

```sh
python3 -B scripts/observe_authorizenet.py --feed /path/to/responseCodes.json --previous previous/observation.json --observation observation.json > authorizenet-report.json
```

Authorize.net transaction reports expose AVS, card-code and CAVV checks separately. Mastercard reports omit a CAVV result or return null. Reserved CAVV values 5 and 6 have no decision. Live error 8 describes the submitted card; it does not establish the lifecycle of a saved credential.
