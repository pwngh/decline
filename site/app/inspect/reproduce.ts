// The smallest response that decides as a pasted one did, for the Code tab to write into its call. It holds
// each value a signal was read from, at its field's path, when the catalog maps that value for the field or
// the value passes the strict rule. Where the operation reads some fields only beside a literal of its own,
// such as Checkout.com's `approved: false`, that literal is kept too. It is kept only when deciding it gives
// exactly the receipt's result: a value left out, such as an identifier where a code belongs, changes the
// report, and the call then reads the person's own `body`. Wire formats never get one. The Code tab writes
// it in each language (code.ts).
import { stepsOf } from "./locate.ts";
import type { Read } from "./read.ts";
import type { Engine } from "./run.ts";
import { strictCode } from "./strict.ts";
import type { DecisionView, Reproduction, SignalSource, Span } from "./types.ts";

type Value = Record<string, unknown>;

interface Rules {
  format?: string;
  extraWhen?: Record<string, unknown[]>;
  require?: Record<string, unknown>;
  inspectEvent?: Value;
}

/** Whether two results are the same, key order aside. */
export function same(a: unknown, b: unknown): boolean {
  if (a === b) return true;
  if (!a || !b || typeof a !== "object" || typeof b !== "object" || Array.isArray(a) !== Array.isArray(b)) return false;
  const keys = Object.keys(a);
  return keys.length === Object.keys(b).length && keys.every((key) => Object.hasOwn(b, key) && same((a as Value)[key], (b as Value)[key]));
}

/** The value the text holds where a source's value sits, as the text has it: a string, number, flag or null. */
function valueAt(reading: Read, at: Span): unknown {
  for (const [path, { value: span }] of reading.spans) {
    if (span.start > at.start || at.end > span.end) continue;
    let value = reading.value;
    for (const step of stepsOf(path)) value = (value as Value)[step];
    if (value === null || typeof value !== "object") return value;
  }
}

/** Puts a value at a field's path, `[]` taking the signal's index. Earlier items of an array are empty objects. */
export function put(target: Value, field: string, index: number | undefined, value: unknown) {
  const keys = field.split(".");
  let holder = target;
  keys.forEach((key, i) => {
    const last = i === keys.length - 1;
    if (key.endsWith("[]")) {
      const list = (holder[key.slice(0, -2)] ??= []) as unknown[];
      while (list.length <= (index ?? 0)) list.push({});
      if (last) list[index ?? 0] = value;
      else holder = list[index ?? 0] as Value;
    } else if (last) holder[key] = value;
    else holder = (holder[key] ??= {}) as Value;
  });
}

/** The value at a dotted path. */
const at = (value: unknown, path: string) => path.split(".").reduce<unknown>((inner, key) => (inner as Value | undefined)?.[key], value);

/** Each literal the operation's rules test a field for, as a path and the values that pass. */
function literalsOf(rules: Rules) {
  const out: [string, unknown[]][] = Object.entries(rules.extraWhen ?? {});
  for (const [path, value] of Object.entries(rules.require ?? {})) out.push([path, [value]]);
  const walk = (value: Value, prefix: string) => {
    for (const [key, inner] of Object.entries(value)) {
      if (inner && typeof inner === "object") walk(inner as Value, `${prefix}${key}.`);
      else out.push([`${prefix}${key}`, [inner]]);
    }
  };
  walk(rules.inspectEvent ?? {}, "");
  return out;
}

export function reproduce(engine: Engine, view: DecisionView, reading: Read, sources: SignalSource[]): Reproduction | undefined {
  const { call, result } = view;
  const rules = Object.entries(engine.bindings).find(([name, found]) => found.processor === call.processor && name.endsWith(`.${call.operation}`))?.[1] as
    | Rules
    | undefined;
  if (!rules || rules.format !== undefined || reading.format !== "json" || !("report" in result)) return;
  const { signals, processor, api } = result.report;
  const patterns = engine.catalog.processors?.find((row) => row.processor === processor && row.api === api)?.codePatterns;
  // Each value kept, with where the text holds it, so the reproduction keeps the text's order.
  const kept: { field: string; index?: number; value: unknown; at: number }[] = [];
  for (const { signal, value: span } of sources) {
    const { field, index, result: found } = signals[signal]!;
    const value = valueAt(reading, span);
    if (value === "" || value === null || "sources" in found || strictCode(value, patterns?.[field])) kept.push({ field, index, value, at: span.start });
  }
  if (!kept.length) return;
  const decides = () => {
    const response: Value = {};
    for (const { field, index, value } of kept.sort((a, b) => a.at - b.at)) put(response, field, index, value);
    return same(engine.decide({ ...call, response }), result) ? response : undefined;
  };
  const response = decides();
  if (response) return { response, literals: false };
  const before = kept.length;
  for (const [path, values] of literalsOf(rules)) {
    const value = at(reading.value, path);
    if (values.includes(value) && !kept.some(({ field }) => field === path)) {
      kept.push({ field: path, value, at: reading.spans.get(`$.${path}`)?.value.start ?? Infinity });
    }
  }
  const literal = kept.length > before && decides();
  return literal ? { response: literal, literals: true } : undefined;
}
