// The strict value rule: when a value from the person's text may be written outside the box. A value the
// catalog maps for its field may always be. Any other value only when it looks like a code: short, one word,
// no detector trips, and, under a key, a key that names nothing personal. Used by the Code tab's minimal
// reproduction, and by every later place that shows a pasted value.
import { bindings, segmentsOf } from "./vocabulary.ts";

/** One word of letters, digits, `_`, `.` or `-`, as codes are written. */
const CODE = /^[A-Za-z0-9_.-]{1,24}$/u;

/** Shapes of personal data and identifiers. Some catalog codes trip them too: those are kept as catalog codes. */
const DETECTORS = [
  // email
  /[^\s@]+@[^\s@]+\.[^\s@]+/u,
  // IPv4 and IPv6
  /\b(?:\d{1,3}\.){3}\d{1,3}\b/u,
  /(?:[0-9A-Fa-f]{0,4}:){2,7}[0-9A-Fa-f]{0,4}/u,
  // 6 or more digits in a row, or card-like digit groups
  /\d{6}|\d{4}(?:[ -]\d{4}){2}/u,
  // a phone number: + and 7 or more digits with separators
  /\+(?:[\s().-]*\d){7}/u,
  // base64 and JWT runs
  /[A-Za-z0-9+/=_-]{20}/u,
  // UUIDs
  /[0-9A-Fa-f]{8}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{4}-[0-9A-Fa-f]{12}/u,
  // a lowercase word with a number after it, as identifiers are often made: customer_1735, not PMT-1004
  /[a-z]{3,}[_.-]?\d{3,}/u,
  // a known identifier prefix
  /(?:^|[^A-Za-z0-9])(?:tok|pm|pi|ch|cus|src|card|ba|acct|seti|in|sub|evt|txn|sk|pk|rk|whsec)_/u,
];

/** 12 or more letters and digits in a row, mixing both. */
const mixed = (text: string) => [...text.matchAll(/[A-Za-z0-9]{12,}/gu)].some(([run]) => /\d/u.test(run) && /[A-Za-z]/u.test(run));

/** Whether a value has the shape of personal data or an identifier. One too long to be a word or a code counts as one. */
export function detected(text: string) {
  return text.length > 256 || mixed(text) || DETECTORS.some((detector) => detector.test(text));
}

const looksLikeCode = (value: unknown) =>
  (typeof value === "string" || typeof value === "number") && CODE.test(String(value)) && !detected(String(value));

/**
 * Whether a value read as a signal may be written out: a string or number shaped like a code that matches its
 * field's code pattern, as the catalog gives it, when there is one.
 */
export function strictCode(value: unknown, pattern?: string) {
  return looksLikeCode(value) && (pattern === undefined || new RegExp(`^(?:${pattern})$`, "u").test(String(value)));
}

/** Words that name something personal in a key. Those of 3 letters or fewer must be whole words. */
const FRAGMENTS = new Set(
  `name email phone address street line1 line2 city locality region province zip postal country ip device fingerprint
bin iin last4 last_4 exp cvv cvc pan number account routing iban token secret key password id reference ref url href
uri description message text note comment memo customer payer holder company business metadata custom user login
dob birth ssn tax national plan subscriber`.split(/\s+/u),
);
const LONG = [...FRAGMENTS].filter((fragment) => fragment.length > 3);

/** A key's words: each segment split at camelCase, `_`, `-` and between letters and digits, lowercased. */
function wordsOf(key: string) {
  return segmentsOf(key).flatMap((segment) => (segment.match(/[A-Z]+(?![a-z])|[A-Z]?[a-z]+|\d+/gu) ?? []).map((word) => word.toLowerCase()));
}

/**
 * Whether a key may name something personal: one of its words is a fragment, two of its words make one
 * (`last_4`), or a fragment of 4 or more letters is inside a word (`firstname`). A field the operation
 * reads (`processor operation`, as the menu's values) never is: its value is a code by definition.
 */
export function sensitiveKey(key: string, operation?: string) {
  const [processor = "", name = ""] = operation?.split(" ") ?? [];
  if (bindings(processor, name).includes(key.replace(/\[\d+\]/gu, "[]"))) return false;
  const words = wordsOf(key);
  return words.some(
    (word, i) =>
      FRAGMENTS.has(word) || FRAGMENTS.has(word + (words[i + 1] ?? "")) || LONG.some((fragment) => word.length > fragment.length && word.includes(fragment)),
  );
}

/** Whether any other value may be written out: shaped like a code, under a key that names nothing personal. */
export function strictValue(value: unknown, key: string, operation?: string) {
  return (typeof value === "boolean" || looksLikeCode(value)) && !sensitiveKey(key, operation);
}
