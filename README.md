# <img src="https://raw.githubusercontent.com/pwngh/decline/main/docs/wordmark.png" width="280" alt="decline">

**Tell a hold from a decline.** Look up payment responses from 20+ processors, acquirers, and banking standards. Get the reason, a suggested next step, and dated sources. It runs locally as a JavaScript, Python, or PHP library, a command, an HTTP API, or an MCP server.

## Inspect a gateway response

Braintree declined a recurring payment. The processor code explains this attempt. The merchant advice tells you what to do with the recurring payment it covers.

```js
import { decline } from "@pwngh/decline";

const result = decline.decide({
  processor: "braintree",
  response: {
    processorResponseCode: "2001",
    merchantAdviceCode: "21",
  },
});

if ("error" in result) {
  console.error("Decision failed", result.error);
} else {
  const primary = result.primaryDecision;

  if (primary && "action" in primary) {
    console.log(primary.reason, primary.action);
  }

  for (const stop of result.stops) {
    console.log(stop.action);
  }
}
```

Code `2001` returns `insufficient_funds` and `contact_customer`. Advice `21` adds `stop_recurring` for the affected agreement. Check `stops` even if the primary outcome is unresolved. An empty list never authorizes a retry.

## Quick start

Read Authorize.net transaction status `"4"` in each client.

### JavaScript

```js
import { decline } from "@pwngh/decline";

const payment = decline.authorizeNet.status({ code: "4" });

if ("error" in payment) {
  console.error("Lookup failed", payment.error);
} else if ("baseAction" in payment) {
  console.log(payment.reason, payment.baseAction);
} else {
  console.log("Unknown status");
}
```

### Python

```python
from decline import decline

payment = decline.authorize_net.status({"code": "4"})

if "error" in payment:
    print("Lookup failed")
elif "baseAction" in payment:
    print(payment["reason"], payment["baseAction"])
else:
    print("Unknown status")
```

### PHP

```php
<?php

use function Decline\decline;

require_once __DIR__ . '/vendor/autoload.php';

$payment = decline()->authorizeNet->status(['code' => '4']);

if (isset($payment['error'])) {
    echo "Lookup failed\n";
} elseif (isset($payment['baseAction'])) {
    echo "{$payment['reason']} {$payment['baseAction']}\n";
} else {
    echo "Unknown status\n";
}
```

All three print `held_for_review check_status_first`. Use the exact code the gateway sent. `"04"` is unknown and numeric `4` is invalid. Pass a whole response body to `decide` or to the [provider’s transaction helper](https://github.com/pwngh/decline/blob/main/docs/javascript.md).

## Install

The packages include [TypeScript, Python and PHPStan types](https://github.com/pwngh/decline/blob/main/docs/javascript.md#type-checking).

| Client | Install |
| --- | --- |
| JavaScript | `npm install @pwngh/decline` |
| Python | `python -m pip install decline` |
| PHP | `composer require pwngh/decline` |

Projects that import `"decline"` can keep that name with `npm install decline@npm:@pwngh/decline`.

### Install from a local checkout

Run the commands for your language in your app directory. They need no network access.

```sh
# JavaScript
npm install --offline --install-links /path/to/decline

# Python
python -m pip install --no-index /path/to/decline

# PHP
composer config repositories.decline path /path/to/decline
COMPOSER_DISABLE_NETWORK=1 COMPOSER_MIRROR_PATH_REPOS=1 composer require 'pwngh/decline:@dev'
```

## Look up an exact field

Use `lookup` for a field and code, or [`decide` for a cited next step](https://pwngh.github.io/decline/usage.html#offline-decide).

```js
import { lookup } from "@pwngh/decline";

const payment = lookup({
  processor: "stripe",
  api: "v1",
  field: "error.decline_code",
  code: "insufficient_funds",
});

if ("error" in payment) {
  console.error("Lookup failed", payment.error);
} else if ("baseAction" in payment) {
  console.log(payment.reason, payment.baseAction);
} else {
  console.log("Unknown code");
}
```

For the official Node SDKs, [six recipes](https://pwngh.github.io/decline/usage.html#sdk-replies) show which part of each reply to inspect, including Stripe card errors and PayPal orders.

## Command line

Pipe a gateway response to `decide`.

```sh
npx @pwngh/decline decide --processor braintree <<'JSON'
{
  "processorResponseCode": "2001",
  "merchantAdviceCode": "21"
}
JSON
```

The JSON result starts with `primaryDecision` and `stops`. The full inspection follows as `report`. The [command reference](https://github.com/pwngh/decline/blob/main/docs/javascript.md#terminal) covers `--operation`, `--ndjson`, `lookup`, `inspect` and exit codes.

## MCP

Connect [Codex, Claude Code, Cursor or Claude Desktop](https://pwngh.github.io/decline/usage.html#mcp) to the local server.

```sh
npx -y @pwngh/decline@0.74.0 --mcp
```

The `decide` tool takes a `processor` and its `response`, plus an `operation` for a processor with several. The optional [Decline skill](https://github.com/pwngh/decline/blob/main/skills/decline/SKILL.md) guides the agent through each signal.

## Local HTTP API

Start the API from a checkout with Node 22.12+.

```sh
npm start
```

Look up a code by its exact field.

```sh
curl http://127.0.0.1:3000/v1/authorize.net/json/transactionResponse.responseCode/4
```

Send a whole response to `POST /v1/decide`.

```sh
curl --json @- http://127.0.0.1:3000/v1/decide <<'JSON'
{
  "processor": "braintree",
  "response": {
    "processorResponseCode": "2001",
    "merchantAdviceCode": "21"
  }
}
JSON
```

A lookup returns `200` for a match, `404` for an unknown code, and `400` for invalid input. A decision on a whole response returns `200` even when a field is unmapped. HTTP, CLI and MCP results omit unmapped code values. Keep sensitive input out of URLs because access logs can record them.

## Coverage

| Coverage | Processors and standards |
| --- | --- |
| Card gateways | Authorize.net, NMI, USAePay, AffiniPay / LawPay, Stax |
| Payment platforms | Stripe, Square, PayPal, Braintree, Checkout.com |
| Acquirers | Adyen, Worldpay, Fiserv, Elavon, J.P. Morgan, Nuvei |
| Merchant services | Clover, Heartland, QuickBooks Payments |
| Bank payments | Dwolla, Plaid, Nacha ACH |
| Issuer responses | [ISO 8583 field 39](https://github.com/pwngh/decline/blob/main/docs/iso8583.md), Visa response codes |

See the [field reference](https://github.com/pwngh/decline/blob/main/docs/coverage.md) for supported operations. Check your integration with the [merchant fixtures](https://pwngh.github.io/decline/usage.html#merchant-test-vectors) or [test your own retry and fulfillment rules](https://github.com/pwngh/decline/tree/main/examples/safety) against 11 offline scenarios. Found a missing code? [Open an issue](https://github.com/pwngh/decline/issues/new) with the processor, response field, code, and a public source.

The published packages bundle catalog 0.74.0. Check `dataVersion` before relying on newer fields.

## How it stays accurate

Every entry cites the public source it was read from, with the date and the quoted text. A [weekly audit](https://github.com/pwngh/decline/actions/workflows/source-audit.yml) checks provider data against live pages and pinned references. A [separate audit](https://github.com/pwngh/decline/actions/workflows/citation-audit.yml) checks quotes and links on supported pages.

## What it does not do

- It calls no gateway. The clients read the catalog on your machine and make no network requests.
- The next step is a suggestion drawn from the published meaning of the code. It knows nothing about your account, your customer or your agreement with the provider.
- It is not affiliated with or endorsed by the providers it describes. Their names identify the codes they publish.
