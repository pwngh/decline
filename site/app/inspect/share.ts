// A receipt as a link, `#receipt=1&…`: the provider, the operation or the API, and the fields read with their
// catalog codes (8.1 of the homepage spec). `shareSpec` makes what a link would hold when a read settles, and
// `readLink` reads one back. Nothing pasted goes into a link: a field enters only with a code the catalog maps
// for it. The link itself is written only when Copy link is pressed (link.ts).
import { put, same } from "./reproduce.ts";
import type { Engine } from "./run.ts";
import type { DecisionView, MessageView, ShareSpec, Tab } from "./types.ts";
import { bindings, catalogFields } from "./vocabulary.ts";

/** A link holds at most this many fields. */
const ITEMS = 32;
/** The last item of an array a link names. */
const LAST = 999;

const INVALID: MessageView = {
  kind: "message",
  text: "This link could not be read. It may be cut off or belong to another catalog.",
  reason: "invalid-link",
};
const NEWER: MessageView = { kind: "message", text: "This link needs a newer version of this page.", reason: "newer-link" };
const TABS: Partial<Record<string, Tab>> = { summary: "Summary", json: "JSON", code: "Code" };

/**
 * The fields a link to a decision holds, each with its catalog code: the primary first, then stops, then the
 * rest. A link names the operation when deciding those codes alone gives the receipt's result, else it lists
 * them as catalog rows of the API. A field decision is one row. A decision with no catalog code has no link.
 * `rows` keeps a link to rows: a response that needed an operation's literal to decide, or one not read as JSON.
 * Rows of a response with no primary say its outcome was unresolved, as a row alone would give its own meaning.
 */
export function shareSpec(engine: Engine, view: DecisionView, rows = false): ShareSpec | undefined {
  const { call, result } = view;
  const version = engine.catalog.dataVersion;
  if (!("report" in result)) {
    return { mode: "rows", processor: call.processor, api: call.api!, items: [{ field: call.field!, code: call.code! }], omitted: 0, version };
  }
  const { signals, primary, processor, api } = result.report;
  const stops = new Set(result.stops.map(({ signalIndex }) => signalIndex));
  const rank = (i: number) => {
    const found = signals[i]!.result as { code?: string };
    return primary && signals[i]!.field === primary.field && found.code === primary.code ? 0 : stops.has(i) ? 1 : 2;
  };
  const items = signals
    .flatMap(({ field, index, result: found }, i) => ("sources" in found ? [{ i, field, code: found.code, ...(index !== undefined && { index }) }] : []))
    .sort((a, b) => rank(a.i) - rank(b.i) || a.i - b.i)
    .map(({ i: _, ...item }) => item);
  if (!items.length) return;
  const response = {};
  for (const { field, index, code } of items) put(response, field, index, code);
  const near = items.every(({ index = 0 }) => index <= LAST);
  if (!rows && near && items.length === signals.length && items.length <= ITEMS && same(engine.decide({ ...call, response }), result)) {
    return { mode: "response", processor: call.processor, operation: call.operation!, items, omitted: 0, version };
  }
  const kept = items.slice(0, ITEMS).map(({ index, ...item }) => (index !== undefined && index <= LAST ? { ...item, index } : item));
  return { mode: "rows", processor, api, items: kept, omitted: signals.length - kept.length, ...(!primary && { unresolved: true }), version };
}

const decode = (text: string) => {
  try {
    return decodeURIComponent(text);
  } catch {
    return undefined;
  }
};

/** A `#receipt=1&…` fragment, without its `#`, as what it shares and the tab it opens on, or why it cannot be read. */
export function readLink(engine: Engine, fragment: string): { share: ShareSpec; tab: Tab } | MessageView {
  if (fragment.length > 2048) return INVALID;
  const params = fragment.split("&").map((param) => {
    const at = param.indexOf("=");
    return at < 0 ? [param, ""] : [param.slice(0, at), param.slice(at + 1)];
  });
  if (params[0]![0] !== "receipt") return INVALID;
  if (params[0]![1] !== "1") return NEWER;
  const all = (name: string) => params.flatMap(([key, value]) => (key === name ? [value!] : []));
  const [processor, ...more] = all("p").map(decode);
  const [operation] = all("o").map(decode);
  const [api] = all("a").map(decode);
  const [tab = "summary"] = all("t");
  const [version = engine.catalog.dataVersion] = all("c");
  const rows = api !== undefined;
  const items = all(rows ? "r" : "f");
  // One provider, and either an operation with its fields or an API with its rows.
  if (!processor || more.length || rows === (operation !== undefined) || all(rows ? "f" : "r").length || !items.length || items.length > ITEMS) {
    return INVALID;
  }
  if (!TABS[tab] || !/^[A-Za-z0-9.-]{1,16}$/u.test(version)) return INVALID;
  const binding = rows ? undefined : Object.entries(engine.bindings).find(([name, found]) => found.processor === processor && name.endsWith(`.${operation}`))?.[1];
  const fields = rows ? catalogFields(engine.scopes, processor, api!) : binding ? bindings(processor, operation!) : [];
  const unresolved = rows && all("u").includes("1");
  const share: ShareSpec = {
    mode: rows ? "rows" : "response",
    processor,
    ...(rows ? { api } : { operation }),
    items: [],
    omitted: 0,
    ...(unresolved && { unresolved }),
    version,
  };
  for (const item of items) {
    const [rawField = "", rawCode = "", index, ...rest] = item.split(":");
    const field = decode(rawField);
    const code = decode(rawCode);
    if (rest.length || !field || !code || !fields.includes(field) || (index !== undefined && !/^\d{1,3}$/u.test(index))) return INVALID;
    if (!("sources" in engine.lookup({ processor, api: api ?? binding!.api, field, code }))) return INVALID;
    share.items.push({ field, code, ...(index !== undefined && { index: Number(index) }) });
  }
  return { share, tab: TABS[tab]! };
}
