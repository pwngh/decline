---
name: decline
description: Decode payment gateway codes and responses.
---

## Decline MCP

- **Code.** Call `lookup` with processor, field and exact string. Keep leading zeros. Add `api` if ambiguous. Keep unknowns with their source.
- **Response.** Call `inspect` with processor, response and any required `operation`. A null `primary` means the outcome is unresolved.

Report the returned reason and `baseAction` when present. For an unknown code or unresolved inspection, say so and leave the next step open. Read `signals` for separate merchant advice.
