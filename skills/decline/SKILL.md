---
name: decline
description: Diagnose payment declines, holds, gateway responses and ACH returns. Set up Decline MCP in Codex or Claude Code.
---

# Decline

Use Decline MCP directly. For setup requests, follow [registration](references/registration.md). If the tools are unavailable during diagnosis, say so and stop.

- **Code.** Call `lookup` with `processor`, `field` and exact string `code`. Keep leading zeros. Add `api` if the profile is ambiguous.
- **Response.** Call `inspect` once with `processor`, `response` and any required `operation`. Keep relevant nesting and wire format. Omit unrelated payment data. If `operation_required`, pick from the returned choices or ask.
- **Batch.** Call `inspect_batch` with `{"items": [...]}` for multiple independent inspection requests. Match each result or input error to the same position. The SDKs expose `inspectBatch` (JavaScript/PHP) and `inspect_many` (Python). Send the array directly to `POST /v1/inspect/batch`.
- **Detection.** Call `detect_and_inspect` with `{"response": {...}}` when the operation is unknown. Use `detectedOperation` on a match. On `ambiguous_operation`, use the returned candidates to ask which operation produced the response. On `unrecognized_operation`, ask for the processor and operation. The SDKs expose `detectAndInspect` (JavaScript/PHP) and `detect_and_inspect` (Python). Send the parsed object directly to `POST /v1/inspect/detect`.
- **Result.** Report `reason` and `baseAction` from the lookup or `primary`. If `primary` is null, leave the outcome and its next step open. Keep advice tied to its signal and `unknown` tied to its source. Cite returned `sources`.


The v2 [catalog](https://github.com/pwngh/decline/blob/main/data/catalog.json) groups exact entries and ranges in `entriesByScope` by `processor|api|field`. Each `sourceIds` index resolves into the top-level `sources` array. Lookup and inspection return hydrated citations. The [Examples guide](https://github.com/pwngh/decline/blob/main/examples/README.md) lists 23 standalone files.
