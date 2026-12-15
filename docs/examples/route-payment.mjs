/** @import { ResponseResult, Matched, InvalidInput } from "@pwngh/decline" */

/**
 * @param {ResponseResult} payment
 * @param {object} app
 * @param {(result: ResponseResult) => unknown} app.selectResponseMatch
 * @param {(error: InvalidInput) => unknown} app.fixLookupInput
 * @param {(result: ResponseResult) => unknown} app.reviewUnmappedCode
 * @param {() => unknown} app.retireSavedCard
 * @param {() => unknown} app.flagCardForVerification
 * @param {() => unknown} app.checkPaymentStatus
 * @param {() => unknown} app.contactCustomer
 * @param {() => unknown} app.completeAuthentication
 * @param {(payment: Matched) => unknown} app.handleOtherAction
 */
export async function routePayment(payment, app) {
  if ("error" in payment) {
    if (payment.error === "multiple_matches") {
      return app.selectResponseMatch(payment);
    }
    if (payment.error === "invalid_input") {
      return app.fixLookupInput(payment);
    }
  }
  if (!("baseAction" in payment)) {
    return app.reviewUnmappedCode(payment);
  }

  if (payment.cardStatus === "retire") {
    await app.retireSavedCard();
  }
  if (payment.cardStatus === "reverify") {
    await app.flagCardForVerification();
  }

  switch (payment.baseAction) {
    case "check_status_first":
      return app.checkPaymentStatus();
    case "contact_customer":
      return app.contactCustomer();
    case "complete_authentication":
      return app.completeAuthentication();
    default:
      return app.handleOtherAction(payment);
  }
}
