// https://docs.fiserv.dev/public/reference/submitsecondarytransaction
// Supply provider-ready request fields and credentials from the calling application.
import { decline } from "@pwngh/decline";

/** @typedef {{ok:boolean, outcome:string, reason:string|null, nextStep:string|null,
 * retireCard:boolean, reverifyCard:boolean, stopRecurring:boolean, signals:Array,
 * sources:Array, catalogVersion:string|null}} GatewayResult */

/** Interpret a decoded gateway reply independently of transport. @returns {GatewayResult} */
export function normalize(body, status = 200) {
  let report;
  try {
    if (body && typeof body === "object" && !Array.isArray(body)) {
      report = decline.inspect({ processor: "fiserv", operation: "payment", response: body });
    }
  } catch { /* Malformed or unsupported response. */ }
  const signals = report?.signals ?? [];
  const row = report?.primary;
  const success = Number.isInteger(status) && status >= 200 && status < 300;
  const reason = row?.reason ?? null;
  const conflictingApproval = reason === "approved" && (
      (Object.hasOwn(body, "transactionResult") && body.transactionResult !== "APPROVED") ||
      (Object.hasOwn(body, "transactionState") && !["AUTHORIZED", "CAPTURED", "SETTLED"].includes(body.transactionState))
  );
  const outcome = !success ? (status ? "http_error" : "transport_error") :
    conflictingApproval ? "unresolved" : (reason === "approved" ? "approved" :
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

export class FiservClient {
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
    return this.#request("POST", `payments/${encodeURIComponent(id)}`, { ...payload, requestType: "PostAuthTransaction" });
  }

  void(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) return Promise.resolve(normalize(null, 0));
    return this.#request("POST", `payments/${encodeURIComponent(id)}`, { ...payload, requestType: "VoidTransaction" });
  }

  refund(id, payload) {
    if (typeof id !== "string" || !/^[A-Za-z0-9_-]+$/.test(id)) return Promise.resolve(normalize(null, 0));
    return this.#request("POST", `payments/${encodeURIComponent(id)}`, { ...payload, requestType: "ReturnTransaction" });
  }

  // Commerce Hub uses a separate wire profile. Supply its own signed transport or headers.
  commerceHub(operation, payload) {
    const route = { charge: "charges", capture: "charges", void: "cancels", refund: "refunds" };
    if (!Object.hasOwn(route, operation)) return Promise.resolve(normalize(null, 0));
    if (operation === "capture") {
      payload = { ...payload, transactionDetails: { ...payload?.transactionDetails, captureFlag: true } };
    }
    return this.#request("POST", "payments/v1/" + route[operation], payload, false);
  }

  async #request(method, path, payload, ipg = true) {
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
      return normalize(ipg ? body : null, response.status);
    } catch {
      return normalize(null, 0);
    }
  }
}
