// https://developer.squareup.com/reference/square/payments-api
// Supply provider-ready request fields and credentials from the calling application.
import { decline } from "@pwngh/decline";

/** @typedef {{ok:boolean, outcome:string, reason:string|null, nextStep:string|null,
 * retireCard:boolean, reverifyCard:boolean, stopRecurring:boolean, signals:Array,
 * sources:Array, catalogVersion:string|null}} GatewayResult */

/** Interpret a decoded gateway reply independently of transport. @returns {GatewayResult} */
export function normalize(body, status = 200) {
  let report;
  let state;
  try {
    if (body && typeof body === "object" && !Array.isArray(body)) {
      const reply = body.body ?? body;
      report = decline.inspect({ processor: "square", operation: "error", response: reply });
      if (!reply.errors?.length) {
        if (reply.payment?.status === "COMPLETED") state = "approved";
        if (reply.payment?.status === "APPROVED") state = "authorized";
        if (reply.payment?.status === "CANCELED") state = "canceled";
        if (reply.refund?.status === "COMPLETED") state = "refunded";
      }
    }
  } catch { /* Malformed or unsupported response. */ }
  const signals = report?.signals ?? [];
  const row = report?.primary;
  const success = Number.isInteger(status) && status >= 200 && status < 300;
  const reason = row?.reason ?? null;
  const outcome = !success ? (status ? "http_error" : "transport_error") :
    state ?? (reason === "approved" ? "approved" :
      reason === "held_for_review" ? "held_for_review" :
      row?.errorKind === "issuer_decline" || row?.errorKind === "payment_decline" ? "declined" : "unresolved");
  return {
    ok: outcome === "approved", outcome, reason, nextStep: row?.baseAction ?? null,
    retireCard: success && row?.cardStatus === "retire",
    reverifyCard: success && row?.cardStatus === "reverify",
    stopRecurring: success && signals.some(s => s.result?.baseAction === "stop_recurring"),
    signals, sources: row?.sources ?? [],
    catalogVersion: row?.dataVersion ?? signals.find(s => s.result?.dataVersion)?.result.dataVersion ?? null,
  };
}

export class SquareClient {
  #base;
  #headers;
  #transport;

  constructor({ baseUrl, headers = {}, transport = fetch }) {
    this.#base = new URL(baseUrl);
    if (this.#base.protocol !== "https:" || this.#base.username || this.#base.password) {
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
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) return Promise.resolve(normalize(null, 0));
    return this.#request("POST", `/v2/payments/${encodeURIComponent(id)}/complete`, payload);
  }

  cancel(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) return Promise.resolve(normalize(null, 0));
    return this.#request("POST", `/v2/payments/${encodeURIComponent(id)}/cancel`, payload);
  }

  refund(payload) {
    return this.#request("POST", "/v2/refunds", payload);
  }

  async #request(method, path, payload) {
    try {
      const url = new URL(path, this.#base);
      if (url.origin !== this.#base.origin || url.username || url.password) return normalize(null, 0);
      const response = await this.#transport(url, {
        method, redirect: "error", signal: AbortSignal.timeout(15000),
        headers: { "content-type": "application/json", ...this.#headers },
        body: payload == null ? undefined : JSON.stringify(payload),
      });
      let body;
      try { body = await response.json(); } catch { body = null; }
      return normalize(body, response.status);
    } catch {
      return normalize(null, 0);
    }
  }
}
