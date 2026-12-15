/**
 * Adyen Checkout v72 payments and authorization notifications.
 *
 * Submits payments and payment details, then interprets replies and
 * parsed AUTHORISATION notifications with the local Decline catalog.
 * Supply gateway credentials and request fields from the calling app.
 */

// Adyen Checkout v72 endpoints
//
// Sandbox      https://checkout-test.adyen.com/v72/
// Production   https://{prefix}-checkout-live.adyenpayments.com/checkout/v72/
// Reference    https://docs.adyen.com/api-explorer/Checkout/72/overview

// Sandbox cards and verification
//
// Visa test card   4111111111111111  Expiry 03/2030  CVC 737
// CVC result 4     Use CVC 004 to simulate a missing required verification code.
// CVC tests        https://docs.adyen.com/development-resources/testing/result-codes/cvc-cvv-cid-result-codes
// Test cards       https://docs.adyen.com/development-resources/test-cards-and-credentials/test-card-numbers/

import { request as httpsRequest } from "node:https";
import { decline } from "@pwngh/decline";

// Use the runtime trust store and TLS groups, with no redirect or TLS 1.2 fallback.
function httpsTransport(url, { method, headers, body, signal }) {
  return new Promise((resolve, reject) => {
    const request = httpsRequest(
      url,
      {
        method,
        headers,
        signal,
        agent: false,
        minVersion: "TLSv1.3",
        rejectUnauthorized: true,
      },
      async (response) => {
        try {
          if ([301, 302, 303, 307, 308].includes(response.statusCode)) {
            response.destroy();
            throw new Error("Gateway redirect");
          }
          const chunks = [];
          for await (const chunk of response) {
            chunks.push(chunk);
          }
          const bytes = Buffer.concat(chunks);
          resolve({
            status: response.statusCode,
            json: () => JSON.parse(bytes.toString("utf8")),
          });
        } catch (error) {
          reject(error);
        }
      },
    );
    request.once("error", reject);
    request.end(body == null ? undefined : String(body));
  });
}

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

// Exact Adyen labels from https://docs.adyen.com/development-resources/refusal-reasons/
// Acquirer-specific text and numeric prefixes alone do not identify an Adyen refusal code.
const refusalCodes = new Map([
  ["Refused", "2"],
  ["Referral", "3"],
  ["Acquirer Error", "4"],
  ["Blocked Card", "5"],
  ["Expired Card", "6"],
  ["Invalid Amount", "7"],
  ["Invalid Card Number", "8"],
  ["Issuer Unavailable", "9"],
  ["Not supported", "10"],
  ["3D Not Authenticated", "11"],
  ["Not enough balance", "12"],
  ["Acquirer Fraud", "14"],
  ["Cancelled", "15"],
  ["Shopper Cancelled", "16"],
  ["Invalid Pin", "17"],
  ["Pin tries exceeded", "18"],
  ["Pin validation not possible", "19"],
  ["FRAUD", "20"],
  ["Not Submitted", "21"],
  ["FRAUD-CANCELLED", "22"],
  ["Transaction Not Permitted", "23"],
  ["CVC Declined", "24"],
  ["Restricted Card", "25"],
  ["Revocation Of Auth", "26"],
  ["Declined Non Generic", "27"],
  ["Withdrawal amount exceeded", "28"],
  ["Withdrawal count exceeded", "29"],
  ["Issuer Suspected Fraud", "31"],
  ["AVS Declined", "32"],
  ["Card requires online pin", "33"],
  ["No checking account available on Card", "34"],
  ["No savings account available on Card", "35"],
  ["Mobile pin required", "36"],
  ["Contactless fallback", "37"],
  ["Authentication required", "38"],
  ["RReq not received from DS", "39"],
  ["Current AID is in Penalty Box", "40"],
  ["CVM Required Restart Payment", "41"],
  ["3DS Authentication Error", "42"],
  ["Transaction blocked by Adyen to prevent excessive retry fees", "46"],
  ["Token Revoked", "50"],
]);

/**
 * Interpret a decoded gateway reply.
 * @returns {GatewayResult}
 */
export function normalize(body, status = 200) {
  let report;

  try {
    if (body && typeof body === "object" && !Array.isArray(body)) {
      report = decline.inspect({
        processor: "adyen",
        operation: "payment",
        response: body,
      });
    }
  } catch {
    /* Malformed or unsupported response. */
  }
  return paymentResult(report, status, body?.resultCode === "Refused");
}

function paymentResult(report, status, refused) {
  const signals = report?.signals ?? [];
  const refusal = signals.find(
    (signal) => signal.field === "refusalReasonCode",
  )?.result;
  const row =
    refused && refusal?.sources?.length && refusal.code !== "0"
      ? refusal
      : report?.primary;
  const reason = row?.reason ?? null;
  const success = Number.isInteger(status) && status >= 200 && status < 300;
  let outcome = "unresolved";
  const refusalReply = refused && (success || [400, 402, 422].includes(status));
  if (refusalReply) {
    outcome = "declined";
  } else if (!success) {
    outcome = status ? "http_error" : "transport_error";
  } else if (reason === "approved") {
    outcome = "approved";
  } else if (reason === "held_for_review") {
    outcome = "held_for_review";
  }

  return {
    ok: outcome === "approved",
    outcome,
    reason,
    nextStep: row?.baseAction ?? null,
    retireCard: refusalReply && row?.cardStatus === "retire",
    reverifyCard:
      refusalReply &&
      (row?.cardStatus === "reverify" || row?.baseAction === "reverify_card"),
    stopRecurring: refusalReply && row?.baseAction === "stop_recurring",
    signals,
    sources: row?.sources ?? [],
    catalogVersion:
      row?.dataVersion ??
      signals.find(({ result }) => result?.dataVersion)?.result.dataVersion ??
      null,
  };
}

export class AdyenClient {
  #base;
  #headers;
  #transport;

  constructor({ baseUrl, headers = {}, transport = httpsTransport }) {
    this.#base = new URL(baseUrl);
    if (
      this.#base.protocol !== "https:" ||
      this.#base.username ||
      this.#base.password
    ) {
      throw new TypeError("Supply an HTTPS gateway base URL.");
    }
    this.#base.pathname = this.#base.pathname.replace(/\/?$/, "/");
    this.#headers = headers;
    this.#transport = transport;
  }

  payment(payload) {
    return this.#request("POST", "payments", payload);
  }

  details(payload) {
    return this.#request("POST", "payments/details", payload);
  }

  async #request(method, path, payload) {
    try {
      const url = new URL(path, this.#base);
      if (url.origin !== this.#base.origin || url.username || url.password) {
        return normalize(null, 0);
      }
      const response = await this.#transport(url, {
        method,
        redirect: "error",
        signal: AbortSignal.timeout(15_000),
        headers: { "content-type": "application/json", ...this.#headers },
        body: payload == null ? undefined : JSON.stringify(payload),
      });
      let body;
      try {
        body = await response.json();
      } catch {
        body = null;
      }
      return normalize(body, response.status);
    } catch {
      return normalize(null, 0);
    }
  }
}

/** Call after host verification. Keep each notification scoped to its own payment. */
export function authorisations(body) {
  if (!Array.isArray(body?.notificationItems)) {
    return [];
  }
  return body.notificationItems.flatMap((item) => {
    const event = item?.NotificationRequestItem;
    if (event?.eventCode !== "AUTHORISATION") {
      return [];
    }
    if (event.success !== "false") {
      const approved = event.success === "true";
      return [
        {
          ...normalize(null),
          ok: approved,
          outcome: approved ? "approved" : "unresolved",
        },
      ];
    }

    // The reason on a successful authorisation can contain card details. Read it only on failure.
    const reason = typeof event.reason === "string" ? event.reason : null;
    const raw = event.additionalData?.refusalReasonRaw;
    const pair =
      typeof reason === "string" && /^(\d+)\s*:\s*(.+)$/.exec(reason);
    // For a numbered label require both halves to agree with Adyen’s published pair.
    const code =
      pair && refusalCodes.get(pair[2]) === pair[1]
        ? pair[1]
        : refusalCodes.get(reason);
    const report =
      code &&
      decline.inspect({
        processor: "adyen",
        operation: "payment",
        response: { refusalReasonCode: code },
      });
    return [
      {
        ...paymentResult(report, 200, true),
        webhookRefusal: {
          reason,
          refusalReasonRaw: typeof raw === "string" ? raw : null,
        },
      },
    ];
  });
}
