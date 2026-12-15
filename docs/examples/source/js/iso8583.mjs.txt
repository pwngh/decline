/**
 * ISO 8583:1987 ASCII field 39 response decoder.
 *
 * Interprets field 39 locally with the Decline catalog and preserves
 * the two-character response code.
 */

// ISO 8583 decoder profile
//
// Catalog profile   iso8583tool-spec87ascii
// Response field    DE39, as an exact two-character string
// Reference         https://pwngh.github.io/decline/providers/iso8583.html

// Offline test values
//
// Approval           00
// Partial approval   10
// Do not honor       05

import { decline } from "@pwngh/decline";

/**
 * @typedef {object} GatewayResult
 * @property {boolean} ok
 * @property {string} outcome
 * @property {string | null} reason
 * @property {string | null} nextStep
 * @property {boolean} retireCard
 * @property {boolean} reverifyCard
 * @property {boolean} stopRecurring
 * @property {import("@pwngh/decline").Signal[]} signals
 * @property {import("@pwngh/decline").Source[]} sources
 * @property {string | null} catalogVersion
 */

/**
 * Interpret a decoded gateway reply.
 * @returns {GatewayResult}
 */
export function normalize(body, status = 200) {
  let report;
  try {
    if (body && typeof body === "object" && !Array.isArray(body)) {
      report = decline.inspect({
        processor: "iso8583",
        operation: "response1987",
        response: body,
      });
    }
  } catch {
    // Keep malformed or unsupported replies unresolved.
  }

  const signals = report?.signals ?? [];
  const row = report?.primary;
  const success = Number.isInteger(status) && status >= 200 && status < 300;
  const reason = row?.reason ?? null;
  let outcome = "unresolved";
  if (!success) {
    outcome = status ? "http_error" : "transport_error";
  } else if (
    reason === "approved" ||
    reason === "partial_approval" ||
    reason === "held_for_review"
  ) {
    outcome = reason;
  } else if (
    reason === "do_not_honor" ||
    row?.errorKind === "issuer_decline" ||
    row?.errorKind === "payment_decline"
  ) {
    outcome = "declined";
  }

  return {
    ok: outcome === "approved",
    outcome,
    reason,
    nextStep: row?.baseAction ?? null,
    retireCard: success && row?.cardStatus === "retire",
    reverifyCard: success && row?.cardStatus === "reverify",
    stopRecurring:
      success &&
      signals.some(({ result }) => result?.baseAction === "stop_recurring"),
    signals,
    sources: row?.sources ?? [],
    catalogVersion:
      row?.dataVersion ??
      signals.find(({ result }) => result?.dataVersion)?.result.dataVersion ??
      null,
  };
}

/**
 * Apply Visa Table 7-2 to a proposed resubmission after a Visa decline.
 * Supply the Visa response code, or the category the acquirer reported, and the applicable rules edition.
 * Count prior reattempts in the applicable 30-day window before the proposed one.
 * A null result means this example cannot establish a prohibition.
 */
export function visaReattemptLimit(context) {
  if (
    context?.network !== "visa" ||
    context.rulesEdition !== "2026-10-24" ||
    context.sameCredential !== true ||
    context.mobilityOrTransport !== false ||
    !["authorization", "account_verification"].includes(context.requestType)
  ) {
    return null;
  }

  const category =
    context.category ??
    decline.visa.declineResponse({ responseCode: context.responseCode })
      .networkDeclineCategory;
  let restriction;
  if (category === 1) {
    restriction = "same_credential_prohibited";
  } else if (
    [2, 3, 4].includes(category) &&
    Number.isSafeInteger(context.priorReattemptsIn30Days) &&
    context.priorReattemptsIn30Days >= 20
  ) {
    restriction = "reattempt_limit_reached";
  } else {
    return null;
  }
  return {
    restriction,
    rule: "0030640",
    edition: context.rulesEdition,
    source:
      "https://usa.visa.com/dam/VCOM/download/about-visa/visa-rules-public.pdf#page=547",
  };
}

export class ISO8583Client {
  response(fields) {
    return normalize(fields);
  }
}
