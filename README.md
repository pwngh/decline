# <img src="web/wordmark.png" width="280" alt="decline">

Tell a hold from a decline. Read a payment response locally and get its meaning, a suggested next step, and dated sources.

![API Explorer showing a held Authorize.net payment and its sources](docs/explorer.png)

## Read a payment response

Install the client for your app. Each includes the catalog and runs offline.

| Client | Install from GitHub |
| --- | --- |
| JavaScript | `npm install github:pwngh/decline` |
| Python | `python -m pip install git+https://github.com/pwngh/decline.git` |
| PHP | [Register the repository with Composer](docs/javascript.md#php), then `composer require pwngh/decline:dev-main` |

Pass your Authorize.net response body to the client.

```js
import { decline, lookup } from "decline";

function handlePayment(body, showPending) {
  const payment = decline.authorizeNet.transaction(body);
  if (payment.reason === "held_for_review") return showPending();
}
```

Already have the code? `decline.authorizeNet.status({ code: "4" })` returns `held_for_review` and `check_status_first`. `"04"` is unknown. Numeric `4` is invalid.

Use a [provider call](docs/javascript.md) for the body or `lookup` for a field.

```js
lookup({
  processor: "stripe", api: "v1",
  field: "error.decline_code", code: "insufficient_funds"
});
```

## Try it locally

From a clone, run `npm start` with Node 22.12+. In the [API Explorer](http://127.0.0.1:3000/), try `4` and `04`, then copy the request or response. HTTP returns `200` for a match, `404` for unknown, and `400` for invalid input.

## Coverage

| Coverage | Processors and standards |
| --- | --- |
| Card gateways | Authorize.net, NMI, USAePay, AffiniPay / LawPay, Stax |
| Payment platforms | Stripe, Square, PayPal, Braintree, Checkout.com |
| Acquirers | Adyen, Worldpay, Fiserv, Elavon, J.P. Morgan, Nuvei |
| Merchant services | Clover, Heartland, QuickBooks Payments |
| Bank payments | Dwolla, Plaid, Nacha ACH |
| Issuer responses | [ISO 8583 field 39](docs/iso8583.md) |

Find supported operations in the [field reference](docs/coverage.md). The [Python](docs/javascript.md#python) and [PHP](docs/javascript.md#php) clients offer the same provider calls and generic lookup offline.
