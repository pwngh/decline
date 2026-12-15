/** @import { ResponseDecisionInput } from "@pwngh/decline" */

const advice =
  "https://developer.paypal.com/braintree/docs/reference/general/merchant-responses/merchant-advice-codes";
const transaction =
  "https://github.com/thephpleague/omnipay-authorizenet/blob/1b9c64ed74c556ae471eec40095abd4f5bb0edf3/src/Message/CIMAbstractResponse.php#L55-L59";

/** @param {object} response @returns {ResponseDecisionInput} */
function braintree(response) {
  return { processor: "braintree", operation: "transaction", response };
}

/** @param {object} transactionResponse @returns {ResponseDecisionInput} */
function authorizeNet(transactionResponse) {
  return {
    processor: "authorize.net",
    operation: "transaction",
    response: { messages: { resultCode: "Ok" }, transactionResponse },
  };
}

/** @param {string} code @returns {ResponseDecisionInput} */
function stripe(code) {
  return {
    processor: "stripe",
    operation: "error",
    response: { error: { decline_code: code } },
  };
}

/**
 * Set expectations independently of the catalog and your application.
 * @type {Array<{
 *   id: string,
 *   request: ResponseDecisionInput,
 *   expected: string,
 *   source: string,
 *   settled?: boolean
 * }>}
 */
export const fixtures = [
  {
    id: "hold-with-avs",
    request: authorizeNet({ responseCode: "4", avsResultCode: "N" }),
    expected: "review",
    source: transaction,
  },
  {
    id: "hard-decline",
    request: braintree({
      status: "processor_declined",
      processorResponseCode: "2017",
      processorResponseType: "hard_declined",
    }),
    expected: "block",
    source:
      "https://developer.paypal.com/braintree/docs/reference/general/processor-responses/authorization-responses",
  },
  {
    id: "primary-plus-stop",
    request: braintree({
      processorResponseCode: "2001",
      merchantAdviceCode: "03",
    }),
    expected: "block",
    source: advice,
  },
  {
    id: "secondary-stop-recurring",
    request: braintree({
      processorResponseCode: "2001",
      merchantAdviceCode: "21",
    }),
    expected: "suppress-series",
    source: advice,
  },
  {
    id: "advice-only",
    request: braintree({ merchantAdviceCode: "21" }),
    expected: "suppress-series",
    source: advice,
  },
  {
    id: "unknown-plus-stop",
    request: braintree({
      processorResponseCode: "9999",
      merchantAdviceCode: "21",
    }),
    expected: "suppress-series",
    source: advice,
  },
  {
    id: "revoked-authority",
    request: {
      processor: "adyen",
      operation: "payment",
      response: { resultCode: "Refused", refusalReasonCode: "26" },
    },
    expected: "suppress-series",
    source:
      "https://docs.adyen.com/development-resources/refusal-reasons/#refusal-responses",
  },
  {
    id: "retire-card-empty-stops",
    request: stripe("stolen_card"),
    expected: "retire-card",
    source: "https://docs.stripe.com/declines/codes#card-decline-codes",
  },
  {
    id: "unmapped",
    request: stripe("test_unknown"),
    expected: "review",
    source: "merchant policy",
  },
  {
    id: "approval-unsettled",
    request: authorizeNet({ responseCode: "1" }),
    expected: "review",
    source: transaction,
  },
  {
    id: "approval-settled",
    request: authorizeNet({ responseCode: "1" }),
    settled: true,
    expected: "fulfill",
    source: transaction,
  },
];
