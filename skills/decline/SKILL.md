---
name: decline
description: Diagnose payment declines, holds, gateway responses and ACH returns with Decline MCP.
---

# Decline

Use the Decline MCP tools directly. If unavailable, say so and stop.

- **Code.** Call `lookup` with `processor`, `field` and exact string `code`. Keep leading zeros. Add `api` if the profile is ambiguous.
- **Response.** Call `inspect` once with `processor`, `response` and any required `operation`. Keep relevant nesting and wire format. Omit unrelated payment data. If `operation_required`, pick from the returned choices or ask.
- **Result.** Report `reason` and `baseAction` from the lookup or `primary`. If `primary` is null, leave the outcome and its next step open. Keep advice tied to its signal and `unknown` tied to its source. Cite returned `sources`.
