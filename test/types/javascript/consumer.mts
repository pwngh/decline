import {decline, inspect, lookup, type BaseAction, type CardStatus} from "decline";

const held = decline.authorizeNet.status({code: "4"});
if ("sources" in held) {
  const action: BaseAction = held.baseAction;
  const credential: CardStatus = held.cardStatus;
  held.sources[0].checkedAt.toUpperCase();
}

const result = inspect({processor: "stripe", response: {error: {decline_code: "expired_card"}}});
if ("signals" in result) {
  const action: BaseAction | undefined = result.primary?.baseAction;
}
const exact = lookup({processor: "iso8583", api: "1987", field: "39", code: "51"});
if ("sources" in exact) exact.reason.toUpperCase();
decline.stripe.error({}, {field: "error.decline_code"});

// @ts-expect-error Code-only lookup requires the original string.
decline.authorizeNet.status({code: 4});
// @ts-expect-error This field belongs to a different operation.
decline.stripe.error({}, {field: "transactionResponse.responseCode"});
// @ts-expect-error An unmapped result may have no baseAction.
held.baseAction;
// @ts-expect-error The package has only named exports.
import wrongDefault from "decline";
// @ts-expect-error Stripe has no getTransactionDetails operation.
inspect({processor: "stripe", operation: "getTransactionDetails", response: {}});
