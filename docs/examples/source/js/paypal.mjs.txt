/**
 * PayPal Orders v2, Payments v2 refunds and Payflow decoding.
 *
 * Sends Orders and Payments requests and decodes Payflow NVP
 * responses separately with the local Decline catalog.
 * Supply gateway credentials and request fields from the calling app.
 */

// PayPal REST API endpoints
//
// Sandbox      https://api-m.sandbox.paypal.com
// Production   https://api-m.paypal.com
// Orders v2    https://developer.paypal.com/api/orders/v2/

// Sandbox negative testing
//
// Request header   PayPal-Mock-Response: {"mock_application_codes":"DUPLICATE_INVOICE_ID"}
// Reference        https://developer.paypal.com/negative-testing/request-headers/

import { request as httpsRequest } from "node:https";
import { decline, lookup } from "@pwngh/decline";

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
export function normalize(body, status = 200, operation = "order") {
  let report;

  try {
    if (body && typeof body === "object" && !Array.isArray(body)) {
      if (Array.isArray(body.details)) {
        report = decline.inspect({
          processor: "paypal",
          operation: "captureError",
          response: body,
        });
      } else if (Array.isArray(body.purchase_units)) {
        report = decline.inspect({
          processor: "paypal",
          operation: "order",
          response: body,
        });
      }
    }
  } catch {
    // Keep malformed or unsupported replies unresolved.
  }

  const signals = report?.signals ?? [];
  const row = report?.primary;
  const success = Number.isInteger(status) && status >= 200 && status < 300;
  const reason = row?.reason ?? null;
  const businessError =
    [400, 402, 422].includes(status) && Array.isArray(body?.details);
  const usable = success || businessError;
  let outcome = status ? "http_error" : "transport_error";
  if (usable) {
    outcome = success ? "unresolved" : "http_error";
    if (
      row?.errorKind === "issuer_decline" ||
      row?.errorKind === "payment_decline"
    ) {
      outcome = "declined";
    } else if (reason === "payer_action_required") {
      outcome = "payer_action_required";
    } else if (success && reason === "approved") {
      outcome = "approved";
    } else if (success && reason === "held_for_review") {
      outcome = "held_for_review";
    } else if (
      success &&
      operation === "refund" &&
      !report &&
      typeof body?.id === "string" &&
      body.id.trim()
    ) {
      if (body.status === "COMPLETED") {
        outcome = "refunded";
      }
      if (body.status === "PENDING") {
        outcome = "pending";
      }
    }
  }

  return {
    ok: outcome === "approved" || outcome === "refunded",
    outcome,
    reason,
    nextStep: row?.baseAction ?? null,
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

export class PayPalClient {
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

  createOrder(payload) {
    return this.#request("POST", "/v2/checkout/orders", payload);
  }

  capture(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) {
      return Promise.resolve(normalize(null, 0));
    }
    return this.#request(
      "POST",
      `/v2/checkout/orders/${encodeURIComponent(id)}/capture`,
      payload,
    );
  }

  refund(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) {
      return Promise.resolve(normalize(null, 0));
    }
    return this.#request(
      "POST",
      `/v2/payments/captures/${encodeURIComponent(id)}/refund`,
      payload,
      "refund",
    );
  }

  async #request(method, path, payload, operation = "order") {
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
      return normalize(body, response.status, operation);
    } catch {
      return normalize(null, 0);
    }
  }
}

/** Payflow's RESULT belongs to the NVP gateway profile, independently of Orders v2. */
export function payflow(raw) {
  const code =
    typeof raw === "string"
      ? new URLSearchParams(raw).get("RESULT")
      : raw?.RESULT;
  return lookup({
    processor: "paypal",
    api: "payflow-gateway",
    field: "RESULT",
    code,
  });
}
