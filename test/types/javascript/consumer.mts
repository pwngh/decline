import {
  decline, decide, inspect, lookup,
  type BaseAction, type CardStatus, type CatalogIntegrityFailed, type DecisionInput, type DecisionResult,
  type InspectInput, type Inspection, type InvalidInput, type LookupResult, type ResponseDecisionResult,
} from "@pwngh/decline";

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
import wrongDefault from "@pwngh/decline";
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
  const classification: "hard" | "soft" | undefined = decision.processorDeclineType;
  const category: 1 | 2 | 3 | undefined = decision.networkDeclineCategory;
  const source: string = decision.sources[0].checkedAt;
  const changes: ["staffText", "sources"] | undefined = decision.wouldChangeWith[0]?.changes;
} else if ("error" in decision) {
  if (decision.error === "invalid_input") decision.issue?.toUpperCase();
} else {
  const unknown: "unknown" = decision.reason;
  decision.dataVersion.toUpperCase();
  // @ts-expect-error An unknown decision omits the submitted code.
  decision.code;
}
// @ts-expect-error Leading zeros require string codes.
decline.decide({processor: "nacha", code: 4});

// SDKs own these bodies. Decline accepts each parsed value and describes what it returns.
declare const squareReply: { payment?: { cardDetails?: unknown } };
declare const squareException: Error & { body: { errors: { code: string }[] } };
declare const event: { type: string; data: unknown };
declare const plaidError: Error & { body: { error_type: string; error_code: string } };
for (const requestReport of [
  decline.inspect({processor: "square", response: squareReply}),
  decline.inspect({processor: "square", response: squareException.body}),
  decline.inspect({processor: "affinipay", response: event}),
]) {
  if ("signals" in requestReport) {
    const report: Inspection = requestReport;
    report.processor.toUpperCase();
    report.api.toUpperCase();
    report.operation.toUpperCase();
    report.primary?.sources[0].quote.toUpperCase();
    for (const signal of report.signals) {
      signal.field.toUpperCase();
      signal.index?.toFixed();
      const observed: LookupResult = signal.result;
    }
  }
}
const failure = decline.plaid.authError({error_code: plaidError.body.error_code});
if ("sources" in failure) {
  const kind = failure.errorKind;
  const owner = failure.audience;
  const action: BaseAction = failure.baseAction;
}
const adyen = decline.inspect({processor: "adyen", operation: "payment", response: event.data});
if ("signals" in adyen) {
  const {primary, signals} = adyen;
  primary?.code.toUpperCase();
  signals.map(signal => signal.result);
}

const raw = decline.decide({processor: "square", response: squareReply});
// @ts-expect-error A raw response returns an inspection envelope or diagnostic.
raw.action;
if ("report" in raw) {
  raw.report.primary?.baseAction;
  raw.report.signals.map(signal => signal.result);
  for (const stop of raw.stops) {
    const action: "stop" | "stop_recurring" = stop.action;
    const field: string = raw.report.signals[stop.signalIndex].field;
  }
  const primary = raw.primaryDecision;
  if (primary && "action" in primary) {
    const action: BaseAction = primary.action;
    const context: [] | ["avs"] = primary.usedContext;
    primary.sources[0].url.toUpperCase();
  } else if (primary) {
    const error: "decision_unavailable" = primary.error;
    // @ts-expect-error An unavailable decision has no action.
    primary.action;
  }
} else if (raw.error === "operation_required") {
  raw.operations.map(operation => operation.toUpperCase());
}
// @ts-expect-error A field decision has no inspection report.
decision.report;

function decideEither(input: InspectInput | DecisionInput): ResponseDecisionResult | DecisionResult {
  return decide(input);
}
declare const declaredField: DecisionInput;
const fieldOnly: DecisionResult = decline.decide(declaredField);
declare const declaredResponse: InspectInput;
const responseOnly: ResponseDecisionResult = decline.decide(declaredResponse);

// @ts-expect-error This operation belongs to a different processor.
decide({processor: "stripe", operation: "sale", response: {}});
// @ts-expect-error Elavon takes the original XML for raw decisions too.
decide({processor: "elavon", response: decoded});
decide({processor: "elavon", response: xml});
const mixed = {processor: "square", response: squareReply, code: "4"} as const;
// @ts-expect-error A request cannot mix a response and a field-qualified code.
decline.decide(mixed);
// @ts-expect-error Raw responses carry their own verification fields.
decide({processor: "square", response: squareReply, avs: "A"});

// The runtime selects response mode by own key, even when its value is undefined.
const mixedField = {processor: "stripe", code: "card_declined", response: undefined} as const;
const invalidField: InvalidInput | CatalogIntegrityFailed = decide(mixedField);
const invalidRaw: InvalidInput | CatalogIntegrityFailed = decline.decide({processor: "square", response: squareReply, code: undefined});
// @ts-expect-error Inspection rejects a mixed call without an issue field.
decide(mixedField).issue;

// Structural typing can hide extra own keys behind an explicitly declared input.
const wider = {processor: "stripe", code: "card_declined", response: {error: {code: "card_declined"}}};
const narrowed: DecisionInput = wider;
const rejected = decide(narrowed);
if ("error" in rejected && rejected.error === "invalid_input") {
  // @ts-expect-error A field-shaped variable can carry the bare mixed-input diagnostic.
  rejected.issue.toUpperCase();
  rejected.issue?.toUpperCase();
}
