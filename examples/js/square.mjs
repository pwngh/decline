/**
 * Square Payments and Refunds API example.
 *
 * Sends payment and refund requests and interprets parsed API or SDK
 * responses with the local Decline catalog.
 * Supply gateway credentials and request fields from the calling app.
 */

// Square API endpoints
//
// Sandbox      https://connect.squareupsandbox.com
// Production   https://connect.squareup.com
// Reference    https://developer.squareup.com/reference/square/payments-api

// Sandbox payment tokens
//
// Card payment   cnon:card-nonce-ok
// Card decline   cnon:card-nonce-declined
// Bad CVV        cnon:card-nonce-rejected-cvv
// Test values    https://developer.squareup.com/docs/devtools/sandbox/payments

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
  const reply = body?.body ?? body;
  const payment =
    reply?.type === "payment.updated"
      ? reply.data?.object?.payment
      : reply?.payment;
  const sourceType = payment?.source_type ?? payment?.sourceType;
  const card = payment?.card_details ?? payment?.cardDetails;
  const requestReport = decline.inspect({
    processor: "square",
    operation: "error",
    response: reply,
  });
  const requestSignals = requestReport.signals ?? [];
  const failed = payment?.status === "FAILED";
  const cardReport =
    failed && (!sourceType || sourceType === "CARD") && card
      ? decline.inspect({
          processor: "square",
          operation: "error",
          response: card,
        })
      : null;
  const cardSignals = (cardReport?.signals ?? []).map((signal) => ({
    ...signal,
    scope: "card_details",
  }));
  const signals = [...requestSignals, ...cardSignals];
  // Request and card errors describe different scopes. Preserve both when neither can decide alone.
  const row =
    requestSignals.length && cardSignals.length
      ? null
      : (cardReport?.primary ?? requestReport.primary);
  const declined =
    row?.errorKind === "issuer_decline" || row?.errorKind === "payment_decline";
  const success = Number.isInteger(status) && status >= 200 && status < 300;
  const actionable = success || [400, 402, 422].includes(status);
  const paymentError = declined && actionable;
  let outcome = "unresolved";
  if (paymentError) {
    outcome = "declined";
  } else if (!success) {
    outcome = status ? "http_error" : "transport_error";
  } else if (failed) {
    outcome = "failed";
  } else if (!reply?.errors?.length) {
    if (payment?.status === "COMPLETED") {
      outcome = "approved";
    }
    if (payment?.status === "APPROVED") {
      outcome = "authorized";
    }
    if (payment?.status === "CANCELED") {
      outcome = "canceled";
    }
    if (reply?.refund?.status === "COMPLETED") {
      outcome = "refunded";
    }
  }

  return {
    ok: outcome === "approved",
    outcome,
    reason: row?.reason ?? null,
    nextStep: row?.baseAction ?? null,
    retireCard: actionable && row?.cardStatus === "retire",
    reverifyCard: actionable && row?.cardStatus === "reverify",
    stopRecurring: actionable && row?.baseAction === "stop_recurring",
    signals,
    sources: row?.sources ?? [],
    catalogVersion:
      row?.dataVersion ??
      signals.find(({ result }) => result?.dataVersion)?.result.dataVersion ??
      null,
  };
}

export class SquareClient {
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

  createPayment(payload) {
    return this.#request("POST", "/v2/payments", payload);
  }

  complete(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) {
      return Promise.resolve(normalize(null, 0));
    }
    return this.#request(
      "POST",
      `/v2/payments/${encodeURIComponent(id)}/complete`,
      payload,
    );
  }

  cancel(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) {
      return Promise.resolve(normalize(null, 0));
    }
    return this.#request(
      "POST",
      `/v2/payments/${encodeURIComponent(id)}/cancel`,
      payload,
    );
  }

  refund(payload) {
    return this.#request("POST", "/v2/refunds", payload);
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
