# Gateway examples

Testing a payment worker? Run the [offline safety kit](safety/) against your retry and fulfillment rules.

Each provider page links to one standalone source file. Install the corresponding Decline client first. JavaScript examples use the named exports of `@pwngh/decline`. Python examples import `decline`. PHP applications should load Composer’s `vendor/autoload.php` before calling a library.

The transport examples accept a provider-ready body and an injected transport. Tests use synthetic replies. For JavaScript, supply an HTTPS `baseUrl` including the gateway's API prefix and pass authentication headers or a transport that signs the completed request. Worldpay settlement and refund take an action URL from the original response. Stripe form bodies accept flat parameters, including bracketed keys for nested fields.

```js
import { StripeClient } from "./js/stripe.mjs";

const error = {
  type: "card_error",
  code: "card_declined",
  decline_code: "expired_card",
};

const client = new StripeClient({
  baseUrl: "https://api.stripe.com",
  transport: async () => Response.json({ error }, { status: 402 }),
});

const payment = await client.createPaymentIntent({
  amount: 100,
  currency: "usd",
});

console.log(payment.reason, payment.nextStep);
```

## Reading outcomes

| Scope | What the result establishes |
| --- | --- |
| Authorize.net and Braintree | Charge, authorization, capture, void, refund and retrieval are distinct. A held transaction requires review. Braintree merchant advice has its own signal and applies to the indicated payment or recurring agreement. |
| Stripe, Adyen and Square | Supply parsed replies, SDK error bodies or host-verified events as documented by each example. Stripe and Square can return a cited card decline over HTTP 4xx. For Adyen refusals, the example reads the specific refusal signal and keeps the result code in `signals`. Failed authorisation webhooks match exact Adyen labels and expose unclassified acquirer text in `webhookRefusal` for merchant review. |
| Checkout.com, Clover, PayPal, J.P. Morgan, Fiserv, Worldpay, Nuvei, QuickBooks and Stax | The examples send operation-specific requests. Catalog coverage is field- and profile-specific. Checkout.com returns `accepted` for a capture, void, or refund acknowledgement and `pending` for a pending payment. PayPal returns `refunded` for a completed refund resource. Worldpay v7 settlement and refund acknowledgements return `accepted`. For an orchestrated Payments API challenge or settlement submission, pass `"orchestratedPayment"` as the third argument to its normalizer. Fiserv Commerce Hub scopes its result to the request. A [cancel returns `CANCELLED`](https://github.com/Fiserv/TTPPackage/blob/025377686b2c6e5a667de1bb0cbb4fb1fbac3dce/README.md#L356-L385). A [refund returns `CAPTURED`](https://github.com/Fiserv/TTPPackage/blob/025377686b2c6e5a667de1bb0cbb4fb1fbac3dce/README.md#L400-L428) when the refund is captured. Payflow has a separate exact-code lookup. |
| NMI, Elavon, Heartland, AffiniPay and USAePay | The host supplies tokenized payment fields and credentials. NMI, USAePay and AffiniPay approvals return their transaction reference and authorization code when supplied. For USAePay, pass the [signed Basic Authorization header](https://help.usaepay.info/api/rest/) in the configured `headers` array or generate it inside the injected transport for each request. Portico accepts operation-specific XML fields, including any required Block1 structure. Inspect the full signals for separate processor and verification results. |
| Plaid and Dwolla | An Auth read concerns bank details. A Dwolla creation acknowledges a transfer request. A processed transfer read returns `ok=True`. Read its linked failure resource separately. A rejected API request exposes its own `api_error_codes`. Card retirement, card reverification and issuer approvals do not apply to these bank operations. |
| Nacha and ISO 8583 | Local parsers accept a decoded ACH return or type-99 addenda record, or decoded ISO 1987 ASCII fields. A qualified ACH record can be flagged for merchant review. ISO 8583 code `10` reports a partial approval with `ok: false`. Field 39 alone supplies no retry schedule. |

J.P. Morgan’s [Online Payments v2 schema](https://developer.payments.jpmorgan.com/api/oas/commerce/online-payments/online-payments/online-payments/v2/openapi.json#/components/schemas/additionalData/properties/merchantAdviceCode) places merchant advice under `paymentMethodType.card.networkResponse.additionalData`. On a matched decline, `merchantAdvice` distinguishes a stop on this payment (`03`) from a recurring block (`21`).
Stax `success: false` can describe a waiting terminal. Check `nextStep` before treating it as final. To [capture a preauthorization](https://docs.staxpayments.com/reference/capture-a-pre-auth-transaction), call `client.capture(transactionId, payload)`.

Stripe issuer advice and Checkout.com processing advice can set `nextStep` to `"stop"` even when the primary reason is unknown. Do not retry that payment. Read the advice in `signals` for its source. Check `stopRecurring` separately.

`sources` belongs to the selected catalog result. Each additional signal retains its evidence. A missing primary, malformed reply or transport error requires reconciliation before another payment submission. These examples make one request per call.
