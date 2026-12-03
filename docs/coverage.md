# Catalog coverage

Every key combines a processor, API, field and exact code. The local [coverage endpoint](http://127.0.0.1:3000/v1/processors) reports counts by field. A lookup that misses returns the original valid code and `reason: "unknown"`.

## Authorize.net JSON

| Response field | Published entries |
| --- | ---: |
| `messages.resultCode` | 2 |
| `messages.message[].code` | 34 |
| `transactionResponse.responseCode` | 5 |
| `transactionResponse.messages[].code` | 3 |
| `transactionResponse.errors[].errorCode` | 10 |
| `transactionResponse.avsResultCode` | 13 |
| `transactionResponse.cvvResultCode` | 5 |
| `transactionResponse.cavvResultCode` | 10 |

Codes 1–4 cover standard transaction statuses. Status 5 describes pending consent in the Authorize.net PayPal flow. The address, card-code and cardholder-authentication fields describe individual checks. CAVV values `5` and `6` are reserved and return unknown. Each entry links to evidence for its particular field. [Standard transaction statuses](https://developer.authorize.net/api/reference/features/credit-card-tutorial.html#Response_Code) · [Source notices](../THIRD_PARTY_NOTICES.md)

The publisher’s detail feed contained 479 distinct identifiers when checked on December 3, 2026. The catalog maps 47 of them across the detail fields. Of the remainder, 431 await independent field-level evidence or a source with redistribution permission, and one is a development placeholder. Envelope, status and verification flags are counted separately. [Publisher’s code search and feed](https://developer.authorize.net/api/reference/responseCodes.html) · [Publisher’s site terms](https://www.authorize.net/about-us/terms.html)

To reproduce the comparison using a local copy of the feed, run `python3 scripts/audit_authorizenet.py /path/to/responseCodes.json`. Add `--missing` to list the identifiers for further review.

An empty authentication-test request returned `messages.resultCode=Error` and `messages.message[].code=E00003` in the Authorize.net sandbox on December 3, 2026. Reproduce both with `python3 scripts/check_authorizenet_sandbox.py`. This check requires no account and creates no transaction.
