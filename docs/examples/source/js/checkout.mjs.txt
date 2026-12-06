// https://api-reference.checkout.com/
// Supply provider-ready request fields and credentials from the calling application.
import { decline } from "@pwngh/decline";

/** @typedef {{ok:boolean, outcome:string, reason:string|null, nextStep:string|null,
 * retireCard:boolean, reverifyCard:boolean, stopRecurring:boolean, signals:Array,
 * sources:Array, catalogVersion:string|null}} GatewayResult */

// Checkout.com payment details can report capture before any top-level response_code is present.
// https://support.checkout.com/hc/en-us/articles/37223151583506-Understanding-your-payment-statuses
function paymentOutcome(body, row) {
  if (body?.approved === true && (!row || ["approved", "unknown"].includes(row.reason))) {
    if (body.status === "Captured") return "captured";
    if (body.status === "Partially Captured") return "partially_captured";
  }
  if (row?.reason === "approved") {
    if (Object.hasOwn(body, "approved") && body.approved !== true) return "unresolved";
    if (Object.hasOwn(body, "status") && body.status !== "Authorized") return "unresolved";
    return "approved";
  }
  if (row?.reason === "held_for_review") return "held_for_review";
  if (row?.errorKind === "issuer_decline" || row?.errorKind === "payment_decline") return "declined";
  return "unresolved";
}

/** Interpret a decoded gateway reply independently of transport. @returns {GatewayResult} */
export function normalize(body, status = 200) {
  let report;
  try {
    if (body && typeof body === "object" && !Array.isArray(body)) {
      report = decline.inspect({ processor: "checkout.com", operation: "payment", response: body });
    }
  } catch { /* Malformed or unsupported response. */ }
  const signals = report?.signals ?? [];
  const row = report?.primary;
  const success = Number.isInteger(status) && status >= 200 && status < 300;
  const reason = row?.reason ?? null;
  const outcome = success ? paymentOutcome(body, row) : (status ? "http_error" : "transport_error");
  return {
    ok: outcome === "approved" || outcome === "captured", outcome, reason, nextStep: row?.baseAction ?? null,
    retireCard: success && row?.cardStatus === "retire",
    reverifyCard: success && row?.cardStatus === "reverify",
    stopRecurring: success && signals.some(s => s.result?.baseAction === "stop_recurring"),
    signals, sources: row?.sources ?? [],
    catalogVersion: row?.dataVersion ?? signals.find(s => s.result?.dataVersion)?.result.dataVersion ?? null,
  };
}

export class CheckoutClient {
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

  payment(payload) {
    return this.#request("POST", "/payments", payload);
  }

  capture(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) return Promise.resolve(normalize(null, 0));
    return this.#request("POST", `/payments/${encodeURIComponent(id)}/captures`, payload);
  }

  void(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) return Promise.resolve(normalize(null, 0));
    return this.#request("POST", `/payments/${encodeURIComponent(id)}/voids`, payload);
  }

  refund(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) return Promise.resolve(normalize(null, 0));
    return this.#request("POST", `/payments/${encodeURIComponent(id)}/refunds`, payload);
  }

  details(id) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) return Promise.resolve(normalize(null, 0));
    return this.#request("GET", `/payments/${encodeURIComponent(id)}`, null);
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
