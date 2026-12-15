/**
 * J.P. Morgan Online Payments v2 example.
 *
 * Sends payments, captures and refunds and preserves separate merchant
 * advice when the reply includes it.
 * Supply gateway credentials and request fields from the calling app.
 */

// J.P. Morgan Online Payments v2
//
// Base URL    Use the Online Payments v2 URL for your onboarded environment.
// Reference   https://developer.payments.jpmorgan.com/docs/commerce/online-payments/capabilities/online-payments/how-to/auth-and-capture-payment

// US and Canada test data
//
// Partial approval   Mastercard 5555555555555565 with an amount above $70.
// Test matrix        https://developer.payments.jpmorgan.com/docs/commerce/online-payments/testing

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
 * @property {{ code: string, action: string | null } | null} merchantAdvice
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
        processor: "jpmorgan",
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
  const reason = row?.reason ?? null;
  let outcome = "unresolved";
  if (!usable) {
    outcome = status ? "http_error" : "transport_error";
  } else if (declined) {
    outcome = "declined";
  } else if (reason === "approved" || reason === "held_for_review") {
    outcome = reason;
  }

  // The Online Payments v2 additionalData schema distinguishes a stop from a recurring block.
  const advice = signals.find(
    (signal) =>
      signal.field ===
      "paymentMethodType.card.networkResponse.additionalData.merchantAdviceCode",
  )?.result;
  let merchantAdvice = null;
  if (outcome === "declined" && advice && "code" in advice && advice.code) {
    merchantAdvice = {
      code: advice.code,
      action: "baseAction" in advice ? advice.baseAction : null,
    };
  }

  return {
    merchantAdvice,
    ok: outcome === "approved",
    outcome,
    reason,
    nextStep: row?.baseAction ?? null,
    retireCard: usable && row?.cardStatus === "retire",
    reverifyCard: usable && row?.cardStatus === "reverify",
    stopRecurring: merchantAdvice?.action === "stop_recurring",
    signals,
    sources: row?.sources ?? [],
    catalogVersion:
      row?.dataVersion ??
      signals.find(({ result }) => result?.dataVersion)?.result.dataVersion ??
      null,
  };
}

export class JPMorganClient {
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

  capture(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) {
      return Promise.resolve(normalize(null, 0));
    }
    return this.#request(
      "POST",
      `payments/${encodeURIComponent(id)}/captures`,
      payload,
    );
  }

  refund(payload) {
    return this.#request("POST", "refunds", payload);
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
