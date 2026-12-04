# <img src="docs/wordmark.png" width="280" alt="decline">

**Tell a hold from a decline.** Look up payment responses from 20+ processors, acquirers, and banking standards. Get the reason, a suggested next step, and dated sources. Use it offline in JavaScript, Python, or PHP, or run the HTTP API yourself.

## Quick start

Authorize.net returned transaction status `"4"`. Here’s how to read it in each client.

### JavaScript

```js
import { decline } from "decline";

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

Use the exact code the gateway sent. `"04"` is unknown and numeric `4` is invalid. If you have the whole response body, pass it to the [provider’s transaction helper](docs/javascript.md).

## Install

| Client | Install from GitHub |
| --- | --- |
| JavaScript | `npm install github:pwngh/decline` |
| Python | `python -m pip install git+https://github.com/pwngh/decline.git` |
| PHP | [Register the repository with Composer](docs/javascript.md#php), then `composer require pwngh/decline:dev-main` |

## Look up an exact field

All three clients also export a generic `lookup`.

```js
import { lookup } from "decline";

lookup({
  processor: "stripe", api: "v1",
  field: "error.decline_code", code: "insufficient_funds"
});
```

## Local HTTP API

From a clone, run `npm start` with Node 22.12+, then look up a code by its exact field.

```sh
curl http://127.0.0.1:3000/v1/authorize.net/json/transactionResponse.responseCode/4
```

The API returns `200` for a match, `404` for an unknown code, and `400` for invalid input.

## Coverage

| Coverage | Processors and standards |
| --- | --- |
| Card gateways | Authorize.net, NMI, USAePay, AffiniPay / LawPay, Stax |
| Payment platforms | Stripe, Square, PayPal, Braintree, Checkout.com |
| Acquirers | Adyen, Worldpay, Fiserv, Elavon, J.P. Morgan, Nuvei |
| Merchant services | Clover, Heartland, QuickBooks Payments |
| Bank payments | Dwolla, Plaid, Nacha ACH |
| Issuer responses | [ISO 8583 field 39](docs/iso8583.md) |

See the [field reference](docs/coverage.md) for supported operations. Found a missing code? [Open an issue](https://github.com/pwngh/decline/issues/new) with the processor, response field, code, and a public source.
