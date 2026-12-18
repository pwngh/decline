// The words a path into a pasted response may show: the field names the library reads, the catalog's
// fields and documented wrappers. Any other key may be personal, such as an email used as a key or a
// CRM's own names, so a path shows it as *. Made once, on first use, from operations.json and the catalog
// this tab loaded, in the reading code: nothing is added to the page's first load.
import operations from "../../../clients/operations.json" with { type: "json" };

/** Documented objects a provider wraps a response in, with the reference that describes each. */
export const WRAPPERS: readonly { processor: string; paths: readonly string[]; source: string }[] = [
  {
    processor: "braintree",
    paths: ["subject.transaction"],
    source: "https://developer.paypal.com/braintree/docs/reference/general/webhooks/transaction",
  },
  {
    processor: "braintree",
    paths: ["subject.subscription.transactions[*]"],
    source: "https://developer.paypal.com/braintree/docs/reference/general/webhooks/subscription",
  },
];

type Binding = (typeof operations)[keyof typeof operations];

/** A field path's keys: `transactionResponse.errors[].errorCode` has transactionResponse, errors and errorCode. */
export const segmentsOf = (path: string) => path.split(/\.|\[[^\]]*\]/u).filter(Boolean);

const FIELD = /^[\w$-]+(?:\[[^\]]*\])?(?:\.[\w$-]+(?:\[[^\]]*\])?)*$/u;

/** Every field path a binding names, as keys and as values, wherever its rules put them. */
function paths(value: unknown, out: Set<string>) {
  if (typeof value === "string") {
    if (FIELD.test(value)) out.add(value);
  } else if (Array.isArray(value)) {
    for (const item of value) paths(item, out);
  } else if (value && typeof value === "object") {
    for (const [key, child] of Object.entries(value)) {
      if (FIELD.test(key)) out.add(key);
      paths(child, out);
    }
  }
  return out;
}

function binding(processor: string, operation: string): Binding | undefined {
  return Object.entries(operations).find(([name, found]) => found.processor === processor && name.endsWith(`.${operation}`))?.[1];
}

/** The fields an operation reads: "braintree transaction" gives status, processorResponseCode, merchantAdviceCode and the rest. */
export function bindings(processor: string, operation: string): string[] {
  const found = binding(processor, operation) as Partial<{
    primary: string[];
    extra: string[];
    detailPrimary: { field: string };
    requestEnvelope: { fields?: string[] };
  }> | undefined;
  if (!found) return [];
  return [
    ...new Set([
      ...(found.primary ?? []),
      ...(found.extra ?? []),
      ...(found.detailPrimary ? [found.detailPrimary.field] : []),
      ...(found.requestEnvelope?.fields ?? []),
    ]),
  ];
}

/** The catalog's field names for a provider's API, from its `processor|api|field` scopes. */
export function catalogFields(scopes: readonly string[], processor: string, api: string): string[] {
  return scopes.flatMap((scope) => {
    const [owner, family, field = ""] = scope.split("|");
    return owner === processor && family === api ? [field] : [];
  });
}

let known: { scopes: readonly string[]; words: Set<string> } | undefined;

/** Whether a key is a segment of a binding's field, a catalog field or a wrapper path. */
export function isSegment(segment: string, scopes: readonly string[]): boolean {
  if (known?.scopes !== scopes) {
    const words = new Set<string>();
    for (const path of paths(Object.values(operations), new Set())) for (const word of segmentsOf(path)) words.add(word);
    for (const scope of scopes) for (const word of segmentsOf(scope.split("|")[2] ?? "")) words.add(word);
    for (const { paths: wrapped } of WRAPPERS) for (const path of wrapped) for (const word of segmentsOf(path)) words.add(word);
    known = { scopes, words };
  }
  return known.words.has(segment);
}
