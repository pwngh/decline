// https://developer.payments.jpmorgan.com/docs/commerce/online-payments/capabilities/online-payments/how-to/auth-and-capture-payment
// Supply provider-ready request fields and credentials from the calling application.
import { decline } from "@pwngh/decline";

/** @typedef {{ok:boolean, outcome:string, reason:string|null, nextStep:string|null,
 * retireCard:boolean, reverifyCard:boolean, stopRecurring:boolean, signals:Array,
 * merchantAdvice:{code:string,action:string|null}|null, sources:Array, catalogVersion:string|null}} GatewayResult */

/** Interpret a decoded gateway reply independently of transport. @returns {GatewayResult} */
export function normalize(body, status = 200) {
  let report;
  try {
    if (body && typeof body === "object" && !Array.isArray(body)) {
      report = decline.inspect({ processor: "jpmorgan", operation: "payment", response: body });
    }
  } catch { /* Malformed or unsupported response. */ }
  const signals = report?.signals ?? [];
  const row = report?.primary;
  const success = Number.isInteger(status) && status >= 200 && status < 300;
  const declined = row?.errorKind === "issuer_decline" || row?.errorKind === "payment_decline";
  const usable = success || (declined && [400, 402, 422].includes(status));
  const reason = row?.reason ?? null;
  let outcome = "unresolved";
  if (!usable) outcome = status ? "http_error" : "transport_error";
  else if (declined) outcome = "declined";
  else if (reason === "approved" || reason === "held_for_review") outcome = reason;
  // The Online Payments v2 additionalData schema distinguishes a stop from a recurring block.
  const advice = body?.paymentMethodType?.card?.networkResponse?.additionalData?.merchantAdviceCode;
  let merchantAdvice = null;
  if (outcome === "declined" && typeof advice === "string" && /^[0-9]{2}$/.test(advice)) {
    const actions = { "03": "stop", "21": "stop_recurring" };
    merchantAdvice = { code: advice, action: actions[advice] ?? null };
  }
  return {
    merchantAdvice,
    ok: outcome === "approved", outcome, reason, nextStep: row?.baseAction ?? null,
    retireCard: usable && row?.cardStatus === "retire",
    reverifyCard: usable && row?.cardStatus === "reverify",
    stopRecurring: merchantAdvice?.action === "stop_recurring" ||
      (usable && signals.some(signal => signal.result?.baseAction === "stop_recurring")),
    signals, sources: row?.sources ?? [],
    catalogVersion: row?.dataVersion ?? signals.find(s => s.result?.dataVersion)?.result.dataVersion ?? null,
  };
}

export class JPMorganClient {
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
    return this.#request("POST", "payments", payload);
  }

  capture(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) return Promise.resolve(normalize(null, 0));
    return this.#request("POST", `payments/${encodeURIComponent(id)}/captures`, payload);
  }

  refund(payload) {
    return this.#request("POST", "refunds", payload);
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
