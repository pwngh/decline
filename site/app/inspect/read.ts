// The lenient reader: JSON and the near-JSON people paste, with where each key and value sits in the box.
// Repairs apply to the parsed copy only; the box's text never changes. No message built from what this
// returns quotes the text: an error names a line, a column and kinds of token.
import type { ParseError, Repair, RepairKind, Span } from "./types.ts";

export interface Read {
  /** "json" for an object or array, "code" for a quoted code alone, "text" for anything else. */
  format: "json" | "code" | "text";
  value?: unknown;
  /** Where the JSON starts and ends, inside an HTTP or curl envelope or after a log prefix. */
  body: { start: number; end: number };
  /** Canonical JSONPath (`$.a.b[0].c`) to where each key and value sits in the text. */
  spans: Map<string, { key?: Span; value: Span }>;
  /** The keys and values that a later same key replaced: still in the text, and nowhere in the value. */
  replaced: Span[];
  repairs: Repair[];
  error?: ParseError;
  /** The text read in place of a cut-off one: its brackets closed, when that leaves a field to read. */
  closed?: string;
}

/** Where reading stopped and what it expected there. */
class Failure {
  at: number;
  expected: string;
  constructor(at: number, expected: string) {
    this.at = at;
    this.expected = expected;
  }
}

const NUMBER = /-?(?:0|[1-9]\d*)(?:\.\d+)?(?:[eE][+-]?\d+)?/y;
/** Deeper than this, a response is no response: reading stops there rather than run out of stack. */
const DEPTH = 500;
const WORD = /[A-Za-z_$][\w$]*/y;
/** The words a value can be, and whether it is Python's spelling. */
const WORDS = new Map<string, { value: unknown; python: boolean }>([
  ["true", { value: true, python: false }],
  ["false", { value: false, python: false }],
  ["null", { value: null, python: false }],
  ["True", { value: true, python: true }],
  ["False", { value: false, python: true }],
  ["None", { value: null, python: true }],
]);
const ESCAPES = new Map(Object.entries({ '"': '"', "'": "'", "\\": "\\", "/": "/", b: "\b", f: "\f", n: "\n", r: "\r", t: "\t" }));

/** The offset each line starts at. */
export function lineStarts(text: string) {
  const starts = [0];
  for (let i = text.indexOf("\n"); i !== -1; i = text.indexOf("\n", i + 1)) starts.push(i + 1);
  return starts;
}

/** The 1-based line and column of an offset. */
export function place(starts: number[], offset: number) {
  let low = 0;
  let high = starts.length - 1;
  while (low < high) {
    const middle = (low + high + 1) >> 1;
    if (starts[middle]! <= offset) low = middle;
    else high = middle - 1;
  }
  return { line: low + 1, column: offset - starts[low]! + 1 };
}

/** What kind of token starts with this character. */
function kind(char: string | undefined): ParseError["found"] {
  if (char === undefined) return "the end of the text";
  if (char === '"' || char === "'") return "a string";
  if (/\d/u.test(char)) return "a digit";
  if (/[\p{L}_$]/u.test(char)) return "a letter";
  return "a symbol";
}

/** A key as the canonical path writes it: `.name` when it can, else `["name"]`. */
const step = (key: string) => (/^[A-Za-z_$][\w$]*$/u.test(key) ? `.${key}` : `[${JSON.stringify(key)}]`);

type Notes = Map<RepairKind, { count: number; lines: Set<number> }>;

/**
 * Parses `text` from `start` to `end` as one JSON value, or as `"key": value` members without their
 * braces (`wrapped`), accepting single quotes, comments, trailing commas, unquoted keys and Python's
 * True, False and None. Throws a Failure where it stops.
 */
function parse(text: string, start: number, end: number, wrapped: boolean, starts: number[]) {
  const spans: Read["spans"] = new Map();
  const replaced: Span[] = [];
  const notes: Notes = new Map();
  let pos = start;
  let depth = 0;

  const span = (from: number, to: number): Span => ({ start: from, end: to, ...place(starts, from) });
  function note(repair: RepairKind, at: number) {
    const found = notes.get(repair) ?? { count: 0, lines: new Set<number>() };
    found.count++;
    found.lines.add(place(starts, at).line);
    notes.set(repair, found);
  }

  /** Skips spaces and comments. */
  function skip() {
    for (;;) {
      while (pos < end && /\s/u.test(text[pos]!)) pos++;
      if (text[pos] !== "/" || pos + 1 >= end) return;
      const next = text[pos + 1];
      if (next === "/") {
        note("comment", pos);
        const line = text.indexOf("\n", pos);
        pos = line === -1 || line > end ? end : line;
      } else if (next === "*") {
        note("comment", pos);
        const close = text.indexOf("*/", pos + 2);
        pos = close === -1 || close + 2 > end ? end : close + 2;
      } else return;
    }
  }

  function string(): string {
    const quote = text[pos]!;
    const from = pos++;
    let out = "";
    for (;;) {
      if (pos >= end) throw new Failure(end, "a closing quote");
      const char = text[pos]!;
      if (char === quote) break;
      if (char === "\n" || char === "\r") throw new Failure(pos, "a closing quote");
      if (char !== "\\") {
        out += char;
        pos++;
        continue;
      }
      if (pos + 1 >= end) throw new Failure(end, "a closing quote");
      const escaped = text[pos + 1]!;
      if (escaped === "u" && /^[\da-fA-F]{4}$/u.test(text.slice(pos + 2, pos + 6)) && pos + 6 <= end) {
        out += String.fromCharCode(parseInt(text.slice(pos + 2, pos + 6), 16));
        pos += 6;
      } else if (ESCAPES.has(escaped)) {
        out += ESCAPES.get(escaped);
        pos += 2;
      } else throw new Failure(pos, "a valid escape");
    }
    pos++;
    if (quote === "'") note("single-quote", from);
    return out;
  }

  function word() {
    WORD.lastIndex = pos;
    const found = WORD.exec(text);
    return found && pos + found[0].length <= end ? found[0] : undefined;
  }

  function value(path: string): unknown {
    skip();
    const from = pos;
    const char = text[pos];
    let found: unknown;
    if (pos >= end) throw new Failure(end, "a value");
    if ((char === "{" || char === "[") && ++depth > DEPTH) throw new Failure(pos, `at most ${DEPTH} levels of nesting`);
    if (char === "{") found = object(path);
    else if (char === "[") found = array(path);
    else if (char === '"' || char === "'") found = string();
    else if (char === "-" || /\d/u.test(char!)) {
      NUMBER.lastIndex = pos;
      const number = NUMBER.exec(text);
      if (!number || pos + number[0].length > end) throw new Failure(pos, "a value");
      pos += number[0].length;
      found = Number(number[0]);
    } else {
      const name = word();
      const literal = name === undefined ? undefined : WORDS.get(name);
      if (name === undefined || !literal) throw new Failure(pos, "a value");
      if (literal.python) note("python-literal", pos);
      pos += name.length;
      found = literal.value;
    }
    if (char === "{" || char === "[") depth--;
    spans.set(path, { ...spans.get(path), value: span(from, pos) });
    return found;
  }

  function key(expected: string) {
    const from = pos;
    const char = text[pos];
    if (pos < end && (char === '"' || char === "'")) return { name: string(), from };
    const name = pos < end ? word() : undefined;
    if (name === undefined) throw new Failure(pos >= end ? end : pos, expected);
    note("unquoted-key", pos);
    pos += name.length;
    return { name, from };
  }

  function forget(path: string, held: unknown) {
    if (!held || typeof held !== "object") return;
    for (const [name, inner] of Object.entries(held)) {
      const child = path + (Array.isArray(held) ? `[${name}]` : step(name));
      spans.delete(child);
      forget(child, inner);
    }
  }

  function object(path: string, bare = false) {
    // Built as JSON.parse builds it: every key an own property, even `__proto__`.
    const out: Record<string, unknown> = {};
    if (!bare) pos++;
    const closing = () => !bare && text[pos] === "}" && pos < end;
    skip();
    if (closing()) {
      pos++;
      return out;
    }
    for (;;) {
      skip();
      const { name, from } = key(bare ? "a field name" : "a field name or a closing brace");
      const to = pos;
      skip();
      if (text[pos] !== ":" || pos >= end) throw new Failure(pos >= end ? end : pos, "a colon");
      pos++;
      const child = path + step(name);
      // The last of two same keys wins, so what the first one held is gone from the value, and its places with it.
      if (Object.hasOwn(out, name)) {
        const old = spans.get(child)!;
        replaced.push({ ...old.key!, end: old.value.end });
        forget(child, out[name]);
      }
      Object.defineProperty(out, name, { value: value(child), enumerable: true, writable: true, configurable: true });
      spans.set(child, { key: span(from, to), value: spans.get(child)!.value });
      skip();
      if (bare && pos >= end) return out;
      if (text[pos] === "," && pos < end) {
        const comma = pos++;
        skip();
        // Lines copied out of a longer response end in a comma. That is not worth a note.
        if (bare && pos >= end) return out;
        if (closing()) {
          note("trailing-comma", comma);
          pos++;
          return out;
        }
        continue;
      }
      if (closing()) {
        pos++;
        return out;
      }
      throw new Failure(pos >= end ? end : pos, bare ? "a comma or the end of the text" : "a comma or a closing brace");
    }
  }

  function array(path: string) {
    const out: unknown[] = [];
    pos++;
    const closing = () => text[pos] === "]" && pos < end;
    skip();
    if (closing()) {
      pos++;
      return out;
    }
    for (;;) {
      skip();
      if (pos >= end || text[pos] === "," || text[pos] === "]") throw new Failure(pos >= end ? end : pos, "a value");
      out.push(value(`${path}[${out.length}]`));
      skip();
      if (text[pos] === "," && pos < end) {
        const comma = pos++;
        skip();
        if (closing()) {
          note("trailing-comma", comma);
          pos++;
          return out;
        }
        continue;
      }
      if (closing()) {
        pos++;
        return out;
      }
      throw new Failure(pos >= end ? end : pos, "a comma or a closing bracket");
    }
  }

  const root = wrapped ? object("$", true) : value("$");
  skip();
  if (pos < end) throw new Failure(pos, "the end of the text");
  if (wrapped) spans.set("$", { value: span(start, end) });
  return { value: root, spans, replaced, notes };
}

/**
 * The brackets left open at `end`, whether the text stops inside a string, its last `,`, `{` or `[`
 * outside strings and comments, and its last character that is no space or comment.
 */
function scan(text: string, start: number, end: number) {
  const open: string[] = [];
  let last = -1;
  let tail = "";
  for (let i = start; i < end; i++) {
    const char = text[i]!;
    if (char === '"' || char === "'") {
      let j = i + 1;
      while (j < end && text[j] !== char && text[j] !== "\n") j += text[j] === "\\" ? 2 : 1;
      if (j >= end || text[j] !== char) return { closers: open.reverse().join(""), quoted: true, last, tail: char };
      i = j;
      tail = char;
    } else if (char === "/" && text[i + 1] === "/") {
      const line = text.indexOf("\n", i);
      i = line === -1 || line >= end ? end : line;
    } else if (char === "/" && text[i + 1] === "*") {
      const close = text.indexOf("*/", i + 2);
      i = close === -1 || close + 2 > end ? end : close + 1;
    } else if (!/\s/u.test(char)) {
      tail = char;
      if (char === "{" || char === "[") {
        open.push(char === "{" ? "}" : "]");
        last = i;
      } else if (char === "}" || char === "]") open.pop();
      else if (char === ",") last = i;
    }
  }
  return { closers: open.reverse().join(""), quoted: false, last, tail };
}

/**
 * A cut-off object or array with its brackets closed: as it stands when it stops after a whole string or
 * bracket, then without the member it stops in. A number or word at the end may be cut short.
 */
function closings(text: string, start: number, end: number) {
  const { closers, quoted, last, tail } = scan(text, start, end);
  if (!closers || last < 0) return [];
  let head = text[last] === "," ? last : last + 1;
  // A bracket opened after a comma starts the member that was cut off: it goes with its comma.
  const before = text.slice(start, last).trimEnd();
  if (text[last] !== "," && before.endsWith(",")) head = start + before.length - 1;
  const whole = !quoted && /["'\]}]/u.test(tail) ? [text.slice(0, end) + closers] : [];
  return [...whole, text.slice(0, head) + scan(text, start, head).closers];
}

/** Whether a closed value still holds a value that is no empty object or array, so closing it leaves something to read. */
const holds = (value: unknown): boolean =>
  value !== null && typeof value === "object" ? Object.values(value).some(holds) : true;

const HTTP = /^(?:HTTP\/\d(?:\.\d)?[ \t]+\d{3}\b|(?:GET|POST|PUT|PATCH|DELETE|HEAD|OPTIONS)[ \t]+\S+[ \t]+HTTP\/\d)/u;
const CURL = /(?:^|\s)(?:-d|--data|--data-raw|--data-binary|--data-ascii)(?:\s+|=)(['"])/gu;

/** Where the body starts and ends once a byte order mark, an HTTP head or a curl command is set aside. */
function envelope(text: string) {
  const kinds: { kind: RepairKind; at: number }[] = [];
  let start = 0;
  let end = text.length;
  if (text.startsWith("\uFEFF")) {
    kinds.push({ kind: "bom", at: 0 });
    start = 1;
  }
  const lead = text.slice(start).search(/\S/u);
  const first = lead === -1 ? end : start + lead;
  if (HTTP.test(text.slice(first))) {
    const blank = /\r?\n[ \t]*\r?\n/u.exec(text.slice(first));
    if (blank) {
      kinds.push({ kind: "http-headers", at: first });
      start = first + blank.index + blank[0].length;
    }
  } else if (/^curl\s/u.test(text.slice(first))) {
    CURL.lastIndex = first;
    const data = CURL.exec(text);
    if (data) {
      const quote = data[1]!;
      const from = data.index + data[0].length;
      const close = text.indexOf(quote, from);
      // Inside double quotes the shell would unescape the body, so its places would not match the box.
      if (close !== -1 && !(quote === '"' && text.slice(from, close).includes("\\"))) {
        kinds.push({ kind: "curl", at: first });
        start = from;
        end = close;
      }
    }
  }
  return { start, end, kinds };
}

/**
 * Reads pasted text as JSON where it can. Text that opens with `{` or `[`, inside any envelope, is JSON:
 * it gives a value or an error. A quoted code alone gives the code. `"key": value` lines give an object.
 * Anything else is left to the other readers. A cut-off text is closed only when `close` asks for it.
 */
export function read(text: string, options: { close?: boolean } = {}): Read {
  const starts = lineStarts(text);
  const { start: outer, end, kinds } = envelope(text);
  const lead = text.slice(outer, end).search(/\S/u);
  const start = lead === -1 ? end : outer + lead;
  const base = { body: { start, end }, spans: new Map(), replaced: [] as Span[], repairs: [] as Repair[] };
  if (start >= end) return { format: "text", ...base };

  function repairs(notes: Notes, extra: { kind: RepairKind; at: number }[]) {
    for (const { kind: repair, at } of extra) {
      const found = notes.get(repair) ?? { count: 0, lines: new Set<number>() };
      found.count++;
      found.lines.add(place(starts, at).line);
      notes.set(repair, found);
    }
    return [...notes].map(([repair, { count, lines }]) => ({ kind: repair, count, lines: [...lines].sort((a, b) => a - b) }));
  }

  function attempt(from: number, wrapped: boolean, extra: { kind: RepairKind; at: number }[]): Read {
    try {
      const { value, spans, replaced, notes } = parse(text, from, end, wrapped, starts);
      return { format: "json", value, body: { start: from, end }, spans, replaced, repairs: repairs(notes, extra) };
    } catch (error) {
      if (!(error instanceof Failure)) throw error;
      const { closers } = scan(text, from, end);
      const atEnd = error.at >= end;
      let closed: { text: string; parsed: ReturnType<typeof parse> } | undefined;
      if (atEnd && closers) {
        for (const candidate of closings(text, from, end)) {
          try {
            const parsed = parse(candidate, from, candidate.length, wrapped, lineStarts(candidate));
            if (holds(parsed.value)) {
              closed = { text: candidate, parsed };
              break;
            }
          } catch {
            // Try the next way of closing it.
          }
        }
      }
      if (closed && options.close) {
        const { value, spans, replaced, notes } = closed.parsed;
        const fixed = [...repairs(notes, extra), { kind: "closed-brackets" as const, count: closers.length, lines: [] }];
        return { format: "json", value, body: { start: from, end }, spans, replaced, repairs: fixed, closed: closed.text };
      }
      const at = Math.min(error.at, end);
      const parseError: ParseError = {
        ...place(starts, at),
        offset: at,
        expected: error.expected,
        found: atEnd ? "the end of the text" : kind(text[at]),
        open: closers.length,
        closable: closed !== undefined,
      };
      return { format: "json", body: { start: from, end }, spans: new Map(), replaced: [], repairs: repairs(new Map(), extra), error: parseError };
    }
  }

  const char = text[start];
  if (char === "{" || char === "[") {
    const json = attempt(start, false, kinds);
    if (!json.error || json.error.found === "the end of the text" || json.error.line !== place(starts, start).line) return json;
    // A log line that opens with a bracketed time, such as `[12:00:01] ERROR {…}`.
    const brace = /[\s:]\{/u.exec(text.slice(start, starts[place(starts, start).line] ?? end));
    if (!brace) return json;
    const logged = attempt(start + brace.index + 1, false, [...kinds, { kind: "log-prefix", at: start }]);
    return logged.error ? json : logged;
  }
  if (char === '"' || char === "'") {
    // A quoted code alone is the code. A quoted key and a colon start `"key": value` lines.
    try {
      const code = parse(text, start, end, false, starts);
      if (typeof code.value === "string") {
        const extra = [...kinds, { kind: "quoted-code" as const, at: start }];
        return { format: "code", value: code.value, ...base, repairs: repairs(code.notes, extra) };
      }
    } catch {
      // Not one value: perhaps lines of members.
    }
    const after = /^(?:"(?:[^"\\\n]|\\.)*"|'(?:[^'\\\n]|\\.)*')\s*:/u.test(text.slice(start, end));
    return after ? attempt(start, true, kinds) : { format: "text", ...base };
  }
  // A log line before the JSON, such as `2026-12-17T10:00:00Z ERROR payment failed: {…}`. Only a prefix
  // that is no form, XML or quoted text, and only JSON that reads to the end.
  const line = text.slice(start, starts[place(starts, start).line] ?? end);
  const prefix = /^[^{["'<=&`]*?[\s:](?=\{|\[\s*\{)/u.exec(line);
  // `error: {…}` is one member of a response, which the other readers take as it is.
  if (prefix && !/^[\w.[\]-]+\s*:\s*$/u.test(prefix[0])) {
    const logged = attempt(start + prefix[0].length, false, [...kinds, { kind: "log-prefix", at: start }]);
    if (!logged.error) return logged;
  }
  return { format: "text", ...base };
}
