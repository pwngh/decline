---
name: decline
description: Diagnose payment declines, holds, gateway responses and ACH returns. Set up Decline MCP in Codex, Claude Code, Cursor or Claude Desktop.
---

# Decline

Use Decline MCP directly. For setup requests, follow the [registration guide](references/registration.md). If the tools are unavailable during diagnosis, say so and stop.

Send only the fields needed for diagnosis. Never send an entire SDK object. Omit credentials, card numbers, customer details and unrelated payment data.

## Look up one code

Call `lookup` with the exact field and a string code. Keep leading zeros. If a field is invalid or ambiguous, check the returned `choices` for the API and field. Ask which field produced the code if several choices fit.

```json
{
  "processor": "stripe",
  "api": "v1",
  "field": "error.decline_code",
  "code": "insufficient_funds"
}
```

## Decide on a response

Call `decide` for the response. If the user adds evidence about the same attempt, send the relevant fields together. Preserve the response structure and wire format. For `operation_required`, choose from the returned operations or ask which call produced the response.

```json
{
  "processor": "braintree",
  "operation": "transaction",
  "response": {
    "processorResponseCode": "2001",
    "merchantAdviceCode": "21"
  }
}
```

**State every item in `stops` before recommending a next step**, even when `primaryDecision` is null. Each `signalIndex` points into `report.signals`. Use that signal’s field and sources for the scope and evidence. Here `2001` says to contact the customer and `21` says to **stop the affected recurring payment**. A soft decline or an empty `stops` never grants permission to retry.

Check `cardStatus` and `pause_customer_transfers` in each `report.signals[].result`. Retiring a credential and pausing customer transfers carry separate instructions. A stop applies only to the payment or agreement it covers. Do not cancel a subscription based on an unlinked code.

Report the `reason` and `action` from `primaryDecision`, or the `reason` and `baseAction` from a lookup. Cite the returned `sources` for each recommendation and check `dataVersion`. If `primaryDecision` is null, leave the outcome open. MCP omits the submitted code on an unknown result. Identify that signal by field and index. Never guess or repeat a private value.

Servers before `0.74.0` have no `decide`. Call `inspect` with the same input and read every `signals[].result.baseAction`, even when `primary` is null.

Check the installed catalog before diagnosing advice. From `0.74.0`, include Stripe’s `error.advice_code` with the card error, and keep Checkout.com’s `approved` and `status` with both `processing` advice fields. The published `0.73.0` server cannot interpret these fields. Review missing advice against the provider’s guidance before acting.

## Identify an unknown operation

Call `detect_and_inspect` with the parsed response.

```json
{
  "response": {
    "transactionResponse": { "responseCode": "4", "avsResultCode": "N" }
  }
}
```

Use `detectedOperation` on a match. Here Authorize.net reports a hold (`4`). Check transaction status first. The AVS mismatch (`N`) is secondary and does not turn the hold into a decline. For `ambiguous_operation`, ask which candidate produced the response. For `unrecognized_operation`, ask for the processor and operation.

The offline clients expose `detectAndInspect` (JavaScript and PHP) and `detect_and_inspect` (Python). Send the parsed object directly to `POST /v1/inspect/detect`.

## Inspect independent responses

Call `inspect_batch`. Match each result or input error to its position in `items`. Read every `signals[].result.baseAction` in each result.

```json
{
  "items": [
    {
      "processor": "nacha",
      "operation": "returnEntry",
      "response": { "returnCode": "R10" }
    },
    {
      "processor": "nacha",
      "operation": "returnEntry",
      "response": { "returnCode": "R11" }
    }
  ]
}
```

Split batches above 1,000 items. Each complete JSON-RPC request must fit on one line of at most 65,536 UTF-8 bytes, excluding the final LF. Split smaller batches too if the request exceeds this limit.

The offline clients expose `inspectBatch` (JavaScript and PHP) and `inspect_many` (Python). Send the array directly to `POST /v1/inspect/batch`.

## References

The v2 [catalog](https://github.com/pwngh/decline/blob/main/data/catalog.json) groups exact entries and ranges in `entriesByScope` by `processor|api|field`. Each `sourceIds` index resolves into the top-level `sources` array. Lookup and inspection return hydrated citations. The [examples guide](https://github.com/pwngh/decline/blob/main/examples/README.md) lists 23 standalone files.
