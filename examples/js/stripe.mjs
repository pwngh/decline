/**
 * Stripe PaymentIntents, refunds and payment failure events.
 *
 * Sends PaymentIntent or refund requests and interprets parsed
 * Stripe replies and events with the local Decline catalog.
 * Supply gateway credentials and request fields from the calling app.
 */

// Stripe API endpoint
//
// Sandbox and live   https://api.stripe.com
// Environment        Use a sandbox API key for test requests.
// Reference          https://docs.stripe.com/api/payment_intents

// Sandbox test values
//
// PaymentMethod    pm_card_visa for API test code
// Visa test card   4242424242424242 for an interactive payment form
// Test scenarios   https://docs.stripe.com/testing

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

/**
 * Interpret a decoded gateway reply.
 * @returns {GatewayResult}
 */
export function normalize(body, status = 200) {
  let report;
  let state;
  let stateAction;
  let currentAttempt = false;
  try {
    if (body && typeof body === "object" && !Array.isArray(body)) {
      const failedEvent = body.type === "payment_intent.payment_failed";
      const intent = failedEvent ? body.data?.object : body;
      if (intent?.object === "payment_intent" || body.error) {
        currentAttempt =
          intent?.object !== "payment_intent" ||
          intent.status === "requires_payment_method" ||
          (failedEvent && intent.status == null);
        // Some event handlers supply only the event type and the decoded intent.
        const intentOnly =
          failedEvent &&
          !Object.hasOwn(body, "object") &&
          !Object.hasOwn(body, "error") &&
          !Object.hasOwn(body, "last_payment_error");
        report = decline.inspect({
          processor: "stripe",
          operation: "error",
          response: intentOnly ? intent : body,
        });
      }
      if (
        intent?.object === "payment_intent" &&
        intent.status === "succeeded"
      ) {
        state = "approved";
      }
      if (
        intent?.object === "payment_intent" &&
        intent.status === "processing"
      ) {
        state = "pending";
      }
      if (
        intent?.object === "payment_intent" &&
        intent.status === "requires_action"
      ) {
        // Some methods issue vouchers or bank-transfer instructions instead of a 3DS challenge.
        const action = intent.next_action?.type;
        const methods = intent.payment_method_types;
        const cardOnly =
          Array.isArray(methods) &&
          methods.length === 1 &&
          methods[0] === "card";
        const authentication =
          action === "use_stripe_sdk" ||
          (cardOnly && (!action || action === "redirect_to_url"));
        state = authentication
          ? "authentication_required"
          : "payer_action_required";
        stateAction = authentication
          ? "complete_authentication"
          : "inspect_response";
      }
      if (body.object === "refund" && body.status === "succeeded") {
        state = "refunded";
      }
    }
  } catch {
    // Keep malformed or unsupported replies unresolved.
  }

  const signals = report?.signals ?? [];
  const row = report?.primary;
  const success = Number.isInteger(status) && status >= 200 && status < 300;
  const type = body?.error?.type;
  const hasDeclineCode =
    !type &&
    row?.field === "error.decline_code" &&
    Boolean(row.sources?.length);
  const cardError =
    [400, 402, 422].includes(status) &&
    (type === "card_error" || hasDeclineCode);
  const currentError = !state && (success || cardError);
  const declined =
    row?.errorKind === "issuer_decline" || row?.errorKind === "payment_decline";

  let outcome = state ?? "unresolved";
  if (!success) {
    const failure = status ? "http_error" : "transport_error";
    outcome = cardError && declined ? "declined" : failure;
  } else if (!state && declined) {
    outcome = "declined";
  } else if (!state && row?.reason === "held_for_review") {
    outcome = "held_for_review";
  }

  // A current payment state takes precedence over a past failure.
  const hasCurrentState = success && state != null;
  const stateReason = stateAction ? state : null;
  const reason = hasCurrentState ? stateReason : (row?.reason ?? null);
  const nextStep = hasCurrentState
    ? (stateAction ?? null)
    : (row?.baseAction ?? null);
  const sources = hasCurrentState ? [] : (row?.sources ?? []);
  const stopPayment =
    currentAttempt &&
    currentError &&
    signals.some(
      ({ field, result }) =>
        field === "error.advice_code" && result?.baseAction === "stop",
    );

  return {
    ok: outcome === "approved",
    outcome,
    reason,
    nextStep: stopPayment ? "stop" : nextStep,
    retireCard: currentError && row?.cardStatus === "retire",
    reverifyCard: currentError && row?.cardStatus === "reverify",
    stopRecurring:
      currentError &&
      signals.some(({ result }) => result?.baseAction === "stop_recurring"),
    signals,
    sources,
    catalogVersion:
      row?.dataVersion ??
      signals.find(({ result }) => result?.dataVersion)?.result.dataVersion ??
      null,
  };
}

export class StripeClient {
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

  createPaymentIntent(payload) {
    return this.#request("POST", "/v1/payment_intents", payload);
  }

  confirmPaymentIntent(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) {
      return Promise.resolve(normalize(null, 0));
    }
    return this.#request(
      "POST",
      `/v1/payment_intents/${encodeURIComponent(id)}/confirm`,
      payload,
    );
  }

  refund(payload) {
    return this.#request("POST", "/v1/refunds", payload);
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
        headers: {
          "content-type": "application/x-www-form-urlencoded",
          ...this.#headers,
        },
        body: payload == null ? undefined : new URLSearchParams(payload),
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
