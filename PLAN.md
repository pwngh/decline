# First release

The first release covers Authorize.net, Nacha ACH returns, and ISO 8583 issuer responses. The next stage covers Stripe and NMI.

## Implemented slice

The HTTP API and three offline clients cover Authorize.net’s standard transaction statuses, PayPal consent, sourced detail codes and verification flags. See the [per-field inventory](docs/coverage.md). Approval identifies the gateway response. Settlement depends on the transaction type. A decline, error, or hold directs the merchant to the transaction details. The entries have dated citations. The [sandbox checks](scripts/check_authorizenet_sandbox.py) reproduce validation and authentication errors on account-free requests. Payment transaction sandbox cases are pending. [Authorize.net response fields](https://developer.authorize.net/api/reference/features/credit-card-tutorial.html#Response_Code)

The ACH lookup includes 70 US returns with exact identifiers and authorization-dispute guidance. Its source check can be reproduced from the [coverage notes](docs/coverage.md#nacha-ach).

The ISO 8583 slice covers the 37 assignments in the pinned 1987 ASCII field 39 profile. Its generator and wire tests are [reproducible](docs/iso8583.md).

The Stripe slice covers v1 error types, general error codes, and card and local payment decline codes. It has a [reproducible inventory](docs/coverage.md#stripe-decline-codes).

The NMI Direct Post profile covers transaction outcomes and separate address and card-code checks. See its [field inventory](docs/coverage.md#nmi-direct-post).

The AffiniPay / LawPay gateway profile covers [card, eCheck and recurring messages, charge states and verification results](docs/coverage.md#affinipay--lawpay).

The Square v2 profile covers the common [response error codes and categories](docs/coverage.md#square-v2-errors).

The [shared cases](test/lookup.json) cover exact field matching, unknown codes, leading zeros, and ambiguous input.

## Release sequence

1. **Define the contract.** Review the [entry schema](contracts/entry.schema.json) and specify decision inputs and outputs. Identify each code by processor, API, field, and exact string. Keep gateway status, issuer response, and network advice distinct. Write shared cases for leading zeros, ambiguous fields, held transactions, partial approvals, and unknown codes.

2. **Build the catalog.** Generate Authorize.net entries from its public feed. Use sources that permit reuse for ACH and issuer meanings. Give each entry a paraphrase, source URL, date checked, and short quote. Verify Visa, Mastercard, and Nacha rules by market and effective date. Record the sandbox, endpoint, and date for reproducible observations.

3. **Implement decisions.** Expose lookup, code lists, decisions, vocabulary, and version over HTTP. Accept only allowlisted codes and context. Process raw responses locally in the clients. Require sufficient context before recommending a retry. Use neutral English for customer messages.

4. **Verify and release.** Bundle one dataset across JavaScript, Python, and PHP. Run the shared cases against all three clients and the HTTP API. Require identical decisions. Unknown codes return HTTP 404 with the original code and `reason: "unknown"`. Invalid input returns 400 and omits sensitive values. Publish a pinnable data version and changelog. Schedule checks that flag changed source passages for review.

## Slice 8 · Braintree transaction inspection

A PHP 8.2 integration against `b4607d6` surfaced these cases. At `101274b`, Decline’s `braintree / node` profile still selects the transaction status first. Scope each change to the field and operation its source documents.

### 8A · Catalog evidence

- Verify `status = "unrecognized"` and `gatewayRejectionReason = "excessive_retry"` on the target wire profile. Both are PHP SDK constants and both currently look up as unknown. Record dated, field-specific evidence before mapping either. A network-specific retry rule needs its own citation. [PHP constants](https://github.com/braintree/braintree_php/blob/5b201c452ece50dc96c2125f76843a5a76ef6022/lib/Braintree/Transaction.php#L147-L189) · [Pinned Node enums](https://github.com/braintree/braintree_node/blob/5a28ddb21445e36e4b5dc5bae8d6115a23553d37/lib/braintree/transaction.js#L88-L129)
- Audit `achReturnCode` and `achRejectReason` on transaction lookups and ACH return webhooks. Map individually documented R-codes and verify the processor reject code `RJCT`. The pinned lookup fixture supplies descriptive text in `achRejectReason`. Keep that text out of code lookups and copied diagnostics. [SDK lookup fixture](https://github.com/braintree/braintree_node/blob/5a28ddb21445e36e4b5dc5bae8d6115a23553d37/test/integration/braintree/transaction_gateway_spec.js#L6958-L6967) · [PHP webhook fields](https://developer.paypal.com/braintree/docs/reference/response/transaction/php#ach-return-code) · [ACH returns and rejects](https://developer.paypal.com/braintree/articles/guides/payment-methods/ach#returns)
- For `gateway_rejected` with reason `avs` or `cvv`, compare the reason alone with a response carrying the individual check result. A merchant can configure rejection for an unsupported or missing check. Retain `inspect_response` unless a cited combination supports `reverify_card`. [AVS and CVV rules](https://developer.paypal.com/braintree/articles/guides/fraud-tools/basic/avs-cvv-rules)

### 8B · Optional wire fields

Declare empty-string and null handling in [the operation manifest](clients/operations.json) for `avsErrorResponseCode`, `avsPostalCodeResponseCode`, `avsStreetAddressResponseCode`, `cvvResponseCode` and `merchantAdviceCode`. For each field, missing, `""` and `null` must produce no signal. Preserve populated codes and report malformed values.

### 8C · Choose the detail for the failed stage

| Transaction status | Candidate primary field | Acceptance case |
| --- | --- | --- |
| `processor_declined` | `processorResponseCode` | `2001` supplies the cause. Merchant advice `03` and `21` remain separate. |
| `gateway_rejected` | `gatewayRejectionReason` | `cvv`, `fraud` or `duplicate` explains the rejection even with an approved processor response or an AVS/CVV signal. |
| `settlement_declined` | `processorSettlementResponseCode` | `4001` explains the settlement failure even when authorization succeeded. |

Promote a mapped, stage-consistent detail. Fall back to the status when the detail is missing, unknown, malformed or contradictory. Preserve signal order and independent merchant advice (`01`, `02`, `03`, `21`). [Transaction statuses](https://developer.paypal.com/braintree/docs/reference/general/statuses)

For the integration’s `type = "credit"`, `status = "processor_declined"`, `processorResponseCode = "1005"` fixture, assert that `status` stays primary and `1005` carries `payment_pending / check_status_first` as a separate signal. Braintree documents that `1005` means authorization was declined **and the refund was submitted for settlement**. Verify settlement before issuing another refund. [Authorization response 1005](https://developer.paypal.com/braintree/docs/reference/general/processor-responses/authorization-responses/)

Put every new 8B/8C case in [shared conformance](test/conformance.py). Deep-compare the full expected result through JS, Python, PHP and self-hosted HTTP.

**4B fixture follow-up.** The [published vectors](docs/merchant-test-vectors.json) already include `2001` + `21` without a status and the range member `2555`. At the next export, include the status-bearing cases above and exercise exact `2108`, range first/interior/last `2109`/`2500`/`2999`, and exact `3000`. Assert the original digits and range metadata on the three range hits.

## Slices 7B and 8 · Plaid and Dwolla ACH integration

A Python 3.11+ integration reported these cases against `6bb8c8e`. The catalog counts and lookup behavior also reproduce at `44c73c4`.

### 8A · Provider coverage

- **Plaid.** The eight `authError` entries omit `INVALID_ACCESS_TOKEN`. Verify a dated, field-specific citation for the top-level `error_code`. Plaid classifies this as `INVALID_INPUT`. Keep it distinct from the Item login error that sends a customer back to Link. [Plaid invalid-input errors](https://plaid.com/docs/errors/invalid-input/#invalid_access_token)
- **Dwolla.** Its seven event topics omit `customer_transfer_cancelled` and `customer_bank_transfer_cancelled`. Scope these documented cancellations as lifecycle events while preserving the existing `ach-failure-events` profile and the separate transfer `status = "cancelled"` lookup. [Dwolla webhook events](https://developers.dwolla.com/docs/webhook-events)
- **ACH returns.** Dwolla documents 25 codes on the linked failure resource. All 25 agree with Nacha on `reason`, `baseAction`, `cardStatus`, `audience` and `errorKind`. Keep the other 45 in the Nacha profile. If the host independently identifies an ACH return, show a second lookup against `nacha / ach / returnCode` with its own sources. Test `R18`, `R24`, `R80` and `R85` as unknown in Dwolla and known in Nacha. [Dwolla return codes](https://developers.dwolla.com/docs/transfer-failures#list-of-possible-return-codes-descriptions-and-actions) · [Existing coverage guidance](docs/coverage.md#dwolla-ach-transfers)

### 8B · Bind the documented response shapes

Declare each shape in [the operation manifest](clients/operations.json) and exercise it in [shared conformance](test/conformance.py). Cover existing top-level Plaid errors with both an explicit and an omitted operation.

| Input | Field and acceptance case |
| --- | --- |
| Plaid `/auth/get` API error | Read top-level `error_code`. |
| Plaid `/item/get` response | Read `item.error.error_code` when populated. A null Item error yields no error signal. |
| Plaid Item webhook | Read `error.error_code` for `webhook_type = ITEM` and `webhook_code = ERROR`. Exercise `ITEM_LOGIN_REQUIRED` and an unknown code. |
| Plaid Auth webhook | Require `webhook_type = AUTH` for `AUTOMATICALLY_VERIFIED`, `VERIFICATION_EXPIRED`, `DEFAULT_UPDATE` and `SMS_MICRODEPOSITS_VERIFICATION`. Exercise an unrelated webhook with the same code. |
| Dwolla event or failure resource | Read cancellation from the event's `topic`. Read an ACH return from the failure resource's top-level `code`. |

Plaid documents a populated Item error on `/item/get`. Use that endpoint for the nested-error fixture. [Plaid Items and Item webhooks](https://plaid.com/docs/api/items/) · [Plaid Auth webhooks](https://plaid.com/docs/api/products/auth/#webhooks)

### 8C · Keep each signal tied to its stage

For SMS microdeposits, assert both `status = MANUALLY_VERIFIED` and `status = VERIFICATION_FAILED`. Missing or unknown status leaves verification unresolved. `DEFAULT_UPDATE` concerns changes to Auth data. Test that neither account verification nor a data update implies the transfer settled. A Dwolla cancellation establishes cancellation only. The explicit Nacha fallback must preserve Dwolla's unknown result and identify Nacha as the source of the second result. [Plaid SMS verification](https://plaid.com/docs/api/products/auth/#sms_microdeposits_verification)

### 8D · Python catalog reads and runtime parity

Three valid lookups and three independent inspections read the 2,464,923-byte catalog six times and parsed it once. Cache the loaded snapshot per catalog path. Require one cold read and zero full-catalog reads on unchanged warm lookups and inspections. Keep one snapshot per inspection. After an in-place edit or a same-size, same-mtime atomic replacement, the next call must see the new catalog. Mutating a returned row must leave later results intact. Run the 8B and 8C result fixtures across JS, Python, PHP and self-hosted HTTP. [Existing refresh and isolation test](test/conformance.py)

### 7B · Installed Python interface

Document `decline.nacha.return_entry({"returnCode": "R01"})` and the supported 94-character type-99 addenda record. A bare `"R01"` returns `invalid_input` from this helper. Use exact-field `lookup` for an extracted code. A string annotation also covers fixed-width text, so exercise record validity at runtime.

Check the wheel's `py.typed` marker, generated `TypedDict` and `Literal` types, and result narrowing under strict mypy and Pyright. Use `from decline import decline, lookup, inspect, customer_text` and call `decline.plaid.auth_error`, `decline.dwolla.failure` and `decline.nacha.return_entry` through the imported namespace. Include these cases in the [7B types work](https://github.com/pwngh/decline/pull/100).
