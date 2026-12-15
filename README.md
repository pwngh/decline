# <img src="https://raw.githubusercontent.com/pwngh/decline/main/docs/wordmark.png" width="280" alt="decline">

**Tell a hold from a decline.** Look up payment responses from 20+ processors, acquirers, and banking standards. Get the reason, a suggested next step, and dated sources. Use it offline in JavaScript, Python, or PHP, or run the HTTP API yourself.

## Inspect a gateway response

Braintree declined a recurring payment. The processor code explains this attempt. The merchant advice tells you what to do with the recurring payment it covers.

```js
import { decline } from "@pwngh/decline";

const { primary, signals } = decline.inspect({
  processor: "braintree",
  response: { processorResponseCode: "2001", merchantAdviceCode: "21" }
});

primary?.reason;     // "insufficient_funds"
primary?.baseAction; // "contact_customer"
const advice = signals.find(s => s.field === "merchantAdviceCode");
advice?.result.baseAction; // "stop_recurring"
```

Here, `primary.audience` is `"merchant"` and `primary.cardStatus` is `"unknown"`. Contact the customer and stop the affected recurring payment. The response gives no instruction to retire the card.

## Quick start

Authorize.net returned transaction status `"4"`. Here’s how to read it in each client.

### JavaScript

```js
import { decline } from "@pwngh/decline";

const payment = decline.authorizeNet.status({ code: "4" });
payment.reason;     // "held_for_review"
payment.baseAction; // "check_status_first"
```

### Python

```python
from decline import decline

payment = decline.authorize_net.status({"code": "4"})
payment["reason"]      # "held_for_review"
payment["baseAction"]  # "check_status_first"
```

### PHP

```php
<?php
require_once __DIR__ . '/vendor/autoload.php' ;

$payment = \Decline\decline()->authorizeNet->status(['code' => '4']) ;
$payment['reason'] ;     // 'held_for_review'
$payment['baseAction'] ; // 'check_status_first'
```

Use the exact code the gateway sent. `"04"` is unknown and numeric `4` is invalid. If you have the whole response body, pass it to the [provider’s transaction helper](https://github.com/pwngh/decline/blob/main/docs/javascript.md).

## Install

The packages include [TypeScript, Python and PHPStan types](https://github.com/pwngh/decline/blob/main/docs/javascript.md#type-checking).

| Client | Install from GitHub |
| --- | --- |
| JavaScript | `npm install github:pwngh/decline` |
| Python | `python -m pip install git+https://github.com/pwngh/decline.git` |
| PHP | `composer config repositories.decline '{"type":"vcs","url":"https://github.com/pwngh/decline.git","no-api":true}'`, then `composer require --prefer-dist pwngh/decline:dev-main` |

### Install from a local checkout

For an offline install, run the commands for your language in your app directory. Replace `/path/to/decline` with the downloaded checkout. For PHP, start in a project with a `composer.json`.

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

lookup({
  processor: "stripe", api: "v1",
  field: "error.decline_code", code: "insufficient_funds"
});
```

The npm package also includes an [offline command for JSON and NDJSON input](https://github.com/pwngh/decline/blob/main/docs/javascript.md#terminal).

Agents can use the [Decline skill](https://github.com/pwngh/decline/blob/main/skills/decline/SKILL.md) with the [local MCP server](https://pwngh.github.io/decline/usage.html#mcp).

## Local HTTP API

From the checkout root, start the API with Node 22.12+.

```sh
npm start
```

In another terminal, look up a code by its exact field.

```sh
curl http://127.0.0.1:3000/v1/authorize.net/json/transactionResponse.responseCode/4
```

The API returns `200` for a match, `404` for an unknown code, and `400` for invalid input. HTTP, CLI and MCP results omit unmapped code values. Keep sensitive input out of URLs because access logs can record them.

## Coverage

| Coverage | Processors and standards |
| --- | --- |
| Card gateways | Authorize.net, NMI, USAePay, AffiniPay / LawPay, Stax |
| Payment platforms | Stripe, Square, PayPal, Braintree, Checkout.com |
| Acquirers | Adyen, Worldpay, Fiserv, Elavon, J.P. Morgan, Nuvei |
| Merchant services | Clover, Heartland, QuickBooks Payments |
| Bank payments | Dwolla, Plaid, Nacha ACH |
| Issuer responses | [ISO 8583 field 39](https://github.com/pwngh/decline/blob/main/docs/iso8583.md), Visa response codes |

See the [field reference](https://github.com/pwngh/decline/blob/main/docs/coverage.md) for supported operations. Test your integration with the [merchant fixtures](https://pwngh.github.io/decline/usage.html#merchant-test-vectors). Found a missing code? [Open an issue](https://github.com/pwngh/decline/issues/new) with the processor, response field, code, and a public source.

The 0.73.0 client packages bundle catalog 0.73.0. The JavaScript package name is `@pwngh/decline`. Existing projects importing `"decline"` can install the Git repository under that alias with `npm install decline@github:pwngh/decline`.

## How it stays accurate

Every entry cites the public source it was read from, with the date and the quoted text. A [weekly audit](https://github.com/pwngh/decline/actions/workflows/source-audit.yml) reads each provider’s pages again and flags any that changed.

## What it does not do

- It calls no gateway. The clients read the catalog on your machine and make no network requests.
- The next step is a suggestion drawn from the published meaning of the code. It knows nothing about your account, your customer or your agreement with the provider.
- It is not affiliated with or endorsed by the providers it describes. Their names identify the codes they publish.
