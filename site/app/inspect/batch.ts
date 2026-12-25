// Pastes that hold more than one response, or a response inside another: a list of attempts, one response a
// line, or a webhook whose transaction sits a few objects down. Each is read as the box reads one response.
import { read, type Read } from "./read.ts";
import type { Engine } from "./run.ts";
import { WRAPPERS } from "./vocabulary.ts";

/** A key, or an index into an array. */
export type Step = string | number;

/** At most this many responses are read as events. */
export const EVENTS = 50;
/** How deep and how far the search for a response inside another goes. */
const DEPTH = 6;
const NODES = 200;

const isObject = (value: unknown): value is Record<string, unknown> => value !== null && typeof value === "object" && !Array.isArray(value);

/** Whether a value is a list of 2 or more responses. */
export const isEvents = (value: unknown): value is object[] => Array.isArray(value) && value.length > 1 && value.every(isObject);

/** A path as the reader writes it: `$.subject.transactions[0]`, or `$["ada@example.com"]` for a key that is no name. */
export const canonical = (steps: Step[]) =>
  `$${steps.map((step) => (typeof step === "number" ? `[${step}]` : /^[A-Za-z_$][\w$]*$/u.test(step) ? `.${step}` : `[${JSON.stringify(step)}]`)).join("")}`;

/** The value at a path, if there is one. */
export function valueAt(value: unknown, steps: Step[]) {
  for (const step of steps) value = value !== null && typeof value === "object" ? (value as Record<Step, unknown>)[step] : undefined;
  return value;
}

/** The part of a reading under a path, with its paths counted from there. */
export function within(reading: Read, steps: Step[]): Read {
  const path = canonical(steps);
  const spans: Read["spans"] = new Map();
  for (const [key, span] of reading.spans) {
    if (key === path || key.startsWith(`${path}.`) || key.startsWith(`${path}[`)) spans.set(`$${key.slice(path.length)}`, span);
  }
  return { ...reading, value: valueAt(reading.value, steps), spans };
}

/**
 * Text with one response a line, two or more of them. The first 50 lines are read with every other line blanked,
 * so the places they give are places in the whole text. The rest are only counted.
 */
export function lines(text: string): { reads: Read[]; total: number } | undefined {
  const reads: Read[] = [];
  // Without the u flag, so an emoji's two units become two spaces and the places after it stay right.
  const blank = (part: string) => part.replace(/[^\n]/g, " ");
  let total = 0;
  for (let start = 0; start < text.length; ) {
    const next = text.indexOf("\n", start);
    const end = next === -1 ? text.length : next;
    const line = text.slice(start, end);
    if (line.trim()) {
      const whole = total < EVENTS;
      const found = read(whole ? blank(text.slice(0, start)) + line + blank(text.slice(end)) : line);
      if (found.error || !isObject(found.value)) return;
      if (whole) reads.push(found);
      total++;
    }
    start = end + 1;
  }
  return total > 1 ? { reads, total } : undefined;
}

export interface Hit {
  steps: Step[];
  /** The operation that reads it, as `braintree.transaction`. */
  name: string;
}

/**
 * The objects inside a response the library does not recognize that it reads as responses of their own, with at
 * least one code it maps: depth first, at most 6 deep and 200 objects and arrays, never inside one it recognized.
 */
export function hits(engine: Engine, root: unknown): Hit[] {
  const found: Hit[] = [];
  let nodes = 0;
  const visit = (value: unknown, steps: Step[]) => {
    if (value === null || typeof value !== "object" || steps.length > DEPTH || nodes++ >= NODES) return;
    if (steps.length && isObject(value)) {
      const { detectedOperation: name, error, candidates, signals } = engine.detect(value);
      if (name || candidates) {
        if (name && !error && signals?.some(({ result }) => result.sources)) found.push({ steps, name });
        return;
      }
    }
    for (const [key, child] of Object.entries(value)) visit(child, [...steps, Array.isArray(value) ? Number(key) : key]);
  };
  visit(root, []);
  return found;
}

/**
 * Where a hit sits, when that is a wrapper the provider documents for it: "subject.subscription.transactions[0]".
 * Every word of a wrapper's path is in the vocabulary, so it can be shown.
 */
export function wrapper({ steps }: Hit, processor: string) {
  for (const { processor: owner, paths } of WRAPPERS) {
    for (const path of paths) {
      const want = path.replace(/\[\*\]/gu, ".*").split(".");
      const fits =
        owner === processor &&
        want.length === steps.length &&
        want.every((key, i) => (key === "*" ? typeof steps[i] === "number" : key === steps[i]));
      if (fits) return canonical(steps).slice(2);
    }
  }
}

