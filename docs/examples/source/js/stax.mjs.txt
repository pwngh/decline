/**
 * Stax charges, captures, voids and refunds.
 *
 * Sends Stax transaction requests and interprets transaction replies
 * with the local Decline catalog.
 * Supply gateway credentials and request fields from the calling app.
 */

// Stax API endpoint
//
// Sandbox and live   https://apiprod.fattlabs.com/
// Environment        Supply the sandbox API key to use the test gateway.
// Reference          https://docs.staxpayments.com/reference/transactions

// Sandbox testing
//
// Card decline       4111111111111129 for a $201.00 test charge.
// Environment setup   https://docs.staxpayments.com/docs/test-environments
// Cards and ACH       https://docs.staxpayments.com/docs/sandbox-workflow-testing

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
export function normalize(body, status = 200, operation = "transaction") {
  let report;
  try {
    if (body && typeof body === "object" && !Array.isArray(body)) {
      report = decline.inspect({
        processor: "stax",
        operation: "transaction",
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
  const knownFailure =
    reason === "outcome_unconfirmed" ||
    reason === "transaction_unsuccessful" ||
    reason === "transaction_pending";
  if (knownFailure && (success || [400, 402, 422].includes(status))) {
    if (reason === "transaction_unsuccessful") {
      outcome = "failed";
    }
    if (reason === "transaction_pending") {
      outcome = "pending";
    }
  } else if (!usable) {
    outcome = status ? "http_error" : "transport_error";
  } else if (
    operation === "capture" &&
    reason === "processing_complete" &&
    body?.success === true &&
    (body?.status === undefined || body.status === "SUCCESS") &&
    [1, true].includes(body?.is_captured)
  ) {
    outcome = "captured";
  } else if (declined) {
    outcome = "declined";
  } else if (reason === "approved" || reason === "held_for_review") {
    outcome = reason;
  }

  return {
    ok: outcome === "approved" || outcome === "captured",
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

export class StaxClient {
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

  charge(payload) {
    return this.#request("POST", "/charge", payload);
  }

  capture(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) {
      return Promise.resolve(normalize(null, 0));
    }
    return this.#request(
      "POST",
      `/transaction/${encodeURIComponent(id)}/capture`,
      payload,
      "capture",
    );
  }

  void(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) {
      return Promise.resolve(normalize(null, 0));
    }
    return this.#request(
      "POST",
      `/transaction/${encodeURIComponent(id)}/void`,
      payload,
    );
  }

  refund(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) {
      return Promise.resolve(normalize(null, 0));
    }
    return this.#request(
      "POST",
      `/transaction/${encodeURIComponent(id)}/refund`,
      payload,
    );
  }

  async #request(method, path, payload, operation = "transaction") {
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
