// Reads what someone pasted or typed and asks the library for a decision. Runs only in the browser,
// inside routes/inspect.ts, so a pasted response never leaves the tab.
import type { Decision, LookupInput, LookupResult, ResponseDecision } from "@pwngh/decline";
import { storedEntries } from "../../../clients/javascript/catalog-format.mjs";
import { rowId } from "../content/catalog.ts";
import { pairOf } from "./bridge.ts";
import { MAX_INPUT, TOO_LONG } from "./limits.ts";
import { locate } from "./locate.ts";
import { copyNote, noteParts } from "./note.ts";
import { operationLabel, providerFor } from "./operations.ts";
import { textStamp } from "./outcome.ts";
import { read, type Read } from "./read.ts";
import { put, reproduce } from "./reproduce.ts";
import { readLink, shareSpec } from "./share.ts";
import type { DecideCall, DecisionView, InspectorView, Match, MatchesView } from "./types.ts";

// The homepage's examples name their providers this way when the site is built. The receipt's Copy note loads
// with this code, which makes every other note.
export { copyNote, providerFor };

interface Binding {
  processor: string;
  api: string;
  format?: string;
  primary?: string[];
  extra?: string[];
  requestEnvelope?: { fields?: string[] };
  detailPrimary?: { field: string };
}

/** The fields an operation reads. */
function ownFields(binding: Binding) {
  return new Set([
    ...(binding.primary ?? []),
    ...(binding.extra ?? []),
    ...(binding.requestEnvelope?.fields ?? []),
    ...(binding.detailPrimary ? [binding.detailPrimary.field] : []),
  ]);
}

/**
 * Text for the wire readers, without the blank lines and spaces a copy picks up around it. A line keeps
 * the blanks that pad it to 94 characters, the length of a Nacha record.
 */
function wireText(text: string, trimmed: string) {
  if (trimmed.includes("\n") || trimmed.length >= 94) return trimmed;
  const line = text.slice(text.indexOf(trimmed)).split(/\r?\n/u)[0]!;
  return line.length >= 94 ? line.slice(0, 94) : trimmed;
}

interface Signal {
  field: string;
  index?: number;
  result: { sources?: unknown; code?: string; error?: string };
}

interface StoredRow {
  processor: string;
  api: string;
  field: string;
  code: string;
  codeRange?: { first: string; last: string };
}

/** The library's functions, bound to the catalog this tab loaded. */
export interface Engine {
  bindings: Record<string, Binding>;
  catalog: {
    dataVersion: string;
    entriesByScope: Record<string, unknown>;
    processors?: { processor: string; api: string; codePatterns?: Record<string, string | undefined> }[];
  };
  /** Every `processor|api|field` the catalog has codes for. */
  scopes: string[];
  lookup: (input: LookupInput) => LookupResult;
  decide: (input: object) => ResponseDecision | Decision | { error: string };
  inspect: (input: object) => { signals?: Signal[]; error?: string };
  detect: (input: unknown) => { detectedOperation?: string; error?: string; candidates?: string[] };
}

export interface Request {
  text: string;
  /** `processor operation`, or empty to detect it. */
  operation: string;
  /** A row id chosen from a list of matches. */
  pick?: string;
  /** A row id that search or Side by side loads into the box. */
  load?: string;
  /** An old `#inspect=` link. */
  shared?: string;
  /** Close the brackets a cut-off response leaves open, and read it. */
  close?: boolean;
  /** A receipt's link, `receipt=1&…` without its `#`. */
  link?: string;
}

function decision(engine: Engine, call: DecideCall, response: unknown, found: DecisionView["found"]): InspectorView {
  const result = engine.decide(response === undefined ? call : { ...call, response });
  if ("error" in result) {
    return result.error === "operation_required"
      ? { kind: "message", text: "Choose the provider and operation for this response.", reason: "choose-operation" }
      : { kind: "message", text: "This response does not fit the chosen operation. Check the operation and the response.", reason: "misfit" };
  }
  return { kind: "decision", call, result, provider: providerFor(call.processor), found, pair: pairOf(engine.lookup, result) };
}

/** `field: value` or `field=value` on one line, as copied from a log. */
function pair(text: string): Record<string, string> | undefined {
  const match = /^([\w.[\]-]+)\s*[:=]\s*(.+)$/u.exec(text);
  if (!match || text.includes("\n")) return;
  let value = match[2]!.trim();
  // `a=1&b=2` is a whole form response, read by the operation that sends it.
  if (/[&=<>]/u.test(value)) return;
  if (value.startsWith('"')) {
    try {
      value = JSON.parse(value);
    } catch {
      return;
    }
  }
  return typeof value === "string" ? { [match[1]!]: value } : undefined;
}

function isWire(binding: Binding) {
  return binding.format !== undefined;
}

// A true or false flag is in many providers' responses, so it does not tell which one sent it.
const FLAGS = new Set(["true", "false"]);

function matched(engine: Engine, name: string, response: unknown) {
  const binding = engine.bindings[name]!;
  try {
    const report = engine.inspect({ processor: binding.processor, operation: name.split(".")[1], response });
    return report.signals?.filter(({ result }) => result.sources && !FLAGS.has(result.code ?? "")).length ?? 0;
  } catch {
    return 0;
  }
}

/** The operations whose fields match the most codes in a response, when no key says which it is. */
function bestOperations(engine: Engine, response: unknown, wire: boolean) {
  let best = 0;
  let names: string[] = [];
  for (const name of Object.keys(engine.bindings).sort()) {
    if (name === "authorizeNet.status" || isWire(engine.bindings[name]!) !== wire) continue;
    const count = matched(engine, name, response);
    if (count > best) [best, names] = [count, [name]];
    else if (count && count === best) names.push(name);
  }
  return names;
}

function choose(engine: Engine, names: string[]): InspectorView {
  return {
    kind: "choose",
    operations: names.map((name) => ({
      value: `${engine.bindings[name]!.processor} ${name.split(".")[1]}`,
      label: operationLabel(name, engine.bindings[name]!),
    })),
  };
}

function viaOperation(engine: Engine, name: string, response: unknown, found: DecisionView["found"]) {
  const { processor } = engine.bindings[name]!;
  return decision(engine, { processor, operation: name.split(".")[1] }, response, found);
}

function asMatch(processor: string, api: string, field: string, result: LookupResult): Match[] {
  if (!("sources" in result)) return [];
  const { name, slug } = providerFor(processor);
  return [
    {
      id: rowId(processor, api, field, result.code),
      processor,
      provider: name,
      slug,
      api,
      field,
      code: result.code,
      reason: result.reason,
      action: result.baseAction,
      card: result.cardStatus,
    },
  ];
}

function lastName(path: string) {
  return path.replaceAll("[]", "").split(".").pop()!;
}

interface Leaf {
  path: string;
  value: string | number;
  /** The object the value sits in. */
  holder: object;
}

/** Every string or number with its path and the object it sits in, up to a limit. */
function leaves(value: unknown, path = "", holder: object = {}, out: Leaf[] = [], depth = 0): Leaf[] {
  if (out.length > 256 || depth > 32) return out;
  if (typeof value === "string" || typeof value === "number") {
    if (path) out.push({ path, value, holder });
  } else if (Array.isArray(value)) {
    for (const item of value) leaves(item, `${path}[]`, holder, out, depth + 1);
  } else if (value && typeof value === "object") {
    for (const [key, child] of Object.entries(value)) leaves(child, path ? `${path}.${key}` : key, value, out, depth + 1);
  }
  return out;
}

/** An object placed where a catalog field keeps its last key: `{ errors: [value] }` for `errors[].code`. */
function placed(field: string, value: object) {
  return field
    .split(".")
    .slice(0, -1)
    .reduceRight<object>((inner, key) => (key.endsWith("[]") ? { [key.slice(0, -2)]: [inner] } : { [key]: inner }), value);
}

/**
 * Whether the library refuses a response for this field: an operation of the field's API rejects it
 * whole or reads the field without a catalog code, and none reads the code. That leaves out another
 * family's webhook, a flag sent as text and a number where codes are text.
 */
function refused(engine: Engine, processor: string, api: string, field: string, response: object) {
  let refusal = false;
  for (const [name, binding] of Object.entries(engine.bindings)) {
    if (binding.processor !== processor || binding.api !== api || name === "authorizeNet.status") continue;
    let report: ReturnType<Engine["inspect"]>;
    try {
      report = engine.inspect({ processor, operation: name.split(".")[1], response });
    } catch {
      continue;
    }
    const signal = report.signals?.find((item) => item.field === field);
    if (signal?.result.sources) return false;
    if (report.error || signal) refusal = true;
  }
  return refusal;
}

const STOPS = new Set(["stop", "stop_recurring", "pause_customer_transfers"]);
const stops = (match: Match) => STOPS.has(match.action);

/**
 * Catalog rows whose field has the same name as a key in the snippet and whose code is its value,
 * unless the library refuses that reading. Values from several keys are fields the response carries
 * together, so any stop comes first.
 */
function fieldMatches(engine: Engine, json: object): Omit<MatchesView, "kind" | "bare"> {
  const found: Match[] = [];
  let values = 0;
  for (const { path, value, holder } of leaves(json)) {
    const name = lastName(path);
    const before = found.length;
    for (const scope of engine.scopes) {
      const [processor = "", api = "", field = ""] = scope.split("|");
      if (lastName(field) !== name) continue;
      const result = engine.lookup({ processor, api, field, code: String(value) });
      // A key where the field sits is read with the whole response, so the rules on other keys apply.
      // Elsewhere, as in `"error.decline_code": "lost_card"`, it goes under its last name beside its keys.
      const response = path === field ? json : placed(field, { ...holder, [name]: value });
      if (!("sources" in result) || refused(engine, processor, api, field, response)) continue;
      for (const match of asMatch(processor, api, field, result)) {
        if (!found.some(({ id }) => id === match.id)) found.push(match);
      }
    }
    if (found.length > before) values++;
  }
  return { matches: [...found.filter(stops), ...found.filter((match) => !stops(match))], values };
}

function codeMatches(engine: Engine, code: string) {
  return engine.scopes.flatMap((scope) => {
    const [processor = "", api = "", field = ""] = scope.split("|");
    return asMatch(processor, api, field, engine.lookup({ processor, api, field, code }));
  });
}

function fromMatches(engine: Engine, view: Omit<MatchesView, "kind">): InspectorView | undefined {
  if (view.matches.length > 1) return { kind: "matches", ...view };
  const [only] = view.matches;
  if (only) return decision(engine, { processor: only.processor, api: only.api, field: only.field, code: only.code }, undefined, "code");
}

/** A row id from a list of matches, read back into the call that decides it. */
function picked(engine: Engine, id: string): InspectorView {
  const [processor = "", api = "", field = "", code = ""] = id
    .split(":")
    .slice(1)
    .map((part) => decodeURIComponent(part.replaceAll("~", "%")));
  if (!engine.scopes.includes([processor, api, field].join("|")) || rowId(processor, api, field, code) !== id) {
    return { kind: "message", text: "That code is not in this catalog.", reason: "unknown-row" };
  }
  return decision(engine, { processor, api, field, code }, undefined, "code");
}

/**
 * A catalog row as a response that reproduces it: the row's code alone at its field, read by the first
 * operation of its API where that code is the only value read and the decision is that code's own, as
 * the primary or a stop. The box takes that response. A row no operation reproduces is decided as a
 * field, and the box takes its code.
 */
export function loadRow(engine: Engine, id: string): InspectorView {
  const view = picked(engine, id);
  if (view.kind !== "decision") return view;
  const { processor, api = "", field = "", code = "" } = view.call;
  const named = { scope: `Loaded · ${api} / ${field}`, status: `Loaded ${view.provider.name} ${field} ${code}. ` };
  const text = JSON.stringify(placed(field, { [lastName(field)]: code }), null, 2);
  for (const [name, binding] of Object.entries(engine.bindings)) {
    if (binding.processor !== processor || binding.api !== api || !ownFields(binding).has(field)) continue;
    const operation = `${processor} ${name.split(".")[1]}`;
    const read = inspectText(engine, { text, operation });
    if (read.kind !== "decision" || !("report" in read.result)) continue;
    const { report, stops } = read.result;
    const [signal] = report.signals;
    const entry = signal?.result;
    if (
      report.signals.length === 1 &&
      signal!.field === field &&
      entry &&
      "sources" in entry &&
      entry.code === code &&
      (report.primary === entry || stops.some(({ signalIndex }) => signalIndex === 0))
    ) {
      return { ...read, found: "load", loaded: { text, operation, ...named } };
    }
  }
  return { ...view, found: "load", loaded: { text: code, operation: "", ...named } };
}

const SHARED = "#inspect=";
const INVALID_LINK: InspectorView = {
  kind: "message",
  text: "This example link is invalid or belongs to a different catalog version.",
  reason: "old-link",
};

/**
 * The rows an old `#inspect=` link names: `[1, dataVersion, [[row, code, item]]]`, where `row` counts
 * the catalog's stored rows in order, and `code` is set only for a code inside a range row.
 */
function sharedView(engine: Engine, hash: string): InspectorView {
  if (!hash.startsWith(SHARED) || hash.length > 2048) return INVALID_LINK;
  let payload: unknown;
  try {
    payload = JSON.parse(decodeURIComponent(hash.slice(SHARED.length)));
  } catch {
    return INVALID_LINK;
  }
  if (!Array.isArray(payload) || payload.length !== 3 || payload[0] !== 1 || payload[1] !== engine.catalog.dataVersion) {
    return INVALID_LINK;
  }
  const items: unknown = payload[2];
  if (!Array.isArray(items) || !items.length || items.length > 64) return INVALID_LINK;
  const rows = [...(storedEntries(engine.catalog) as Iterable<StoredRow>)];
  const matches: Match[] = [];
  for (const item of items) {
    if (!Array.isArray(item) || item.length !== 3) return INVALID_LINK;
    const [id, code, index] = item as unknown[];
    if (!Number.isSafeInteger(id) || (id as number) < 0 || (id as number) >= rows.length) return INVALID_LINK;
    const row = rows[id as number]!;
    const range = row.codeRange;
    const inRange =
      typeof code === "string" && range && /^\d+$/.test(code) && code.length === range.first.length && range.first <= code && code <= range.last;
    if (code !== null && !inRange) return INVALID_LINK;
    if (index !== null && (!Number.isSafeInteger(index) || (index as number) < 0 || (index as number) > 2047)) return INVALID_LINK;
    const value = (code as string | null) ?? row.code;
    const { processor, api, field } = row;
    for (const match of asMatch(processor, api, field, engine.lookup({ processor, api, field, code: value }))) {
      if (!matches.some(({ id: other }) => other === match.id)) matches.push(match);
    }
  }
  return matches.length ? { kind: "matches", bare: false, shared: true, matches } : INVALID_LINK;
}

const NO_MATCH = "No catalog match. Choose the provider and operation, or check the response.";
const EMPTY = "This JSON has no fields to read.";

/**
 * A receipt's link read back. Its codes as a response, read with its operation, give the box's text and a
 * receipt on the link's tab. Rows of an API give their decision, or a list to choose from when there are several.
 */
function linked(engine: Engine, fragment: string): InspectorView {
  const link = readLink(engine, fragment);
  if ("kind" in link) return link;
  const { share, tab } = link;
  const { processor, api = "", items } = share;
  // The receipt and the status name the link, as they name a loaded row.
  const named = { scope: "Shared link", status: "Shared link. " };
  const extra = {
    found: "link" as const,
    tab,
    ...(share.version !== engine.catalog.dataVersion && { madeWith: `Made with catalog ${share.version}; read here with this page's catalog.` }),
  };
  if (share.mode === "rows") {
    const matches = items
      .flatMap(({ field, code }) => asMatch(processor, api, field, engine.lookup({ processor, api, field, code })))
      .filter((match, i, all) => all.findIndex(({ id }) => id === match.id) === i);
    if (matches.length > 1) return { kind: "matches", bare: false, shared: true, matches };
    const [{ field, code }] = matches as [Match];
    const view = decision(engine, { processor, api, field, code }, undefined, "link");
    return view.kind === "decision" ? { ...view, ...extra, loaded: { text: code, operation: "", ...named } } : view;
  }
  const response = {};
  for (const { field, index, code } of items) put(response, field, index, code);
  const text = JSON.stringify(response, null, 2);
  const operation = `${processor} ${share.operation}`;
  const view = inspectText(engine, { text, operation });
  return view.kind === "decision" ? { ...view, ...extra, loaded: { text, operation, ...named } } : view;
}

/** What the box holds, read. Every decision carries what its link would hold. */
export function inspectText(engine: Engine, request: Request): InspectorView {
  const view = inspectRequest(engine, request);
  if (view.kind !== "decision") return view;
  const out = view.share ? view : withShare(view, shareSpec(engine, view, true));
  return { ...out, note: noteParts(out, engine.catalog.dataVersion) };
}

const withShare = (view: DecisionView, share: DecisionView["share"]): DecisionView => (share ? { ...view, share } : view);

function inspectRequest(engine: Engine, { text, operation, pick, shared, close, load, link }: Request): InspectorView {
  if (link) return linked(engine, link);
  if (shared) return sharedView(engine, shared);
  if (load || pick) {
    try {
      return load ? loadRow(engine, load) : picked(engine, pick!);
    } catch {
      return { kind: "message", text: "That code is not in this catalog.", reason: "unknown-row" };
    }
  }
  const trimmed = text.trim();
  if (!trimmed) return { kind: "message", text: "Paste a response or type a code.", reason: "empty" };
  if (text.length > MAX_INPUT) return { kind: "message", text: TOO_LONG, reason: "too-long" };

  // Text that opens like JSON is never a code or a form body. JSON cut off part way is not read as far as
  // it goes unless asked, since a stop in the part that was cut off would vanish without a word.
  const reading = read(text, { close });
  if (reading.error) return { kind: "invalid", error: reading.error, repairs: reading.repairs };
  const view = inspectValue(engine, text, trimmed, operation, reading.value);
  return view.kind === "decision" ? traced(engine, view, reading, text) : view;
}

/** A decision with the text it was read from, how that was read, and where in it each value it read sits. */
function traced(engine: Engine, view: DecisionView, reading: Read, text: string): DecisionView {
  const out: DecisionView = { ...view, stamp: textStamp(text) };
  if (reading.repairs.length) out.repairs = reading.repairs;
  const { result, call } = view;
  // A field decision reads one value, the code it was found by.
  const signals: Signal[] = "report" in result ? result.report.signals : [{ field: call.field!, result: { code: call.code } }];
  if (reading.value !== null && typeof reading.value === "object") {
    const sources = locate(reading, text, signals, engine, call);
    if (sources.length) out.sources = sources;
    const reproduction = reproduce(engine, view, reading, sources);
    if (reproduction) out.reproduction = reproduction;
    // A link never holds an operation's literals, so a response that needs one to decide links to its rows.
    return withShare(out, shareSpec(engine, out, reproduction?.literals));
  }
  return out;
}

/** Reads what the box holds once it is known whether it is JSON: a response, part of one, a code or a wire format. */
function inspectValue(engine: Engine, text: string, trimmed: string, operation: string, parsed: unknown): InspectorView {
  const json = parsed ?? pair(trimmed);
  const structured = json !== null && typeof json === "object";
  if (structured && !leaves(json).length) return { kind: "message", text: EMPTY, reason: "no-fields" };

  if (operation) {
    const [processor = "", name = ""] = operation.split(" ");
    const binding = Object.entries(engine.bindings).find(([key, b]) => b.processor === processor && key.endsWith(`.${name}`));
    if (!binding) return { kind: "message", text: "Choose an operation from the list.", reason: "unknown-operation" };
    if (isWire(binding[1])) {
      // The form, Heartland, Nacha and ISO 8583 readers take a decoded JSON object too. Only Elavon needs
      // XML. A `field=value` line is a form body, so it goes as written, percent-encoding and all.
      const decoded = parsed !== null && typeof parsed === "object";
      return viaOperation(engine, binding[0], decoded ? parsed : wireText(text, trimmed), "chosen");
    }
    const view = viaOperation(engine, binding[0], structured ? json : trimmed, "chosen");
    // Part of a response, like `decline_code: "do_not_honor"`, names a field of the chosen provider
    // without its parents. Its key names find the field, as they do with no operation chosen.
    if (structured && view.kind === "decision" && "report" in view.result && !view.result.report.signals.length) {
      const { matches, values } = fieldMatches(engine, json);
      const fields = ownFields(binding[1]);
      const own = matches.filter(
        (match) => match.processor === binding[1].processor && match.api === binding[1].api && fields.has(match.field),
      );
      return fromMatches(engine, { bare: false, matches: own, ...(values !== undefined && { values }) }) ?? view;
    }
    return view;
  }

  if (structured) {
    const detected = engine.detect(json);
    const name = detected.detectedOperation;
    if (name && !detected.error) return viaOperation(engine, name, json, "detected");
    // The library knows the operation and refuses the response. Its fields are not read some other way.
    if (name) {
      const label = operationLabel(name, engine.bindings[name]!);
      const text = `This response has the keys of ${label} but does not fit that operation. Check the response.`;
      return { kind: "message", text, reason: "refused" };
    }
    if (detected.error === "ambiguous_operation" && detected.candidates?.length) return choose(engine, detected.candidates);
    const best = bestOperations(engine, json, false);
    if (best.length === 1) return viaOperation(engine, best[0]!, json, "fields");
    if (best.length > 1) return choose(engine, best);
    return fromMatches(engine, { bare: false, ...fieldMatches(engine, json) }) ?? { kind: "message", text: NO_MATCH, reason: "no-match" };
  }

  // A code on its own: one word, as a gateway sends it. A code in JSON quotes is the code inside them.
  const code = typeof json === "string" ? json : trimmed;
  if (/^\S{1,128}$/u.test(code) && !/[<=&]/u.test(code)) {
    return (
      fromMatches(engine, { bare: true, matches: codeMatches(engine, code) }) ?? {
        kind: "message",
        text: "No field has this exact code. Search codes and meanings instead.",
        reason: "bare-code",
        search: code,
      }
    );
  }

  // Form fields, XML, a Nacha return entry or an ISO 8583 message, without the blank lines and spaces
  // a copy picks up around it.
  const wire = wireText(text, trimmed);
  const best = bestOperations(engine, wire, true);
  if (best.length === 1) return viaOperation(engine, best[0]!, wire, "fields");
  if (best.length > 1) return choose(engine, best);
  if (/^[\w\s'-]{3,128}$/u.test(trimmed)) {
    const text = "No field has this exact code. Search codes and meanings instead.";
    return { kind: "message", text, reason: "bare-code", search: trimmed };
  }
  return { kind: "message", text: NO_MATCH, reason: "no-match" };
}
