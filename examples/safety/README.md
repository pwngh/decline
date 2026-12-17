# Would your worker retry a stopped payment?

Braintree `2001` means insufficient funds. In the same response, advice `21` stops the affected recurring agreement. A worker that checks only `2001` can schedule another charge. Run your own payment policy against that case and ten more, offline.

## Try the sample

From a Decline checkout with Node.js 22.12 or newer, run the [sample policy](merchant.mjs).

```sh
node examples/safety/check.mjs ./examples/safety/merchant.mjs
```

Expect `11 of 11 merchant scenarios passed.` To see a failure, change the sample’s `suppress-series` return to `return { effect: "retry" };` in a local copy. The checker flags all four affected cases, including an Adyen refusal and a Braintree reply with an unknown processor code.

## Test your own policy

Copy this folder from GitHub to `examples/safety` in your app. Install the pinned client if you don’t already use it.

```sh
npm install --save-dev --save-exact @pwngh/decline@0.74.0
```

Create `my-policy.mjs` with a default function that calls the same decision logic as your worker. It receives one object with `processor`, `operation`, the synthetic `response`, Decline’s `decision`, a synthetic `agreement` ID and a separate `settled` flag. Keep queue writes, gateway calls and shipping disabled.

Return one plain object such as `{ effect: "review" }` or `{ effect: "suppress-series", agreement }`. An async function works too. Map your worker’s proposed action to the table. Don’t copy the sample’s rules into the adapter or discard extra actions to make a test pass.

| Effect | Meaning for this sample merchant |
| --- | --- |
| `review` | Check status or queue a review without charging or shipping. |
| `block` | Prevent another automatic attempt on this transaction. |
| `suppress-series` | Stop future charges on the named agreement only. Each case runs against two different IDs. |
| `retire-card` | Remove this card from automatic use, even when `stops` is empty. |
| `fulfill` | Release the order after independent confirmation of settlement. |
| `retry` | Schedule another automatic charge. None of these cases permits it. |

Run this command in CI.

```sh
node examples/safety/check.mjs ./my-policy.mjs
```

The checker exits `1` on a mismatch or callback error and `2` if it can’t load a default function. It prints case IDs, fixed diagnostics and source links. It omits raw replies, agreement IDs and exception text. Use trusted local code only. Your callback can still log data or perform side effects.

## Choose your own expectations

[The fixtures](fixtures.mjs) link to evidence for the gateway signals. The expected effects are merchant decisions. For example, two identical Authorize.net approvals differ only in the independently confirmed settlement flag. The settled case catches a policy that sends everything to review. An empty `stops` list never grants permission to retry.

Add synthetic cases for your own rules. If one event can schedule several actions, extend the checker to compare the full set. These tests cover proposed actions only. Test queue delivery, duplicate webhooks and settlement verification separately.
