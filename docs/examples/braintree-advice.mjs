import { inspect } from "@pwngh/decline";

/**
 * @param {{ success: boolean, transaction?: Record<string, unknown> }} sale
 * @param {Record<string, unknown> | null} [recurringDebit]
 */
export function readMerchantAdvice(sale, recurringDebit) {
  const report = inspect({
    processor: "braintree",
    operation: "transaction",
    response: sale,
  });
  if ("error" in report) {
    return { report, advice: null, appliesTo: null };
  }

  const advice = report.signals.find(
    (signal) => signal.field === "merchantAdviceCode",
  )?.result;
  const observed = { report, advice: advice ?? null, appliesTo: null };

  if (sale?.success !== false || !advice || !("baseAction" in advice)) {
    return observed;
  }

  const transaction = sale.transaction;
  const primary = report.primary;
  if (
    transaction?.type !== "sale" ||
    transaction.status !== "processor_declined"
  ) {
    return observed;
  }
  if (
    primary?.field !== "processorResponseCode" ||
    !primary.processorDeclineType
  ) {
    return observed;
  }
  if (
    transaction.gatewayRejectionReason != null ||
    transaction.processorSettlementResponseCode != null
  ) {
    return observed;
  }
  const responseType = transaction.processorResponseType;
  if (
    responseType != null &&
    responseType !== primary.processorDeclineType + "_declined"
  ) {
    return observed;
  }

  const id = transaction.id;
  if (typeof id !== "string" || !id.trim()) {
    return observed;
  }
  if (advice.code === "03" && advice.baseAction === "stop") {
    return { ...observed, appliesTo: { transactionId: id } };
  }
  if (advice.code !== "21" || advice.baseAction !== "stop_recurring") {
    return observed;
  }
  if (transaction.recurring != null && transaction.recurring !== true) {
    return observed;
  }
  if (recurringDebit?.transactionId !== id) {
    return observed;
  }
  const account = transaction.merchantAccountId;
  if (
    typeof account !== "string" ||
    !account.trim() ||
    recurringDebit.merchantAccountId !== account
  ) {
    return observed;
  }

  const agreementId = recurringDebit.agreementId;
  if (typeof agreementId !== "string" || !agreementId.trim()) {
    return observed;
  }
  return { ...observed, appliesTo: { agreementId } };
}
