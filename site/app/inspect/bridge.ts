// Side by side on the homepage: pairs of codes from different providers that mean the same thing, and the pair a
// decision matches. The site's build lists the pairs, and the reader marks each decision with its pair.
import type { Decision, LookupInput, LookupResult, Matched, ResponseDecision } from "@pwngh/decline";

/** A catalog row: processor, API, field and code. */
export type Row = readonly [processor: string, api: string, field: string, code: string];

/** Side by side's pairs, in the order its tabs show them. */
export const PAIR_ROWS: readonly { title: string; rows: readonly [Row, Row] }[] = [
  {
    title: "Held for review",
    rows: [
      ["authorize.net", "json", "transactionResponse.responseCode", "4"],
      ["paypal", "payflow-gateway", "RESULT", "126"],
    ],
  },
  {
    title: "Recurring stop",
    rows: [
      ["nmi", "direct-post", "response_code", "262"],
      ["worldpay", "access-card-payments-v7", "advice.code", "21"],
    ],
  },
  {
    title: "Lost or stolen",
    rows: [
      ["braintree", "node", "processorResponseCode", "2012"],
      ["checkout.com", "payments-201", "response_code", "30041"],
    ],
  },
  {
    title: "Unauthorized ACH",
    rows: [
      ["nacha", "ach", "returnCode", "R10"],
      ["dwolla", "ach-transfers", "code", "R10"],
    ],
  },
];

/**
 * The pair a decision matches, by its place in PAIR_ROWS: the pair whose rows have the decision's primary reason,
 * else, for a response with a stop for recurring payments, the pair whose rows stop them. A base action alone matches
 * no pair, as most are shared by many reasons: `stop` also follows suspected fraud, and `check_status_first` a timeout.
 */
export function pairOf(lookup: (input: LookupInput) => LookupResult, result: ResponseDecision | Decision) {
  const pairs = PAIR_ROWS.map(({ rows }) => rows.map(([processor, api, field, code]) => lookup({ processor, api, field, code })));
  const find = (test: (entry: Matched) => boolean) => {
    const index = pairs.findIndex((entries) => entries.some((entry) => "sources" in entry && test(entry)));
    return index < 0 ? undefined : index;
  };
  const reason = "report" in result ? result.report.primary?.reason : result.reason;
  const recurring = "report" in result && result.stops.some(({ action }) => action === "stop_recurring");
  return find((entry) => entry.reason === reason) ?? (recurring ? find((entry) => entry.baseAction === "stop_recurring") : undefined);
}
