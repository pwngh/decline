// What Scrub PII masks in the box's settled view, once focus leaves the box (7.8 of the spec). Each value takes
// the first rule that applies: a value a signal was read from is kept when the catalog maps it for its field, and
// otherwise only when it passes the strict rule. Then a value a detector trips is masked, true, false and null are
// kept, every other number is masked, and a string is kept only when it is one word of one case under a key that
// names nothing personal. Everything else is masked, and so is a key a detector trips.
import type { Leaf } from "./locate.ts";
import type { Read } from "./read.ts";
// Through run.ts, so this code, which loads with marks.tsx, shares the run chunk's copy (see run.ts).
import { detected, stepsOf, strictValue } from "./run.ts";
import type { Span } from "./types.ts";

/** One word of one case, parts joined by `_`, as enums are written: `processor_declined`, `USD`. */
const ENUM = /^(?:[a-z]+(?:_[a-z]+)*|[A-Z]+(?:_[A-Z]+)*)$/u;
/** A key spelled as words: letters, with `_` or `-` between them, and up to two digits at the end (`line1`). */
const WORDS = /^[A-Za-z]+(?:[_-][A-Za-z]+)*\d{0,2}$/u;

/**
 * Whether Scrub PII masks a key: a detector trips on it, as on an email or a token used as a key. A key spelled as
 * words is not masked, though 20 letters in a row trip the detector for tokens, as `processorResponseCode` does,
 * and letters with a digit trip the one for mixed runs, as `countryCodeAlpha2` does.
 */
export const maskedKey = (key: string) => detected(key) && !WORDS.test(key);

/** A path's keys as the strict rule reads them: `transaction.errors[0].code`. */
export const keyPath = (steps: Leaf["steps"]) =>
  steps.reduce<string>((path, step) => (typeof step === "number" ? `${path}[${step}]` : path ? `${path}.${step}` : step), "");

/** A value a signal was read from, and whether the settled view keeps it (rules 1 and 3). */
export interface Kept {
  leaf: Leaf;
  signal?: number;
  keep: boolean;
}

/**
 * The values and keys Scrub PII masks: `leaves` are the text's values that are no object or array, and `kept` the
 * values signals were read from. `operation`, `processor operation` as the menu has it, keeps the fields it reads
 * from counting as personal.
 */
export function scrub(read: Read, leaves: Leaf[], kept: Kept[], operation?: string): { masks: Span[]; keyMasks: Span[] } {
  const keyMasks: Span[] = [];
  for (const [path, { key }] of read.spans) {
    const name = stepsOf(path).at(-1);
    if (key && typeof name === "string" && maskedKey(name)) keyMasks.push(key);
  }
  const masks = leaves
    .filter((leaf) => {
      const { steps, value } = leaf;
      const signal = kept.find((found) => found.leaf === leaf);
      if (signal) return !signal.keep;
      // strictValue allows 24 characters, fewer than the 32 an enum may have.
      if (typeof value === "string") return !(ENUM.test(value) && strictValue(value, keyPath(steps), operation));
      return typeof value === "number";
    })
    .map(({ span }) => span);
  return { masks, keyMasks: keyMasks.sort((a, b) => a.start - b.start) };
}
