/**
 * Access Worldpay Card Payments v7 example.
 *
 * Sends payment requests and follows settlement and refund actions
 * on the configured Worldpay host.
 * Supply gateway credentials and request fields from the calling app.
 */

// Access Worldpay Card Payments endpoints
//
// Try          https://try.access.worldpay.com
// Production   https://access.worldpay.com
// Media type   application/vnd.worldpay.payments-v7+json
// Reference    https://docs.worldpay.com/access/products/card-payments

// Try environment testing
//
// Test scenarios   Use Card Payments test values for the requested outcome.
// Reference        https://docs.worldpay.com/access/products/card-payments/testing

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
export function normalize(body, status = 200, operation = "payment") {
  let report;
  try {
    if (
      operation !== "orchestratedPayment" &&
      body &&
      typeof body === "object" &&
      !Array.isArray(body)
    ) {
      report = decline.inspect({
        processor: "worldpay",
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
  } else if (operation === "orchestratedPayment") {
    if (body?.outcome === "3dsChallenged") {
      outcome = "authentication_required";
    }
    if (body?.outcome === "sentForSettlement") {
      outcome = "pending";
    }
  } else if (declined) {
    outcome = "declined";
  } else if (operation === "settle" || operation === "refund") {
    const events =
      body?._links?.["cardPayments:events"] ??
      body?._links?.["payments:events"];
    if (
      status === 202 &&
      typeof events?.href === "string" &&
      events.href.trim() &&
      !("outcome" in body) &&
      !("errorName" in body) &&
      !("errors" in body)
    ) {
      outcome = "accepted";
    }
  } else if (
    reason === "payment_pending" ||
    (body?.outcome === undefined && body?.lastEvent === "sentForSettlement")
  ) {
    outcome = "pending";
  } else if (reason === "approved" || reason === "held_for_review") {
    outcome = reason;
  }

  return {
    ok: outcome === "approved",
    outcome,
    reason,
    nextStep:
      outcome === "authentication_required"
        ? "complete_authentication"
        : (row?.baseAction ?? null),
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

export class WorldpayClient {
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
    return this.#request(
      "POST",
      "/cardPayments/customerInitiatedTransactions",
      payload,
    );
  }

  settle(url, payload) {
    return this.#request("POST", url, payload, "settle");
  }

  refund(url, payload) {
    return this.#request("POST", url, payload, "refund");
  }

  async #request(method, path, payload, operation = "payment") {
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
          accept: "application/vnd.worldpay.payments-v7+json",
          "content-type": "application/vnd.worldpay.payments-v7+json",
          ...this.#headers,
        },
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
