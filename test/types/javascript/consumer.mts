import {decline, decide, inspect, lookup, type BaseAction, type CardStatus} from "decline";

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
const exact = lookup({processor: "iso8583", api: "iso8583tool-spec87ascii", field: "39", code: "51"});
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

const xml = "<txn><ssl_result>0</ssl_result></txn>";
decline.elavon.sale(xml);
inspect({processor: "elavon", response: xml});
decline.customerText({processor: "elavon", operation: "sale", response: xml});
const decoded = {txn: {ssl_result: "0"}};
// @ts-expect-error Converge requires the original XML.
decline.elavon.sale(decoded);
// @ts-expect-error An inferred sale operation still requires the original XML.
inspect({processor: "elavon", response: decoded});
// @ts-expect-error Customer text uses the same wire contract.
decline.customerText({processor: "elavon", operation: "sale", response: decoded});

const decision = decide({processor: "nacha", code: "R24"});
decline.decide({processor: "authorize.net", api: "json", field: "transactionResponse.responseCode", code: "4", avs: "A"});
if ("action" in decision) {
  const action: BaseAction = decision.action;
  const customer: null = decision.customerText;
  const source: string = decision.sources[0].checkedAt;
  const changes: ["staffText", "sources"] | undefined = decision.wouldChangeWith[0]?.changes;
} else if ("error" in decision) {
  if (decision.error === "invalid_input") decision.issue.toUpperCase();
} else {
  const unknown: "unknown" = decision.reason;
  decision.dataVersion.toUpperCase();
  // @ts-expect-error An unknown decision omits the submitted code.
  decision.code;
}
// @ts-expect-error Leading zeros require string codes.
decline.decide({processor: "nacha", code: 4});
