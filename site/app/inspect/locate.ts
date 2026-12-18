// Where each value a decision read sits in the pasted text, so the receipt can point to it and the box can
// mark it. A path names only words from the vocabulary: any other key shows as *, since it may be personal.
import type { Read } from "./read.ts";
import type { Engine } from "./run.ts";
import type { DecideCall, SignalSource, Span } from "./types.ts";
import { isSegment } from "./vocabulary.ts";

/** A key, or an index into an array. */
export type Step = string | number;

/** A value that is no object or array, with its path, its keys and indexes, and where its key and value sit. */
export interface Leaf {
  path: string;
  steps: Step[];
  value: unknown;
  key?: Span;
  span: Span;
}

interface Signal {
  field: string;
  index?: number;
  result: { code?: string; sources?: unknown; error?: string };
}

/** At most this many decisions are made again to tell tied places apart. */
const RETRIES = 8;

/** The steps of a canonical path such as `$.a["b c"][0]`. */
export function stepsOf(path: string): Step[] {
  const out: Step[] = [];
  let at = 1;
  while (at < path.length) {
    if (path[at] === ".") {
      const name = /^[A-Za-z_$][\w$]*/u.exec(path.slice(at + 1))![0];
      out.push(name);
      at += 1 + name.length;
    } else if (path[at + 1] === '"') {
      let end = at + 2;
      while (path[end] !== '"') end += path[end] === "\\" ? 2 : 1;
      out.push(JSON.parse(path.slice(at + 1, end + 1)) as string);
      at = end + 2;
    } else {
      const close = path.indexOf("]", at);
      out.push(Number(path.slice(at + 1, close)));
      at = close + 1;
    }
  }
  return out;
}

/** A path as the receipt shows it: indexes as [n], vocabulary keys by name, any other key as *. */
export function shown(steps: Step[], scopes: readonly string[]) {
  return `$${steps.map((step) => (typeof step === "number" ? `[${step}]` : isSegment(step, scopes) ? `.${step}` : ".*")).join("")}`;
}

/** A string's place without its quotes, so a selection or a mark holds the code alone. */
function inner(text: string, span: Span): Span {
  const quote = text[span.start];
  if ((quote === '"' || quote === "'") && span.end - span.start >= 2 && text[span.end - 1] === quote) {
    return { start: span.start + 1, end: span.end - 1, line: span.line, column: span.column + 1 };
  }
  return span;
}

/** Every value in the text that is no object or array, in the text's order. */
export function leavesOf(read: Read): Leaf[] {
  const out: Leaf[] = [];
  for (const [path, { key, value: span }] of read.spans) {
    const steps = stepsOf(path);
    let value: unknown = read.value;
    for (const step of steps) value = (value as Record<string | number, unknown>)[step];
    if (value !== null && typeof value === "object") continue;
    out.push({ path, steps, value, span, ...(key && { key }) });
  }
  return out.sort((a, b) => a.span.start - b.span.start);
}

/** How many of a field's keys, from its last, the leaf's path ends with. `[]` in the field stands for any index. */
function trailing(leaf: Leaf, field: string[]) {
  let count = 0;
  for (let i = 1; i <= field.length && i <= leaf.steps.length; i++) {
    const want = field[field.length - i]!;
    const step = leaf.steps[leaf.steps.length - i]!;
    if (want === "[]" ? typeof step !== "number" : step !== want) break;
    count++;
  }
  return count;
}

/** A binding field's keys with `[]` where an array sits: `errors[].code` gives errors, [] and code. */
const fieldSteps = (field: string) => field.split(".").flatMap((part) => (part.endsWith("[]") ? [part.slice(0, -2), "[]"] : [part]));

/**
 * The leaves a signal can have been read from, with how many of the field's keys each matched: those whose
 * keys end with the field's, or else, for a code the library read, those with its last key and that value.
 */
function candidates(leaves: Leaf[], signals: Signal[], signal: Signal) {
  const field = fieldSteps(signal.field);
  const code = signal.result.error ? undefined : signal.result.code;
  let found = leaves.filter((leaf) => trailing(leaf, field) === field.length).map((leaf) => ({ leaf, matched: field.length }));
  if (!found.length && code !== undefined) {
    found = leaves
      .filter((leaf) => leaf.steps.at(-1) === field.at(-1) && String(leaf.value) === code)
      .map((leaf) => ({ leaf, matched: trailing(leaf, field) }));
  }
  // A code the library read is the value it read it from.
  const same = found.filter(({ leaf }) => String(leaf.value) === code);
  if (same.length) found = same;
  // The library reports each value of a repeated field, in the order the text holds them.
  const twins = signals
    .filter((other) => other.field === signal.field && (other.result.error ? undefined : other.result.code) === code)
    .sort((a, b) => (a.index ?? 0) - (b.index ?? 0));
  if (found.length > 1 && twins.length === found.length) found = [found[twins.indexOf(signal)]!];
  return found;
}

const base = (leaf: Leaf, matched: number) => JSON.stringify(leaf.steps.slice(0, leaf.steps.length - matched));

/** A copy of the value without the leaf. */
function without(value: unknown, steps: Step[]): unknown {
  const copy = structuredClone(value);
  let holder = copy as Record<string | number, unknown>;
  for (const step of steps.slice(0, -1)) holder = holder[step] as Record<string | number, unknown>;
  const last = steps.at(-1)!;
  if (Array.isArray(holder)) holder.splice(last as number, 1);
  else delete holder[last];
  return copy;
}

/**
 * The place in the text of each value the decision read: the leaves under the root whose key path ends
 * with the signal's field, then, for a code the library read, a leaf with its last key and that value.
 * They rank by how many of the field's keys they match, then by sharing a parent with the most other
 * signals, then the shallower. Where more than one matches as many keys, the first in that order whose
 * removal changes the signal, decided again, is the one: an order's status sits beside its captures'.
 * A response read from inside the text, such as one event of several, has its paths from the whole text's
 * root, where `root` leads to it, and from its own.
 */
export function locate(read: Read, text: string, signals: Signal[], engine: Engine, call: DecideCall, root: Step[] = []): SignalSource[] {
  const leaves = leavesOf(read);
  const found = signals.map((signal) => candidates(leaves, signals, signal));
  const top = found.map((list) => [...list].sort((a, b) => b.matched - a.matched || a.leaf.steps.length - b.leaf.steps.length)[0]);
  let retries = RETRIES;
  const sources: SignalSource[] = [];
  found.forEach((list, i) => {
    if (!list.length) return;
    const shared = (leaf: Leaf, matched: number) =>
      top.filter((other, j) => j !== i && other && base(other.leaf, other.matched) === base(leaf, matched)).length;
    const ranked = list
      .map((entry) => ({ ...entry, shared: shared(entry.leaf, entry.matched) }))
      .sort((a, b) => b.matched - a.matched || b.shared - a.shared || a.leaf.steps.length - b.leaf.steps.length);
    const best = ranked[0]!;
    let chosen = best.leaf;
    const rivals = ranked.filter((entry) => entry.matched === best.matched);
    // Only a response can be decided again without a leaf. A field decision reads the one code it was given.
    if (rivals.length > 1 && call.operation) {
      const signal = signals[i]!;
      const before = JSON.stringify(signal.result);
      for (const { leaf } of rivals) {
        if (!retries) break;
        retries--;
        const result = engine.decide({ ...call, response: without(read.value, leaf.steps) });
        const after = "report" in result ? result.report.signals.find((other) => other.field === signal.field && other.index === signal.index) : undefined;
        if (JSON.stringify(after?.result) !== before) {
          chosen = leaf;
          break;
        }
      }
    }
    const local = shown(chosen.steps, engine.scopes);
    const path = shown([...root, ...chosen.steps], engine.scopes);
    sources.push({ signal: i, path, local, key: chosen.key ?? chosen.span, value: inner(text, chosen.span) });
  });
  return sources;
}
