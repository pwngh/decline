/**
 * Checkout.com Payments API example.
 *
 * Submits payments and follow-up actions, reads payment details and
 * interprets responses with the local Decline catalog.
 * Supply gateway credentials and request fields from the calling app.
 */

// Checkout.com Payments API endpoints
//
// Sandbox      https://{prefix}.api.sandbox.checkout.com
// Production   https://{prefix}.api.checkout.com
// Base URLs    https://api-reference.checkout.com/description/base-urls

// Sandbox testing
//
// Decline          20014  Invalid card number
// Test scenarios   https://support.checkout.com/hc/en-us/articles/24416729620626-Common-response-codes-to-test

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

// Checkout.com payment details can report capture before any top-level response_code is present.
// https://support.checkout.com/hc/en-us/articles/37223151583506-Understanding-your-payment-statuses
function paymentOutcome(body, row, status, secondaryAction) {
  if (body?.status === "Pending" && row?.reason === "payment_pending") {
    return "pending";
  }
  if (
    secondaryAction &&
    status === 202 &&
    typeof body?.action_id === "string" &&
    body.action_id.trim() &&
    !(
      "approved" in body ||
      "response_code" in body ||
      "status" in body ||
      "error_codes" in body
    )
  ) {
    return "accepted";
  }
  if (
    body?.approved === true &&
    (!row || ["approved", "unknown"].includes(row.reason))
  ) {
    if (body.status === "Captured") {
      return "captured";
    }
    if (body.status === "Partially Captured") {
      return "partially_captured";
    }
  }
  if (row?.reason === "approved") {
    if (Object.hasOwn(body, "approved") && body.approved !== true) {
      return "unresolved";
    }
    if (Object.hasOwn(body, "status") && body.status !== "Authorized") {
      return "unresolved";
    }
    return "approved";
  }
  if (row?.reason === "held_for_review") {
    return "held_for_review";
  }
  if (
    row?.errorKind === "issuer_decline" ||
    row?.errorKind === "payment_decline"
  ) {
    return "declined";
  }
  return "unresolved";
}

/**
 * Interpret a decoded gateway reply.
 * @returns {GatewayResult}
 */
export function normalize(body, status = 200, secondaryAction = false) {
  let report;
  try {
    if (body && typeof body === "object" && !Array.isArray(body)) {
      report = decline.inspect({
        processor: "checkout.com",
        operation: "payment",
        response: body,
      });
    }
  } catch {
    // Keep malformed or unsupported replies unresolved.
  }

  const signals = report?.signals ?? [];
  const row = report?.primary;
  const success = Number.isInteger(status) && status >= 200 && status < 300;
  const declined =
    row?.errorKind === "issuer_decline" || row?.errorKind === "payment_decline";
  const usable = success || (declined && [400, 402, 422].includes(status));
  const stopPayment =
    usable &&
    !secondaryAction &&
    signals.some(
      ({ field, result }) =>
        field.startsWith("processing.") && result?.baseAction === "stop",
    );
  const reason = row?.reason ?? null;
  const failure = status ? "http_error" : "transport_error";
  const outcome = usable
    ? paymentOutcome(body, row, status, secondaryAction)
    : failure;

  return {
    ok: outcome === "approved" || outcome === "captured",
    outcome,
    reason,
    nextStep: stopPayment ? "stop" : (row?.baseAction ?? null),
    retireCard: usable && row?.cardStatus === "retire",
    reverifyCard: usable && row?.cardStatus === "reverify",
    stopRecurring:
      usable &&
      signals.some(({ result }) => result?.baseAction === "stop_recurring"),
    signals,
    sources: row?.sources ?? [],
    catalogVersion:
      row?.dataVersion ??
      signals.find(({ result }) => result?.dataVersion)?.result.dataVersion ??
      null,
  };
}

export class CheckoutClient {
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
    return this.#request("POST", "/payments", payload);
  }

  capture(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) {
      return Promise.resolve(normalize(null, 0));
    }
    return this.#request(
      "POST",
      `/payments/${encodeURIComponent(id)}/captures`,
      payload,
      true,
    );
  }

  void(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) {
      return Promise.resolve(normalize(null, 0));
    }
    return this.#request(
      "POST",
      `/payments/${encodeURIComponent(id)}/voids`,
      payload,
      true,
    );
  }

  refund(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) {
      return Promise.resolve(normalize(null, 0));
    }
    return this.#request(
      "POST",
      `/payments/${encodeURIComponent(id)}/refunds`,
      payload,
      true,
    );
  }

  details(id) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) {
      return Promise.resolve(normalize(null, 0));
    }
    return this.#request("GET", `/payments/${encodeURIComponent(id)}`, null);
  }

  async #request(method, path, payload, secondaryAction = false) {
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
      return normalize(body, response.status, secondaryAction);
    } catch {
      return normalize(null, 0);
    }
  }
}
