/**
 * Fiserv IPG REST and Commerce Hub payment examples.
 *
 * Handles IPG authorizations and secondary transactions alongside
 * Commerce Hub charges, cancellations and refunds.
 * Supply gateway credentials and request fields from the calling app.
 */

// Fiserv IPG REST and Commerce Hub
//
// IPG base URL        Use the REST gateway URL assigned to your store.
// IPG reference       https://docs.fiserv.dev/public/reference/submitsecondarytransaction
// Commerce Hub cert   https://cert.api.fiservapps.com/ch/
// Commerce Hub live   https://connect.fiservapis.com/ch/

// Certification testing
//
// Commerce Hub       Use cert credentials and request signing supplied by your app.
// Charge simulator   https://commercehub.fiserv.com/api-reference/commercehub/charges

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

// A successful IPG void describes the reversal, independent of the original authorization.
// https://docs.fiserv.dev/public/docs/response-handling-restapi
function paymentOutcome(body, row, operation) {
  if (
    body?.transactionResult === "APPROVED" &&
    body.transactionState === "VOIDED"
  ) {
    return "voided";
  }
  if (row?.reason === "approved") {
    if (operation === "void") {
      return "unresolved";
    }
    if (
      Object.hasOwn(body, "transactionResult") &&
      body.transactionResult !== "APPROVED"
    ) {
      return "unresolved";
    }
    if (
      Object.hasOwn(body, "transactionState") &&
      !["AUTHORIZED", "CAPTURED", "SETTLED"].includes(body.transactionState)
    ) {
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
export function normalize(body, status = 200, operation = "payment") {
  let report;
  try {
    if (body && typeof body === "object" && !Array.isArray(body)) {
      report = decline.inspect({
        processor: "fiserv",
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
  const failure = status ? "http_error" : "transport_error";
  const outcome = usable ? paymentOutcome(body, row, operation) : failure;
  return {
    ok: operation === "void" ? outcome === "voided" : outcome === "approved",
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

// https://commercehub.fiserv.com/docs/commercehub/Active/home
function commerceHubResult(body, status, operation) {
  const result = normalize(null, status);
  if (!Number.isInteger(status) || status < 200 || status >= 300) {
    return result;
  }
  const state = body?.gatewayResponse?.transactionState;
  if (operation === "void" && state === "CANCELLED") {
    return { ...result, ok: true, outcome: "voided" };
  }
  if (operation === "refund" && state === "CAPTURED") {
    return { ...result, ok: true, outcome: "refunded" };
  }
  if (operation === "charge" && state === "AUTHORIZED") {
    return { ...result, ok: true, outcome: "approved" };
  }
  if (
    (operation === "capture" || operation === "charge") &&
    state === "CAPTURED"
  ) {
    return { ...result, ok: true, outcome: "captured" };
  }
  return result;
}

export class FiservClient {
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
    return this.#request("POST", `payments/${encodeURIComponent(id)}`, {
      ...payload,
      requestType: "PostAuthTransaction",
    });
  }

  void(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) {
      return Promise.resolve(normalize(null, 0));
    }
    return this.#request(
      "POST",
      `payments/${encodeURIComponent(id)}`,
      { ...payload, requestType: "VoidTransaction" },
      "void",
    );
  }

  refund(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) {
      return Promise.resolve(normalize(null, 0));
    }
    return this.#request("POST", `payments/${encodeURIComponent(id)}`, {
      ...payload,
      requestType: "ReturnTransaction",
    });
  }

  // Commerce Hub uses a separate wire profile. Supply its own signed transport or headers.
  commerceHub(operation, payload) {
    const route = {
      charge: "charges",
      capture: "charges",
      void: "cancels",
      refund: "refunds",
    };
    if (!Object.hasOwn(route, operation)) {
      return Promise.resolve(normalize(null, 0));
    }
    if (operation === "capture") {
      payload = {
        ...payload,
        transactionDetails: {
          ...payload?.transactionDetails,
          captureFlag: true,
        },
      };
    }
    return this.#request(
      "POST",
      "payments/v1/" + route[operation],
      payload,
      "commerceHub",
      operation,
    );
  }

  async #request(method, path, payload, operation = "payment", hubOperation) {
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
      if (hubOperation) {
        return commerceHubResult(body, response.status, hubOperation);
      }
      return normalize(body, response.status, operation);
    } catch {
      return normalize(null, 0);
    }
  }
}
