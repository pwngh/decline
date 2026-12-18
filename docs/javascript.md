# Provider response lookups

JavaScript, [Python](#python), and [PHP](#php) share the provider operations and catalog fields listed below. Python spells method and provider names in `snake_case`. Each named call reads an existing processor response locally and returns the complete catalog lookup for the chosen field. A match includes `field`, `code`, `reason`, `baseAction`, `sources` and `dataVersion`. Unrelated response fields such as IDs, messages and payment data stay in the input. Pass the parsed body or its JSON text for a JSON API. The call is synchronous.

## JavaScript

With Node.js 22.12 or later, run `npm install @pwngh/decline`. For an offline install, run `npm pack` in a local checkout, then install the resulting `.tgz` in your app with `npm install --offline /path/to/package.tgz`. Node uses the [bundled XML parser](../clients/javascript/vendor/README.md) for raw Elavon and Heartland responses. Browsers use their native XML parser.

With Fetch, pass `await response.json()` for JSON or `await response.text()` for XML or form data.

```js
import { decline, lookup } from "@pwngh/decline";

const held = decline.authorizeNet.status({ code: "4" });
const same = lookup({
  processor: "authorize.net",
  api: "json",
  field: "transactionResponse.responseCode",
  code: "4",
});

const body = {
  messages: { resultCode: "Ok" },
  transactionResponse: { responseCode: "4", avsResultCode: "N" },
};

const payment = decline.authorizeNet.transaction(body);
const address = decline.authorizeNet.transaction(body, {
  field: "transactionResponse.avsResultCode",
});
```

### Keep the field with an unknown code

An unmapped offline lookup returns `reason`, `code`, and `dataVersion`. For a fully qualified incident record, supply the API and keep the original lookup fields alongside the result.

```js
import { lookup } from "@pwngh/decline";

const input = {
  processor: "authorize.net",
  api: "json",
  field: "transactionResponse.responseCode",
  code: "04",
};

const result = lookup(input);

if ("error" in result) {
  console.error("Lookup failed", result.error);
} else if ("baseAction" in result) {
  console.log(result.reason, result.baseAction);
} else {
  const unknown = { ...input, ...result };
  console.log(unknown.field, unknown.reason);
}
```

Here `unknown.code` stays `"04"` and `unknown.reason` is `"unknown"`. The same string in ISO 8583’s 1987 ASCII field 39 means `card_retention_requested`.

## Terminal

After installing the npm package locally, pipe a gateway response or an exact lookup request to the included command.

```sh
./node_modules/.bin/decline decide --processor braintree <<'JSON'
{
  "processorResponseCode": "2001",
  "merchantAdviceCode": "21"
}
JSON

./node_modules/.bin/decline lookup <<'JSON'
{
  "processor": "iso8583",
  "api": "iso8583tool-spec87ascii",
  "field": "39",
  "code": "05"
}
JSON

./node_modules/.bin/decline inspect --processor authorize.net --operation transaction <<'JSON'
{
  "transactionResponse": { "responseCode": "4" }
}
JSON
```

`decide` needs 0.74.0 or later and takes the same flags as `inspect`. Add `--operation` when the processor has several, such as Authorize.net. `decide` returns `primaryDecision`, then `stops`, then the same inspection as `report`.

In updated builds, HTTP, CLI and MCP return only `reason: "unknown"` and `dataVersion` for an unmapped code. Inspection signals keep the field and any item index. Use the offline clients if you need the original value. Retained HTTP images at `/v1@…/` keep their original response format and may return the submitted code.

Add `--ndjson` to process one JSON value per nonblank line. Results go to stdout in input order. Unknown codes are valid results. A malformed JSON record produces `{"error":"invalid_json"}`. Record errors go to stderr and produce exit status 1 after processing. Invalid command options exit with status 2.

### Batch and detected inspection

Use `inspectBatch(items)` in JavaScript or PHP and `inspect_many(items)` in Python. Each item takes the same request as `inspect`. One catalog snapshot serves the whole list. Results and item errors appear in the corresponding slots.

When a parsed response has a distinctive shape, call `detectAndInspect(response)` in JavaScript or PHP, or `detect_and_inspect(response)` in Python. A single match adds the qualified `detectedOperation` to the inspection result. An ambiguous match returns the sorted `candidates`. A shared shape such as a bare `status` returns `unrecognized_operation`. From 0.75.0, detection also recognizes a Stripe Charge with `object: "charge"`, `status: "failed"`, a non-null `outcome.type` and a non-empty `payment_method_details` object, and a v1 `charge.failed` event with `object: "event"` that carries such a Charge in `data.object`. The Charge also needs a non-null `failure_code`, or a non-null `outcome.reason` when `outcome.type` is `issuer_declined` and `payment_method_details` has a `card`. Detection also recognizes a Dwolla transfer failure with a `code` of `R` and two digits, a non-null `description` and a `_links.self.href` of `https://api.dwolla.com/transfers/{id}/failure` or `https://api-sandbox.dwolla.com/transfers/{id}/failure`, and a decoded Nacha return with a non-null `traceNumber` and a `returnCode` of `R` and two digits. A bare `code` or `returnCode` still returns `unrecognized_operation`, and so does a Clover charge with a string `payment_method_details`. Use explicit inspection for wire text and for responses with a known processor but an indistinct shape.

The CLI reads a JSON list with `decline inspect-batch` and a parsed response with `decline detect-and-inspect`. The self-hosted API accepts the same bodies at `POST /v1/inspect/batch` and `POST /v1/inspect/detect`. MCP tools take `{items}` and `{response}` respectively.

For an MCP client, launch the same installed executable with `--mcp`. See the [stdio configuration and tool inputs](usage.html#mcp).

## Python

In your app’s virtual environment, run `python -m pip install decline`. With a local checkout, `python -m pip install --no-index /path/to/decline` also builds and installs offline. The package includes its catalog and provider definitions. To run straight from source, add the checkout’s `clients/python` directory to `PYTHONPATH`.

```python
from decline import decline

body = {"transactionResponse": {"responseCode": "4"}}
payment = decline.authorize_net.transaction(body)

assert payment == decline.authorize_net.status({"code": "4"})
```

### ACH returns in Python

Pass a decoded dictionary with a `returnCode` key or a single type-99 addenda record of 94 printable ASCII characters to `return_entry`. A bare `"R01"` gives `{"error": "invalid_input"}`. Use `lookup` when you already have the code.

```python
from decline import decline, lookup

decoded = decline.nacha.return_entry({"returnCode": "R01"})
record = "799R01".ljust(94)  # Synthetic addenda record
exact = lookup(
    {
        "processor": "nacha",
        "api": "ach",
        "field": "returnCode",
        "code": "R01",
    }
)

assert decline.nacha.return_entry(record) == decoded
assert exact == decoded
```

For a Dwolla transfer, pass the linked failure resource to `decline.dwolla.failure`. Its `code` is at the root. Keep the provider result when an independently confirmed ACH return supplies additional network guidance.

```python
from decline import decline

dwolla = decline.dwolla.failure({"code": "R24"})
assert "error" not in dwolla
assert dwolla["reason"] == "unknown"

# The ACH return record separately confirms R24.
nacha = decline.nacha.return_entry({"returnCode": "R24"})
assert "error" not in nacha
assert "baseAction" in nacha
assert nacha["processor"] == "nacha"
assert nacha["reason"] == "duplicate"
assert nacha["baseAction"] == "check_status_first"
```

## PHP

Use PHP 8.1 or later. In an app with a `composer.json`, require the package. For a new Composer project, run `composer init` first.

```sh
composer require pwngh/decline
```

```php
<?php

use function Decline\decline;

require_once __DIR__ . '/vendor/autoload.php';

$body = ['transactionResponse' => ['responseCode' => '4']];
$payment = decline()->authorizeNet->transaction($body);
$held = decline()->authorizeNet->status(['code' => '4']);

assert(($payment['reason'] ?? null) === 'held_for_review');
assert(($held['baseAction'] ?? null) === 'check_status_first');
```

For an offline checkout, use `require_once '/path/to/decline/clients/php/decline.php';` in place of the Composer autoloader.

### Inspect Square errors

Pass the original JSON response text directly to `inspect`.

```php
<?php

use function Decline\inspect;

require_once __DIR__ . '/vendor/autoload.php';

$json = <<<'JSON'
{
  "errors": [
    {
      "category": "PAYMENT_METHOD_ERROR",
      "code": "INSUFFICIENT_FUNDS"
    }
  ]
}
JSON;

$report = inspect([
    'processor' => 'square',
    'response' => $json,
]);

$primary = $report['primary'] ?? null;
if (isset($primary['baseAction'])) {
    echo "{$primary['reason']} {$primary['baseAction']}\n";
}
```

If you decode the body yourself, pass `json_decode($json, false, 512, JSON_THROW_ON_ERROR)` as `response` to preserve JSON objects and lists. Associative arrays work for ordinary records. In associative mode, `{}` and `[]` both become an empty array, and `{"0":"x"}` and `["x"]` both become the same list.

For [Converge](https://developer.elavon.com/products/xml-api/v1/api-reference) and [Portico](https://posgateway.secureexchange.net/Hps.Exchange.PosGateway/PosGatewayService.asmx?op=DoTransaction), pass the provider’s XML 1.0 response as UTF-8 text. PHP also accepts UTF-16 byte streams with `iconv`.

In Python and PHP, the generic `lookup` takes a map with `processor`, `api`, `field`, and `code`. To choose one of several errors in a Square reply, pass `field="errors[].code", index=1` in Python or `['field' => 'errors[].code', 'index' => 1]` in PHP.

## Type checking

The npm package includes TypeScript declarations. The Python wheel includes annotated dictionary shapes and a `py.typed` marker. Handle `error` first. A matched lookup has `baseAction`. In Python, use `if "error" in payment` followed by `elif "baseAction" in payment`. An unmapped offline lookup carries its original code and catalog version. For `decide`, check for `action` on a match, `error` on an invalid or unavailable decision, and `reason: "unknown"` with `dataVersion` on an unmapped decision. For a response decision, read `stops` even if `primaryDecision` is null.

For Psalm, add the installed stub to your project's `psalm.xml` and run your normal analysis command. It describes the provider helpers and the generic calls, including error and unknown results.

```xml
<stubs>
  <file name="vendor/pwngh/decline/clients/php/psalm/decline.stub"/>
</stubs>
```

Composer includes PHPStan signatures for the named helpers and generic lookup. PHPStan checks an associative inspection request against the processor’s wire format. For requests assembled by assigning properties to a `stdClass`, the client validates those properties at runtime. If you configure PHPStan extensions manually, add `vendor/pwngh/decline/clients/php/phpstan/extension.neon` to your configuration’s `includes` list.

## Decide what to do with one field

Call `decide(input)` in JavaScript or Python, or `\Decline\decide($input)` in PHP, with the same processor, field and string code you would send to `GET /v1/decide`. The offline result includes the suggested `action`, its explanation and dated sources. When available, `processorDeclineType` and `networkDeclineCategory` preserve the published classification of the matched code. For instance, Nacha `R24` returns `duplicate` and `check_status_first`. [Copy an example for your language](usage.html#offline-decide).

With a response in hand, pass the usual inspection input to the same call. The [command line](#terminal), `POST /v1/decide` and the MCP `decide` tool read the same response. Each returns the decision for the primary field in `primaryDecision`, then `stops`, then the full inspection in `report`. A null primary leaves the decision null. The report keeps separate advice, unknown codes and conflicting signals. [See the Authorize.net example](usage.html#response-decision).

On a successful response decision, check `stops` even when `primaryDecision` is null. Each item has an `action` of `stop` or `stop_recurring` and a zero-based `signalIndex` into `report.signals`. Use that signal’s field and sources to establish the scope of the stop. An empty list gives no permission to retry.

Only explicit `stop` and `stop_recurring` actions appear in `stops`. Check every signal’s `result.baseAction` for other restrictions such as Dwolla’s `pause_customer_transfers`. Check `result.cardStatus` separately. For example, Stripe’s `lost_card` asks for a new card and marks the old card `retire`, even when `stops` is empty.

## Inspect all fields in a response

Use `inspect` when a single response includes several signals. This Braintree transaction carries a processor outcome and separate advice for recurring payments.

```js
import { inspect } from "@pwngh/decline";

const report = inspect({
  processor: "braintree",
  response: {
    processorResponseCode: "2001",
    merchantAdviceCode: "21",
  },
});

if ("error" in report) {
  console.error("Inspection failed", report.error);
} else {
  for (const { field, result } of report.signals) {
    if ("baseAction" in result) {
      console.log(field, result.baseAction);
    }
  }
}
```

Braintree selects the detail for the failed stage. On `processor_declined`, a consistent 2xxx authorization detail can become primary. Code `3000` describes a processing network failure, and refund code `1005` reports submission for settlement. In those cases the status stays primary and the code remains in `signals`. [Authorization response codes](https://developer.paypal.com/braintree/docs/reference/general/processor-responses/authorization-responses/)

From 0.74.0, inspection treats a null or empty optional field as absent for every processor. A blank Braintree AVS, CVV, merchant advice or ACH return code adds no signal. A populated code such as `"03"` remains a separate signal. A blank main field, such as a PayPal order `status`, stays in `signals` as `invalid_input`.

PayPal marks an order `COMPLETED` even when it refused a payment in it. If a capture is `DECLINED` or `FAILED`, or an authorization is `DENIED`, the processor response code becomes primary when it explains the refusal and every payment carries the same one. Otherwise `primary` is null. The order status stays in `signals`. [PayPal’s declined sample](https://developer.paypal.com/tools/sandbox/card-testing/) · [Order status](https://developer.paypal.com/api/orders/v2/definitions/order_status/)

For an AffiniPay `transaction.failed` webhook that your app has verified, pass the event to `inspect({ processor: "affinipay", response: event })`. Inspection reads the failed `CHARGE` in `data`. A `failure_code` of `settlement_failed` returns `settlement_failure` and `check_status_first`. The charge’s other signals keep their catalog fields and item indices. A recurring occurrence has its own `data.transactions[]` collection. [Failed charge event](https://developers.8am.com/reference/api.html#transactionfailed) · [Recurring occurrence](https://developers.8am.com/reference/api.html#recurring_chargeoccurrencefailed)

For Stripe, call `inspect({ processor: "stripe", response })` with a decoded v1 API error envelope, PaymentIntent, or full `payment_intent.payment_failed` snapshot verified by your SDK. Use the parsed JSON object in JavaScript, a dictionary in Python, or a decoded associative array or `stdClass` in PHP. Inspection reads the previous confirmation’s `last_payment_error` under the catalog fields `error.decline_code`, `error.code` and `error.type`. A cleared error yields no signals. To identify a nested `last_payment_error`, detection requires the PaymentIntent or event `object` tag and at least one usable error field. An isolated error object or a message alone cannot identify the operation. Direct API error envelopes still work without those tags. Read the PaymentIntent’s `status` for its current state. The single-result `decline.stripe.error` helper still takes an API error envelope. [Stripe PaymentIntent](https://docs.stripe.com/api/payment_intents/object#payment_intent_object-last_payment_error) · [Shared error schema](https://github.com/stripe/openapi/blob/19469236f0bc32ec1db6eb28f95728211ede00f4/openapi/spec3.json#L32985-L32993)

From 0.75.0, Stripe inspection also reads a failed Charge or a verified v1 `charge.failed` event. It reads `failure_code` as `error.code`. When `outcome.type` is `issuer_declined` and `payment_method_details` has a `card`, it also reads `outcome.reason` as `error.decline_code`, and `outcome.advice_code` as `error.advice_code` when `failure_code` is `card_declined`, null or absent. A Charge blocked by Radar or Adaptive Acceptance (`outcome.type` is `blocked`) is read only from `failure_code`, so its `outcome.advice_code` gives no stop. Inspection reads a Charge only when its `object` is `charge`, its `status` is `failed`, its `outcome` has a non-null `type` and its `payment_method_details` is a non-empty object. It reads an event only when its `object` is `event`. Other charges yield no signals. A Charge or event body that also carries an API error, a PaymentIntent error or another event at its top level returns `invalid_input`. [Charge `failure_code`](https://github.com/stripe/openapi/blob/19469236f0bc32ec1db6eb28f95728211ede00f4/openapi/spec3.json#L6879-L6884) · [Charge outcome](https://github.com/stripe/openapi/blob/19469236f0bc32ec1db6eb28f95728211ede00f4/openapi/spec3.json#L7228-L7304) · [Declined card retries](https://docs.stripe.com/declines/card)

From 0.74.0, inspection also reads [Stripe card advice](coverage.md#stripe-card-advice) when the error has `type: "card_error"` and `code` is `"card_declined"`, null or absent. For a [Checkout.com payment](coverage.md#checkoutcom-payments-api), pass both `approved: false` and `status: "Declined"` to qualify the two processing advice fields. In both cases, check every signal and every stop. The primary decline alone can miss a retry prohibition.

Python exposes `from decline import inspect`. PHP exposes `\Decline\inspect($input)`. All three accept the same keys. Supply the catalog’s `processor` and the original `response`. For a processor with several operations, also supply `operation` using the method spelling in the table below, such as `"getTransactionDetails"`. Omitting it returns `operation_required` with the available operation names. Plaid defaults to `authError` for API errors. A nested error containing only diagnostic text does not identify a Plaid operation. For a body tagged `webhook_type: "AUTH"`, supply `operation: "authWebhook"` or inspection returns `operation_required`. The code-only `authorizeNet.status` shorthand takes an extracted code.

Each signal identifies its field and contains the full lookup result, including dated citations for a match. Repeated fields retain their original zero-based item indices. Unmapped codes and invalid field values remain visible in their individual results. Unrelated fields are omitted. Invalid values return an error without echoing the submitted text. Elavon’s free-text result message appears only when it matches a catalog entry.

Authorize.net transaction inspection accepts a single message or error object at index 0 and omits empty AVS, CVV and CAVV check strings. Reporting inspection accepts a numeric `transaction.responseReasonCode`; a supplied string keeps its original digits. Exact-field lookup continues to require a string code.

Authorize.net distinguishes the overall transaction status from the errors that explain it. For status `"2"` (declined) or `"3"` (error), `inspect` selects a specific transaction error as `primary` when every error item includes a recognized code and exactly one distinct code gives a specific cause. Repetitions of that code and generic errors can accompany it. Missing, unknown, invalid or conflicting details keep the overall status primary. Every signal retains its original field and index where applicable. [Authorize.net transaction response fields](https://developer.authorize.net/api/reference/index.html#payment-transactions-charge-a-credit-card)

For a reporting call, pass the response body, `getTransactionDetailsResponse` or the gateway's `ErrorResponse` to `inspect`. A failed report uses the request error for its primary signal. Transaction fields included in that response stay available for diagnosis. A repeated, unknown or contradictory preferred message leaves the primary unresolved. The [Authorize.net reference](https://developer.authorize.net/api/reference/index.html#transaction-reporting-get-transaction-details) describes the request result separately from the stored transaction.

`primary` is the matched result for the first eligible outcome field. It is `null` when the outcome is absent, repeated, unmapped or invalid. An empty recognized-field set produces an empty `signals` list. Malformed PayPal payment collections return `invalid_input` because the item positions cannot be established. When Braintree omits its transaction status, inspection can use the processor code as the primary outcome only in the absence of other gateway, response-type or settlement evidence. Read all signals before acting: a transaction outcome and an instruction about future payments can both apply. Inspection runs locally and initiates no payment action.

## Customer guidance during checkout

Pass the original response to `customerText` for optional, fixed English checkout copy. JavaScript exposes `decline.customerText`, Python exposes `decline.customer_text`, and PHP exposes the function `\Decline\customerText`. The host decides whether and where to display the message.

```js
import { decline } from "@pwngh/decline";

const text = decline.customerText({
  processor: "stripe",
  response: {
    error: {
      type: "card_error",
      code: "card_declined",
      decline_code: "incorrect_cvc",
    },
  },
});

console.log(text);
```

Coverage starts with six Stripe card declines. Lost, stolen and fraudulent cards share one neutral message. Incorrect CVC, expired card and authentication required each have a specific prompt. Pass the complete parsed error envelope. JSON text, additional payment or advice fields, conflicting signals, and unsupported responses produce `null` (`None` in Python). Use `inspect` for the operator-facing reasons and sources.

## Operations

Use the provider’s catalog field spelling. A valid, unfamiliar identifier returns `unknown` with its original code and data version. A missing or unsupported field, malformed body or invalid code returns `{ error: "invalid_input" }`. For Elavon, an unfamiliar `ssl_result_message` is skipped during default selection. Selecting that field explicitly returns `invalid_input` for unfamiliar text. String-valued codes keep their original spelling. A field documented as a boolean or integer has its own conversion.

| Call on `decline` | Response to pass | Default field or selection |
| --- | --- | --- |
| `authorizeNet.transaction(body)` | JSON create-transaction reply | `transactionResponse.responseCode`. A request-level error without a transaction status uses the API message. Approval requires the `Ok` request envelope. |
| `authorizeNet.getTransactionDetails(body)` | [Get Transaction Details](https://developer.authorize.net/api/reference/index.html#transaction-reporting-get-transaction-details) reply, either unwrapped or inside `getTransactionDetailsResponse` | `transaction.transactionStatus`. Select `transaction.responseReasonCode` for the reported reason code. A supplied API message envelope must report `Ok`. |
| `authorizeNet.acceptJs(body)` | Accept.js dispatch callback | `messages.resultCode` for tokenization. Select `messages.message[].code` for an individual callback message. |
| `affiniPay.charge(body)` | Charge record or gateway message envelope, also used by LawPay | Charge `status`, the stored `failure_code` on a failed charge, or `messages[].code` in an error response |
| `adyen.payment(body)` | Checkout v72 payment or payment-details reply | `resultCode`. Select `refusalReasonCode` for a refusal detail. |
| `braintree.transaction(body)` | A transaction or an SDK result containing it. [Node 3.41.1 and PHP 6.40.1 examples](https://pwngh.github.io/decline/usage.html#braintree-sale) | Transaction `status`. Select the processor or settlement code for that stage. |
| `checkout.payment(body)` | Checkout.com Payments API 201 body | `response_code`, then `status`. The published examples use both `"10000"` and the five-digit number `10000`. Select `processing.recommendation_code` or `processing.partner_merchant_advice_code` separately on a declined payment. |
| `clover.chargeError(body)` | Ecommerce Create Charge error | `error.code`, then `error.type` |
| `dwolla.transfer(body)` | Transfer resource | `status`. Use `dwolla.failure(body)` for the separately retrieved failure resource and `dwolla.event(body)` for an ACH failure event. |
| `elavon.sale(xml)` | Converge XML card sale, rooted at `txn` | Gateway `errorCode`, recognized `ssl_result_message`, then `ssl_result`. A partial approval can carry a success flag. |
| `fiserv.payment(body)` | IPG REST v2 payment or inquiry | `transactionResult` describes the payment. An inquiry’s `transactionState` of `COMPLETED_GET` confirms that the gateway retrieved the details. |
| `heartland.gateway(xml)` | Portico SOAP reply or its unwrapped `PosResponse` | `Header.GatewayRspCode`. This describes the gateway request. Select `CheckQuery.TransactionStatus` for a check inquiry. |
| `jpmorgan.payment(body)` | Online Payments v2 payment body | Specific `responseCode` on denial, `transactionState` on success, otherwise `responseStatus` where present |
| `nmi.payment(form)` | Direct Post form text, URLSearchParams or its decoded fields | `response_code`, then `response` |
| `nuvei.sale(body)` | REST 2.0 synchronous non-3DS card sale | `result.status`, including the exact value `approved`. Select `result.errors.code` for the dotted string in the error object. Check the transaction details and settlement status when relevant. |
| `paypal.order(body)` | Orders v2 order resource | Order `status`, which is `COMPLETED` even for a declined payment. Use `decide` for the outcome. Select `processor_response.response_code` to read an individual authorization or capture. Use `paypal.captureError(body)` for capture errors in `details[].issue`. |
| `plaid.authError(body)` | Failed Auth Get response | `error_code` |
| `plaid.authWebhook(body)` | Auth webhook with `webhook_type = AUTH` | `webhook_code`. Select `status` for the result of an SMS microdeposit verification. Another product’s webhook returns `invalid_input`. |
| `quickbooks.error(body)` | Intuit Payments v4 error response | `errors[].code` |
| `square.error(body)` | Square v2 error response | `errors[].code`. Each item also has its own `errors[].category`. |
| `stax.transaction(body)` | Stax Pay transaction or terminal response | `status`, the terminal waiting message, or the native `success` boolean |
| `stripe.error(body)` | Stripe REST error envelope | `error.decline_code`, then `error.code`, then `error.type`. Select `error.advice_code` separately for a card decline. |
| `usaEpay.transaction(body)` | USAePay REST v2 transaction or request error | Transaction `result_code`, request `errorcode`, transaction `error_code`, then `status_code` |
| `worldpay.payment(body)` | Access Card Payments v7 response | `outcome`. Advice and individual risk-factor results can be selected separately. |
| `nacha.returnEntry(record)` | Single 94-character type-99 ACH return addenda record, or a decoded object with `returnCode` | `returnCode`, including the leading `R` |
| `iso8583.response1987(message)` | Decoded iso8583tool 1987 ASCII response or its field map | Two-character field `39`. A supplied MTI must identify a 1987 response or acknowledgement. |
| `visa.declineResponse(body)` | Object carrying the Visa network’s code as `responseCode` | Two-character `responseCode` from Visa’s decline table. Approvals and unlisted codes are unknown. |

For a create-transaction `responseCode` you already extracted, `decline.authorizeNet.status({ code: "4" })` returns the same answer as the qualified lookup. String `"04"` stays unknown and numeric `4` is invalid.

If a selected field occurs several times, the call returns `{ error: "multiple_matches", field, count }`. Pass a zero-based `index` to choose the item. For PayPal, positions follow the purchase units in order, then authorizations followed by captures within each unit. If some items omit the selected field, their positions are preserved and an ambiguous result includes the available `indices`.

```js
import { decline } from "@pwngh/decline";

const body = {
  errors: [{ code: "CARD_DECLINED" }, { code: "INSUFFICIENT_FUNDS" }],
};

const result = decline.square.error(body, {
  field: "errors[].code",
  index: 1,
});
```

These calls cover the response types listed above. For another cataloged API version, operation or separately extracted field, use the qualified `lookup({ processor, api, field, code })`. See the [processor profiles and source references](coverage.md).
