// The rows of the box's settled view in Matched only: each line that holds a value a read used, the lines that open
// and close the objects and arrays around it, and a fold row for each run of other lines, naming its first keys.
import type { Leaf } from "./locate.ts";
import type { Read } from "./read.ts";
// Through run.ts, so this code, which loads with marks.tsx, shares the run chunk's copy (see run.ts).
import { lineStarts, place, stepsOf } from "./run.ts";
import { maskedKey } from "./scrub.ts";
import type { OutlineLine } from "./types.ts";

/** A key a fold row may name: an identifier of at most 32 characters that Scrub PII would not mask. */
const NAMEABLE = /^[A-Za-z_$][\w$-]{0,31}$/u;
const nameable = (key: string) => NAMEABLE.test(key) && !maskedKey(key);

/** Which kind of row wins when a line is more than one. */
const RANK = { close: 1, ancestor: 2, matched: 3 } as const;

/** Whether `path` lies inside the object or array at `container`. */
const inside = (path: string, container: string) => path.startsWith(container) && /[.[]/u.test(path[container.length] ?? "");

/**
 * The rows for `text`, as read into `read`, where `values` are the values a read used, each with the signal it
 * was read as when there is one.
 */
export function outline(read: Read, text: string, values: { leaf: Leaf; signal?: number }[]): OutlineLine[] {
  const starts = lineStarts(text);
  const rows: (OutlineLine | undefined)[] = [];
  const mark = (line: number, kind: keyof typeof RANK, signal?: number) => {
    const now = rows[line];
    if (line > starts.length || (now && RANK[now.kind as keyof typeof RANK] >= RANK[kind])) return;
    rows[line] = { line, kind, ...(signal !== undefined && { signal }) };
  };
  for (const { leaf, signal } of values) {
    mark(leaf.span.line, "matched", signal);
    if (leaf.key) mark(leaf.key.line, "ancestor");
    for (const [path, { key, value }] of read.spans) {
      if (!inside(leaf.path, path)) continue;
      // An object or array opens on its own line or its key's, and closes on the line of its last bracket. The
      // members of a response pasted without its braces have none.
      if (key) mark(key.line, "ancestor");
      if (/[[{]/u.test(text[value.start] ?? "")) mark(value.line, "ancestor");
      if (/[\]}]/u.test(text[value.end - 1] ?? "")) mark(place(starts, value.end - 1).line, "close");
    }
  }
  // Each key with its depth, in the text's order, for the fold rows to name.
  const keys = [...read.spans]
    .flatMap(([path, { key }]) => {
      const steps = stepsOf(path);
      const name = steps.at(-1);
      return key && typeof name === "string" ? [{ line: key.line, start: key.start, depth: steps.length, name }] : [];
    })
    .sort((a, b) => a.start - b.start);
  const out: OutlineLine[] = [];
  for (let line = 1; line <= starts.length; line++) {
    const row = rows[line];
    if (row) {
      out.push(row);
      continue;
    }
    let to = line;
    while (to < starts.length && !rows[to + 1]) to++;
    const from = line;
    line = to;
    // Blank lines, such as the one after a last line break, are left out.
    if (!text.slice(starts[from - 1], starts[to] ?? text.length).trim()) continue;
    // The keys at the run's outermost level, each once: those of one object, or of the objects in one array.
    const own = keys.filter((key) => key.line >= from && key.line <= to);
    const depth = Math.min(...own.map((key) => key.depth));
    const level = [...new Set(own.filter((key) => key.depth === depth).map((key) => key.name))];
    const names = level.filter(nameable).slice(0, 3);
    out.push({ line: from, kind: "fold", fold: { from, to, keys: names, more: level.length - names.length } });
  }
  return out;
}
