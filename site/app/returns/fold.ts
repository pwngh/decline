// Lays out a result as `JSON.stringify(value, null, 2)` prints it, and picks the parts that fold, so a block
// opens at its answer. Pure: no highlighter, React or library imports, so node tests can load it.

/** A path's first and last line, counted from 1. */
export interface Span {
  first: number;
  last: number;
}

export interface Layout {
  text: string;
  lines: string[];
  /** Each path's lines. Paths are dotted, with numeric indexes, and the root is `""`. */
  paths: Map<string, Span>;
  /** Each path's value printed compactly, for comparing values. */
  printed: Map<string, string>;
  /** Paths that name two places, because a key holds a dot. They can be neither folds nor answers. */
  ambiguous: Set<string>;
}

export interface Fold {
  /** The fold's first line, which stays in view as its summary. */
  line: number;
  /** The lines it hides, through its closing bracket. */
  from: number;
  to: number;
  path: string;
  /** How many lines it hides. */
  lines: number;
  /** An earlier path in view whose value is the same, for a fold that only repeats it. */
  same?: string;
}

export type Segment = { lines: [number, number] } | { fold: Fold };

export interface Folded {
  layout: Layout;
  folds: Fold[];
  segments: Segment[];
}

function child(path: string, key: string | number) {
  return path === "" ? String(key) : `${path}.${key}`;
}

/** The value printed with two-space indents, with each path's first and last line. */
export function layout(value: unknown): Layout {
  const text = JSON.stringify(value, null, 2);
  if (text === undefined) throw new Error("A result must be JSON");
  const plain: unknown = JSON.parse(text);
  const lines: string[] = [];
  const paths = new Map<string, Span>();
  const printed = new Map<string, string>();
  const ambiguous = new Set<string>();

  function print(node: unknown, path: string, indent: string, prefix: string, suffix: string) {
    const span = { first: lines.length + 1, last: 0 };
    if (paths.has(path)) ambiguous.add(path);
    else paths.set(path, span);
    if (!printed.has(path)) printed.set(path, JSON.stringify(node));
    const entries: [string | number, unknown][] = Array.isArray(node)
      ? node.map((item, i) => [i, item])
      : node !== null && typeof node === "object"
        ? Object.entries(node)
        : [];
    if (node === null || typeof node !== "object") {
      lines.push(`${indent}${prefix}${JSON.stringify(node)}${suffix}`);
    } else if (entries.length === 0) {
      lines.push(`${indent}${prefix}${Array.isArray(node) ? "[]" : "{}"}${suffix}`);
    } else {
      const [open, close] = Array.isArray(node) ? ["[", "]"] : ["{", "}"];
      lines.push(`${indent}${prefix}${open}`);
      entries.forEach(([key, item], i) => {
        const name = typeof key === "number" ? "" : `${JSON.stringify(key)}: `;
        print(item, child(path, key), `${indent}  `, name, i < entries.length - 1 ? "," : "");
      });
      lines.push(`${indent}${close}${suffix}`);
    }
    span.last = lines.length;
  }

  print(plain, "", "", "", "");
  if (lines.join("\n") !== text) throw new Error("The layout differs from JSON.stringify");
  return { text, lines, paths, printed, ambiguous };
}

function span(result: Layout, path: string, use: string) {
  const found = result.paths.get(path);
  if (!found) throw new Error(`${use} "${path}" is not in the result`);
  if (result.ambiguous.has(path)) throw new Error(`${use} "${path}" names more than one place`);
  return found;
}

/** Whether two spans share a line or one holds the other. */
function overlaps(a: Span, b: Span) {
  return a.first <= b.last && b.first <= a.last;
}

/**
 * The folds of a result: the `declared` paths, then each object or array of 5 or more lines that repeats a
 * value already in view. Folds never nest. Every `answer` path must stay in view.
 */
export function folds(value: unknown, declared: readonly string[] = [], answer: readonly string[] = []): Folded {
  const result = layout(value);
  const chosen: (Span & { path: string; same?: string })[] = [];
  const folded = (place: Span) => chosen.some((fold) => overlaps(fold, place));

  for (const path of declared) {
    const place = span(result, path, "Fold");
    if (place.last - place.first + 1 < 2) throw new Error(`Fold "${path}" is not an object or array of 2 or more lines`);
    if (folded(place)) throw new Error(`Fold "${path}" nests with another fold`);
    chosen.push({ ...place, path });
  }

  // Paths come in print order, so an outer repeat folds before anything inside it is considered.
  const order = [...result.paths].filter(([path]) => !result.ambiguous.has(path));
  for (const [path, place] of order) {
    if (path === "" || place.last - place.first + 1 < 5 || folded(place)) continue;
    const text = result.printed.get(path)!;
    const twin = order.find(([other, earlier]) =>
      earlier.last < place.first && !folded(earlier) && result.printed.get(other) === text);
    if (twin) chosen.push({ ...place, path, same: twin[0] });
  }

  for (const path of answer) {
    const place = span(result, path, "Answer");
    const hiding = chosen.find((fold) => overlaps({ first: fold.first + 1, last: fold.last }, place));
    if (hiding) throw new Error(`Answer "${path}" is inside the fold at "${hiding.path}"`);
  }

  chosen.sort((a, b) => a.first - b.first);
  const segments: Segment[] = [];
  const list: Fold[] = [];
  let next = 1;
  for (const { first, last, path, same } of chosen) {
    if (next < first) segments.push({ lines: [next, first - 1] });
    const fold: Fold = { line: first, from: first + 1, to: last, path, lines: last - first, ...(same ? { same } : {}) };
    segments.push({ fold });
    list.push(fold);
    next = last + 1;
  }
  if (next <= result.lines.length) segments.push({ lines: [next, result.lines.length] });
  return { layout: result, folds: list, segments };
}

/** The lines a segment shows or hides, in order: a fold's summary line, then its hidden lines. */
export function segmentLines(segment: Segment): [number, number] {
  return "lines" in segment ? segment.lines : [segment.fold.line, segment.fold.to];
}
