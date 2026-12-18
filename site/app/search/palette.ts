// Suggestions beside the code results: a filter for the instruction or provider a query spells, typos
// and all, the homepage's box set to read that provider's responses, and the code a mistyped one most
// likely is. They are buttons outside the list of codes, so the list and its counts stay as they are.
// The matching is the few lines below, with no library.
import { words, type SearchRecord } from "./search.ts";

export interface Suggestion {
  kind: "instruction" | "provider" | "read-as" | "did-you-mean";
  /** What the button says: "Filter by STOP_RECURRING · 15 codes". */
  label: string;
  /** The search it runs: "baseAction:stop_recurring". */
  query?: string;
  /** The operation the homepage's menu takes: "braintree transaction". */
  operation?: string;
}

/** An operation the homepage's menu offers. */
export interface Operation {
  value: string;
  label: string;
}

/**
 * The fewest edits that turn `a` into `b`, or into the start of `b`: a letter added, dropped or changed, or
 * two side by side swapped.
 */
export function edits(a: string, b: string, start = false): number {
  let before: number[] = [];
  let last = Array.from({ length: b.length + 1 }, (_, j) => j);
  for (let i = 1; i <= a.length; i++) {
    const row = [i];
    for (let j = 1; j <= b.length; j++) {
      let cost = Math.min(last[j]! + 1, row[j - 1]! + 1, last[j - 1]! + (a[i - 1] === b[j - 1] ? 0 : 1));
      if (i > 1 && j > 1 && a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1]) cost = Math.min(cost, before[j - 2]! + 1);
      row.push(cost);
    }
    [before, last] = [last, row];
  }
  return start ? Math.min(...last) : last[b.length]!;
}

/** A name without case, spaces or punctuation: "STOP_RECURRING" and "stop recurring" are both "stoprecurring". */
const squash = (text: string) => words(text).replace(/[^a-z0-9]/g, "");

/**
 * How far a query is from the start of a name, or of any word in it when `anyWord` is set, so "recurring"
 * finds STOP_RECURRING. Short queries must match exactly; longer ones may have one or two typos.
 */
function distance(query: string, name: string, anyWord: boolean) {
  const parts = words(name).split(" ");
  const best = Math.min(...parts.slice(0, anyWord ? undefined : 1).map((_, i) => edits(query, squash(parts.slice(i).join(" ")), true)));
  return best <= (query.length < 4 ? 0 : query.length < 8 ? 1 : 2) ? best : Infinity;
}

/** The names a query is closest to, nearest first, with how many codes each has. */
function closest(query: string, counts: Map<string, number>, anyWord = false) {
  return [...counts]
    .map(([name, count]) => ({ name, count, far: distance(query, name, anyWord) }))
    .filter(({ far }) => far < Infinity)
    .sort((a, b) => a.far - b.far || a.name.length - b.name.length);
}

const plural = (count: number) => `${count} code${count === 1 ? "" : "s"}`;

/**
 * At most three suggestions for a query: filters by the instructions and providers it is closest to, then,
 * on the homepage, each matched provider's operations for the box. A code-like query that found nothing gets
 * the code one edit away that the most fields use. Queries with filters already chosen get none.
 */
export function suggest(records: SearchRecord[], query: string, operations: readonly Operation[], found: number): Suggestion[] {
  const text = query.trim();
  const needle = squash(text);
  if (text.includes(":") || needle.length < 3) return [];
  const actions = new Map<string, number>();
  const providers = new Map<string, number>();
  const names = new Map<string, string>();
  for (const { action, processor, display } of records) {
    actions.set(action, (actions.get(action) ?? 0) + 1);
    providers.set(display, (providers.get(display) ?? 0) + 1);
    names.set(display, processor);
  }
  const out: Suggestion[] = [];
  for (const { name, count } of closest(needle, actions, true)) {
    out.push({ kind: "instruction", label: `Filter by ${name.toUpperCase()} · ${plural(count)}`, query: `baseAction:${name}` });
  }
  for (const { name, count } of closest(needle, providers)) {
    const processor = names.get(name)!;
    out.push({ kind: "provider", label: `Filter by ${name} · ${plural(count)}`, query: `processor:${processor}` });
    for (const { value, label } of operations) {
      if (value.startsWith(`${processor} `)) out.push({ kind: "read-as", label: `Read as ${label}`, operation: value });
    }
  }
  if (!found && /^\S{2,32}$/.test(text)) {
    const lower = text.toLowerCase();
    const fields = new Map<string, number>();
    for (const { code } of records) {
      if (Math.abs(code.length - lower.length) < 2 && edits(lower, code.toLowerCase()) === 1) fields.set(code, (fields.get(code) ?? 0) + 1);
    }
    const [best] = [...fields].sort((a, b) => b[1] - a[1]);
    if (best) out.push({ kind: "did-you-mean", label: `Did you mean ${best[0]}?`, query: best[0] });
  }
  return out.slice(0, 3);
}
