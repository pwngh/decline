import { Code, Result } from "../components/code.tsx";
import { ExternalLink } from "../components/external-link.tsx";
import { LanguageTabs } from "../components/language-tabs.tsx";
import { to } from "../site.ts";
import type { DocsProps } from "./props.ts";

/** What to pass from each provider’s official SDK. */
export function ProviderSdks({ code, results }: DocsProps) {
  return (
    <section id="official-sdks">
      <h2>Using with official provider SDKs</h2>
      <h3 id="sdk-replies">Choose the right Node SDK input</h3>
      <p>
        Save <a href={to("examples/sdk-replies.mjs")} download>sdk-replies.mjs</a> beside your handler.
        With <code>@pwngh/decline</code> installed, use{" "}
        <code>import * as sdk from "./sdk-replies.mjs";</code> and call the recipe for the request you
        made. CI runs each official SDK against offline replies.
      </p>
      <div className="table-scroll decision-fields sdk-inputs">
        <table>
          <thead>
            <tr>
              <th scope="col">SDK and version</th>
              <th scope="col">Call in your handler</th>
            </tr>
          </thead>
          <tbody>
            <tr>
              <th scope="row">Stripe 23.3.0</th>
              <td>
                <code>sdk.stripeCard(err, Stripe)</code><br />Pass your Stripe import with the caught card
                error. The recipe reads <code>err.raw</code>. The exception alone produces no signals.
                Mapping <code>error.advice_code</code> requires 0.74.0. With 0.73.0 the recipe marks
                advice incomplete. Check every stop and review raw network codes separately.
              </td>
            </tr>
            <tr>
              <th scope="row">Braintree 3.41.1</th>
              <td>
                <code>sdk.braintreeSale(sale)</code><br />Pass the failed sale result. For local batch
                inspection or detection use <code>sdk.braintreeFields(sale)</code>. A spread can carry a
                reference to the gateway.
              </td>
            </tr>
            <tr>
              <th scope="row">Adyen 32.3.0</th>
              <td>
                <code>sdk.adyenPayment(payment)</code><br />Pass the Checkout{" "}
                <code>PaymentResponse</code>. A refusal reason can stop a recurring payment. Review{" "}
                <code>additionalData.merchantAdviceCode</code> separately when present.
              </td>
            </tr>
            <tr>
              <th scope="row">Square 47.0.0</th>
              <td>
                <code>sdk.squareError(err)</code><br />Pass the caught <code>SquareError</code>. The
                recipe reads its <code>body</code>.
              </td>
            </tr>
            <tr>
              <th scope="row">PayPal 2.5.0</th>
              <td>
                <code>sdk.paypalOrder(reply)</code> or <code>sdk.paypalCaptureError(err)</code><br />Keep
                the original <code>getOrder()</code> reply or caught capture error. The typed{" "}
                <code>result</code> renames fields and can hide payment advice <code>21</code> even on a
                completed order.
              </td>
            </tr>
            <tr>
              <th scope="row">Authorize.net 1.0.10</th>
              <td>
                <code>sdk.authorizeTransaction(reply)</code><br />Pass the{" "}
                <code>CreateTransactionResponse</code>. Transaction status <code>4</code> is a hold, even
                with an AVS mismatch.
              </td>
            </tr>
          </tbody>
        </table>
      </div>
      <p>
        The summaries omit raw codes. Keep SDK objects, projected fields and offline unknowns out of logs
        and prompts. If <code>incomplete</code> is true, review the original locally. Always check{" "}
        <code>signals</code> and <code>stops</code>, even with no primary result. An empty list never
        authorizes retry.
      </p>
      <h3 id="stripe-snapshot">Inspect a Stripe snapshot event</h3>
      <p>
        After your Stripe SDK verifies a{" "}
        <ExternalLink href="https://docs.stripe.com/api/events/types#event_types-payment_intent.payment_failed">
          snapshot event
        </ExternalLink>,
        pass it to this function. It reads the PaymentIntent’s{" "}
        <ExternalLink href="https://docs.stripe.com/api/payment_intents/object#payment_intent_object-last_payment_error">
          <code>last_payment_error</code>
        </ExternalLink>{" "}
        and looks up the decline code, falling back to the error code or type.
      </p>
      <Code {...code.stripeWebhook} />
      <Result blocks={results.stripeWebhook} />
      <p>
        A matched result includes <code>reason</code>, <code>baseAction</code> and{" "}
        <code>cardStatus</code>. Other events, unexpected objects and missing errors return{" "}
        <code>null</code>.
      </p>
      <p>
        To include <code>error.advice_code</code>, call{" "}
        <code>{"decline.inspect({ processor: \"stripe\", response: event })"}</code> with the decoded,
        verified full snapshot or pass the decoded PaymentIntent as <code>response</code>. Use a
        dictionary in Python or a decoded associative array or <code>stdClass</code> in PHP.{" "}
        <code>last_payment_error</code> describes the previous confirmation. Read the PaymentIntent’s{" "}
        <code>status</code> for its current state.
      </p>
      <h3 id="stripe-exceptions">Catch a Stripe API error</h3>
      <p>
        Inside your existing Stripe v1 request handler, use the Decline imports above. In JavaScript, also{" "}
        <code>import Stripe from "stripe"</code>. In Python, <code>import stripe</code>. Each snippet
        rethrows connection failures. The Node SDK exposes the inner error as <code>err.raw</code>.
        Python’s <code>err.json_body</code> already includes the outer <code>error</code> key. Pass that
        dictionary as one argument.
      </p>
      <LanguageTabs
        name="stripe-exceptions-language"
        samples={[
          { choice: "JavaScript", panel: <Code {...code.stripeErrorJs} /> },
          { choice: "Python", panel: <Code {...code.stripeErrorPython} /> },
          { choice: "PHP", panel: <Code {...code.stripeErrorPhp} /> },
        ]}
      />
      <Result blocks={results.stripeError} />
      <p>
        The webhook and exception examples each return one lookup. Before a retry, get a{" "}
        <a href="#response-decision">response decision</a> for the original Stripe reply and read{" "}
        <code>stops</code>. A separate <code>error.advice_code</code> can prohibit another attempt on this
        payment.
      </p>
      <p>
        Tested with{" "}
        <ExternalLink href="https://github.com/stripe/stripe-node/blob/v23.2.0/src/Error.ts">
          stripe-node 23.2.0
        </ExternalLink>,{" "}
        <ExternalLink href="https://github.com/stripe/stripe-python/blob/v17.1.0/stripe/_error.py">
          stripe-python 17.1.0
        </ExternalLink>{" "}
        and{" "}
        <ExternalLink href="https://github.com/stripe/stripe-php/blob/v23.1.0/lib/Exception/ApiErrorException.php">
          stripe-php 23.1.0
        </ExternalLink>.
      </p>
      <h3 id="braintree-sale">Inspect a failed Braintree sale</h3>
      <p>
        Pass the{" "}
        <ExternalLink href="https://developer.paypal.com/braintree/docs/reference/general/result-objects/node">
          result
        </ExternalLink>{" "}
        from your existing <code>gateway.transaction.sale()</code> call. If validation fails without a
        transaction, read <code>result.errors</code> in your handler.
      </p>
      <Code {...code.braintreeJs} />
      <Result blocks={results.braintreeSale} />
      <Code {...code.braintreePhp} />
      <p>
        In PHP, pass the SDK transaction directly or its successful or failed result. Decline reads its
        populated transaction properties using the existing <code>braintree / node</code> catalog profile.
        The SDK treats null properties as absent. A result without a transaction returns{" "}
        <code>invalid_input</code>. For validation failures, read <code>{"$result->errors"}</code>.{" "}
        <ExternalLink href="https://developer.paypal.com/braintree/docs/reference/response/transaction/php/">
          PHP transaction reference
        </ExternalLink>{" "}
        ·{" "}
        <ExternalLink href="https://github.com/braintree/braintree_php/blob/5b201c452ece50dc96c2125f76843a5a76ef6022/lib/Braintree/TransactionGateway.php#L1017-L1039">
          SDK result types
        </ExternalLink>
      </p>
      <p>
        When a report is available, read <code>report.primary</code> for the detail that explains the
        failed authorization, gateway check or settlement. If the detail is missing or conflicts with the
        status, the status stays primary. Processor code <code>2001</code> means insufficient funds. Read{" "}
        <code>report.signals</code> for the separate{" "}
        <ExternalLink href="https://developer.paypal.com/braintree/docs/reference/general/merchant-responses/merchant-advice-codes">
          merchant advice
        </ExternalLink>.
        Advice <code>03</code> says to stop attempts on this payment. Advice <code>21</code> says to stop
        the recurring payment it applies to.
      </p>
      <h4 id="braintree-advice">Identify the payment covered by merchant advice</h4>
      <p>
        Save the <a href={to("examples/braintree-advice.mjs")} download>JavaScript example</a> beside your
        handler. Pass the sale result and the recurring debit your app recorded. Match its{" "}
        <code>merchantAccountId</code> and <code>transactionId</code> to the Braintree transaction. Its{" "}
        <code>agreementId</code> identifies the agreement charged by that attempt. Omit the debit if you
        cannot establish the link.
      </p>
      <Code {...code.braintreeAdvice} />
      <p>
        <code>report.primary</code> describes the transaction. <code>advice</code> carries the separate
        lookup, including citations for a match. <code>appliesTo</code> identifies the declined
        transaction for <code>03</code> or the matched agreement for <code>21</code>. A null target means
        the example identified no payment or agreement to act on.
      </p>
      <h3 id="square-payment-errors">Inspect Square payment errors</h3>
      <p>
        With an initialized Square Node 46.1.0 client, read request errors from the reply and card errors
        from the returned payment. The SDK decodes <code>card_details</code> as{" "}
        <ExternalLink href="https://github.com/square/square-nodejs-sdk/blob/196754a1a80b441f5ab80728076dba82d0e8a79e/src/serialization/types/Payment.ts#L42-L43">
          <code>cardDetails</code>
        </ExternalLink>.
      </p>
      <Code {...code.squareJs} />
      <Result blocks={results.squarePayment} />
      <p>
        Read <code>payment?.status</code> for the payment state. Each entry in <code>signals</code>{" "}
        identifies the field and zero-based error index. A valid unmapped code keeps its value and returns{" "}
        <code>reason: "unknown"</code>. An empty error list yields zero signals.
      </p>
      <p>
        In the request’s <code>catch (err)</code> block, use the original body from{" "}
        <ExternalLink href="https://github.com/square/square-nodejs-sdk/blob/196754a1a80b441f5ab80728076dba82d0e8a79e/src/errors/SquareError.ts#L38-L65">
          <code>SquareError</code>
        </ExternalLink>.
        Import it from <code>"square"</code>. The SDK can synthesize a fallback error when the response
        has no v2 error list.
      </p>
      <Code {...code.squareFailure} />
      <Result blocks={results.squareError} />
      <h3 id="affinipay-failed-charge">Read a failed AffiniPay charge event</h3>
      <p>
        After your application verifies a{" "}
        <ExternalLink href="https://developers.8am.com/reference/api.html#transactionfailed">
          <code>transaction.failed</code> webhook
        </ExternalLink>,
        pass the event with its <code>data</code> object intact. Inspect the failed charge’s{" "}
        <code>failure_code</code> for the cause.
      </p>
      <Code {...code.affinipay} />
      <Result blocks={results.affinipay} />
      <p>
        For <code>settlement_failed</code>, the primary reason is <code>settlement_failure</code> and the
        next step is <code>check_status_first</code>.
      </p>
      <h3 id="plaid-auth-error">Catch a Plaid Auth Get error</h3>
      <p>
        Inside <code>catch (err)</code> for <code>await client.auth.get(request)</code> on API version{" "}
        <code>2020-09-14</code>, check for the{" "}
        <ExternalLink href="https://github.com/plaid/plaid-node/blob/54c0b38e797d1c6c3b9d804d8b547fc53d9b5b58/src/errors/PlaidError.ts">
          plaid-node 52.0.0 error
        </ExternalLink>.
        Import <code>{"{ PlaidError }"}</code> from <code>"plaid"</code> alongside your SDK client.
      </p>
      <Code {...code.plaidJs} />
      <Result blocks={results.plaid} />
      <p>
        With{" "}
        <ExternalLink href="https://github.com/plaid/plaid-python/blob/00e9611950656a60d72bc2b46f113ca2670321c3/MIGRATION.md#update-error-handling">
          plaid-python 48.0.0
        </ExternalLink>,
        pass the exception from <code>client.auth.get</code> or its parsed <code>PlaidError</code> body to{" "}
        <code>decline.plaid.auth_error</code>. The helper reads the published error code locally.
      </p>
      <Code {...code.plaidPython} />
      <p>
        For <code>ITEM_LOGIN_REQUIRED</code>, the result has <code>reason = authentication_required</code>{" "}
        and <code>baseAction = reconnect_bank</code>. A valid, unmapped code keeps its original value and
        returns <code>reason = unknown</code>.
      </p>
      <h3 id="dwolla-transfer-failure">Read the reason for a failed Dwolla bank transfer</h3>
      <p>
        Use your{" "}
        <ExternalLink href="https://developers.dwolla.com/docs/sdks-tools/python#tokens">
          dwollav2 2.3.0 application token
        </ExternalLink>{" "}
        and the transfer URL from your payment record. For a verified{" "}
        <code>customer_transfer_failed</code> webhook, use{" "}
        <code>event["_links"]["resource"]["href"]</code> as the transfer URL. The event topic tells you
        that the transfer failed. The{" "}
        <ExternalLink href="https://developers.dwolla.com/docs/transfer-failures">
          failure resource
        </ExternalLink>{" "}
        contains the bank’s return code.
      </p>
      <Code {...code.dwolla} />
      <Result blocks={results.dwolla} />
      <p>
        <code>state</code> describes the transfer. Without a failure link, <code>failure</code> stays{" "}
        <code>None</code>. For <code>R01</code>, <code>failure["reason"]</code> is{" "}
        <code>insufficient_funds</code>. An unmapped return code keeps its value and gives{" "}
        <code>reason = unknown</code>. A{" "}
        <ExternalLink href="https://developers.dwolla.com/docs/api-reference/transfers/retrieve-a-transfer-failure-reason">
          403 or 404 response
        </ExternalLink>{" "}
        raises <code>dwollav2.Error</code> in your request handler.
      </p>
      <h3 id="adyen-checkout">Read an Adyen Checkout payment response</h3>
      <p>
        Pass the <code>paymentResponse</code> returned by <code>PaymentsApi.payments()</code> or{" "}
        <code>PaymentsApi.paymentsDetails()</code> in{" "}
        <ExternalLink href="https://github.com/Adyen/adyen-node-api-library/blob/71f66e15a6aa41e7aee7b7ec4e11d58d0a0566c6/src/services/checkout/paymentsApi.ts">
          Adyen Node 32.3.0 (Checkout v72)
        </ExternalLink>.
      </p>
      <Code {...code.adyen} />
      <Result blocks={results.adyen} />
      <p>
        For <code>resultCode="Refused"</code>, <code>primary.reason</code> is{" "}
        <code>payment_declined</code>. A <code>refusalReasonCode</code> of <code>"12"</code> adds an{" "}
        <code>insufficient_funds</code> signal. Handle the authorization outcome in your verified{" "}
        <ExternalLink href="https://docs.adyen.com/development-resources/webhooks/webhook-types">
          Standard webhook
        </ExternalLink>{" "}
        using the <code>AUTHORISATION</code> event’s <code>success</code> field.
      </p>
    </section>
  );
}
