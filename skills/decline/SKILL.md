---
name: decline
description: Diagnose payment declines, holds, gateway responses and ACH returns. Set up Decline MCP in Codex or Claude Code.
---

# Decline

Use Decline MCP directly. For setup requests, follow [registration](references/registration.md). If the tools are unavailable during diagnosis, say so and stop.

- **Code.** Call `lookup` with `processor`, `field` and exact string `code`. Keep leading zeros. If a field is invalid or ambiguous, use the returned `choices` to check the API and field names. Ask which field produced the code if multiple choices fit.
- **Response.** Call `inspect` once with `processor`, `response` and any required `operation`. Keep relevant nesting and wire format. Omit unrelated payment data. If `operation_required`, pick from the returned choices or ask.
- **Batch.** Call `inspect_batch` with `{"items": [...]}` for multiple independent inspection requests. Keep each batch within 1,000 items and the complete JSON-RPC request within 65,536 UTF-8 bytes. Split batches that exceed either limit. Match each result or input error to the same position. The SDKs expose `inspectBatch` (JavaScript/PHP) and `inspect_many` (Python). Send the array directly to `POST /v1/inspect/batch`.
- **Detection.** Call `detect_and_inspect` with `{"response": {...}}` when the operation is unknown. Use `detectedOperation` on a match. On `ambiguous_operation`, use the returned candidates to ask which operation produced the response. On `unrecognized_operation`, ask for the processor and operation. The SDKs expose `detectAndInspect` (JavaScript/PHP) and `detect_and_inspect` (Python). Send the parsed object directly to `POST /v1/inspect/detect`.
- **Result.** Report the matched `reason` and `baseAction` from a lookup or the inspection’s `primary`. If `primary` is null, leave the outcome open. Cite the returned `sources`. An unmapped value returns `unknown` without the submitted code. Identify the signal by field and index. Do not guess or repeat a private value.
- **Before suggesting any next step**, check every `signals[].result.baseAction`, including secondary signals and reports with no primary. State each `stop` or `stop_recurring` with its scope and evidence. For Braintree processor response `2001` and merchant advice `21`, tell the merchant to contact the customer **and stop the affected recurring payment**. A soft decline or absence of a stop never grants permission to retry.

The v2 [catalog](https://github.com/pwngh/decline/blob/main/data/catalog.json) groups exact entries and ranges in `entriesByScope` by `processor|api|field`. Each `sourceIds` index resolves into the top-level `sources` array. Lookup and inspection return hydrated citations. The [Examples guide](https://github.com/pwngh/decline/blob/main/examples/README.md) lists 23 standalone files.
