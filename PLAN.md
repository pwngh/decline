# First release

The first release covers Authorize.net, Nacha ACH returns, and ISO 8583 issuer responses. The next stage covers Stripe and NMI.

## Implemented slice

The page, HTTP API, and three offline clients cover Authorize.net’s standard transaction statuses, PayPal consent, sourced detail codes and verification flags. See the [per-field inventory](docs/coverage.md). Approval identifies the gateway response. Settlement depends on the transaction type. A decline, error, or hold directs the merchant to the transaction details. The entries have dated citations. The [sandbox checks](scripts/check_authorizenet_sandbox.py) reproduce validation and authentication errors on account-free requests. Payment transaction sandbox cases are pending. [Authorize.net response fields](https://developer.authorize.net/api/reference/features/credit-card-tutorial.html#Response_Code)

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

3. **Implement decisions.** Expose lookup, code lists, decisions, vocabulary, and version over HTTP. Accept only allowlisted codes and context. Keep raw-response adapters and browser lookups local. Require sufficient context before recommending a retry. Use neutral English for customer messages.

4. **Verify and release.** Bundle one dataset across JavaScript, Python, and PHP. Run the shared cases against all three clients, the API, and the page. Require identical decisions. Unknown codes return HTTP 404 with the original code and `reason: "unknown"`. Invalid input returns 400 and omits sensitive values. Publish a pinnable data version and changelog. Schedule checks that flag changed source passages for review.
