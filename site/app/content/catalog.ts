import type { Matched } from "@pwngh/decline";
import { CARD_STATUSES } from "./meanings.ts";

/** Providers in sidebar order, grouped by how an integration usually meets them. */
export const PROVIDER_GROUPS = {
  "Card Gateways": {
    "authorize.net": "Authorize.net",
    nmi: "NMI",
    usaepay: "USAePay",
    affinipay: "AffiniPay / LawPay",
    stax: "Stax",
  },
  "Payment Platforms": {
    stripe: "Stripe",
    square: "Square",
    paypal: "PayPal",
    braintree: "Braintree",
    "checkout.com": "Checkout.com",
  },
  Acquirers: {
    adyen: "Adyen",
    worldpay: "Worldpay",
    fiserv: "Fiserv",
    elavon: "Elavon",
    jpmorgan: "J.P. Morgan",
    nuvei: "Nuvei",
  },
  "Merchant Services": {
    clover: "Clover",
    heartland: "Heartland",
    quickbooks: "QuickBooks Payments",
  },
  "Bank Payments": {
    dwolla: "Dwolla",
    plaid: "Plaid",
    nacha: "Nacha ACH",
  },
  "Issuer Responses": {
    iso8583: "ISO 8583 Field 39",
    visa: "Visa Response Codes",
  },
} satisfies Record<string, Record<string, string>>;

export interface Provider {
  id: string;
  name: string;
  slug: string;
}

function slugFor(id: string) {
  return id.replace(/[^a-z0-9]+/g, "-");
}

export const PROVIDERS: Provider[] = Object.values(PROVIDER_GROUPS).flatMap((group) =>
  Object.entries(group).map(([id, name]) => ({ id, name, slug: slugFor(id) })),
);

export interface Category {
  title: string;
  field: "processorDeclineType" | "reason";
  value: string;
  guidance: string;
}

/**
 * The first two are processor classifications. The other three are normalized reasons, and an entry
 * can have both. A category never implies permission to retry.
 */
export const CATEGORIES: Record<string, Category> = {
  "hard-decline": {
    title: "Hard Declines",
    field: "processorDeclineType",
    value: "hard",
    guidance:
      "The processor classifies these declines as hard. Stop the attempt and follow the entry’s next step for the affected payment or credential.",
  },
  "soft-decline": {
    title: "Soft Declines",
    field: "processorDeclineType",
    value: "soft",
    guidance:
      "The processor classifies these declines as soft. Check the exact response and original payment state. This classification alone does not authorize an automatic retry.",
  },
  "insufficient-funds": {
    title: "Insufficient Funds",
    field: "reason",
    value: "insufficient_funds",
    guidance:
      "The available funds were insufficient. Follow the action for the payment rail and processor. The code alone supplies no payday or automatic retry schedule.",
  },
  "authentication-required": {
    title: "Authentication Required",
    field: "reason",
    value: "authentication_required",
    guidance:
      "Follow the requested authentication step for this payment. Depending on the response, the customer may need to complete 3-D Secure or follow a reader prompt.",
  },
  "fraud-suspected": {
    title: "Fraud Suspected",
    field: "reason",
    value: "suspected_fraud",
    guidance:
      "Use the processor’s review procedure and the entry’s next step. Some responses require stopping the attempt. Keep any customer-facing explanation neutral.",
  },
};

/** The category page for one value, if the site has one. */
export function categoryFor(field: Category["field"], value: string | undefined) {
  return Object.entries(CATEGORIES).find(([, c]) => c.field === field && c.value === value)?.[0];
}

/** "avs_partial_match" becomes "AVS partial match". */
export function label(value: string) {
  const text = value.replaceAll("_", " ");
  return (text.charAt(0).toUpperCase() + text.slice(1)).replace(/^(Avs|Cvv|Cavv|Ach) /, (word) =>
    word.toUpperCase(),
  );
}

/** True when the next step ends something: the attempt, a series of payments or the saved card. */
export function isStop({ baseAction, cardStatus }: Pick<Matched, "baseAction" | "cardStatus">) {
  return (
    cardStatus === "retire" ||
    ["stop", "stop_recurring", "pause_customer_transfers"].includes(baseAction)
  );
}

/** What to do about the saved card, when the next step does not already say it. */
export function cardNote({ baseAction, cardStatus }: Pick<Matched, "baseAction" | "cardStatus">) {
  if (cardStatus === "unknown" || (cardStatus === "reverify" && baseAction === "reverify_card")) return;
  return CARD_STATUSES[cardStatus];
}

/** Fields whose codes arrived in a release. Older installs return no entry for their codes. */
export const ADDED_IN: Partial<Record<string, string>> = {
  "stripe|v1|error.advice_code": "0.74.0",
  "checkout.com|payments-201|processing.recommendation_code": "0.74.0",
  "checkout.com|payments-201|processing.partner_merchant_advice_code": "0.74.0",
};

/** The release a catalog entry's field arrived in, when an older install would not know its codes. */
export function addedIn({ processor, api, field }: Pick<Matched, "processor" | "api" | "field">) {
  return ADDED_IN[`${processor}|${api}|${field}`];
}

/** A row's id is its catalog key joined by colons, with `~` in place of the URL escape character. */
export function rowId(processor: string, api: string, field: string, code: string) {
  const parts = [processor, api, field, code].map((part) =>
    encodeURIComponent(part)
      .replace(/[!'()*]/g, (c) => "%" + c.charCodeAt(0).toString(16).toUpperCase())
      .replaceAll("%", "~"),
  );
  return "code:" + parts.join(":");
}
