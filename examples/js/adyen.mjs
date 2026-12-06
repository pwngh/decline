// https://docs.adyen.com/api-explorer/Checkout/72/overview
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
      report = decline.inspect({ processor: "adyen", operation: "payment", response: body });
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

export class AdyenClient {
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

  details(payload) {
    return this.#request("POST", "payments/details", payload);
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

/** Call after host verification. Keep each notification scoped to its own payment. */
export function authorisations(body) {
  if (!Array.isArray(body?.notificationItems)) return [];
  return body.notificationItems.flatMap(item => {
    const event = item?.NotificationRequestItem;
    if (event?.eventCode !== "AUTHORISATION") return [];
    const outcome = event.success === "true" ? "approved" : event.success === "false" ? "declined" : "unresolved";
    return [{ ...normalize(null), ok: outcome === "approved", outcome }];
  });
}
