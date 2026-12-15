/**
 * Return the single effect this merchant would schedule. Leave queues untouched.
 * @param {object} input
 * @param {import("@pwngh/decline").ResponseDecision} input.decision
 * @param {string} input.agreement
 * @param {boolean} input.settled
 */
export default function policy({ decision, agreement, settled }) {
  const { primaryDecision: primary, stops, report } = decision;

  // Advice can stop a series even when the processor code is unknown.
  if (stops.some((stop) => stop.action === "stop_recurring")) {
    return { effect: "suppress-series", agreement };
  }
  if (stops.some((stop) => stop.action === "stop")) {
    return { effect: "block" };
  }

  // Card retirement is independent of the two stop actions.
  for (const { result } of report.signals) {
    if ("baseAction" in result && result.cardStatus === "retire") {
      return { effect: "retire-card" };
    }
  }

  if (
    settled &&
    primary &&
    "action" in primary &&
    primary.reason === "approved"
  ) {
    return { effect: "fulfill" };
  }
  return { effect: "review" };
}
