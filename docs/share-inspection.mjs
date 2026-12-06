import {hydrateEntry, storedEntries} from "./inspect/catalog-format.mjs";

// A fragment identifies catalog rows in one immutable data version. Only range hits
// need an additional code; source payloads and unknown fields never enter the link.
const prefix = "#inspect=";
const limit = 2048;

function inRange(row, code) {
  const range = row.codeRange;
  return range && typeof code === "string" && /^[0-9]+$/.test(code) &&
    code.length === range.first.length && range.first <= code && code <= range.last;
}

export function encodeReference(catalog, signals) {
  if (!signals.length || signals.length > 64) return null;
  const rows = [...storedEntries(catalog)];
  const items = [];
  for (const { result, index } of signals) {
    const id = rows.findIndex(row => row.processor === result.processor &&
      row.api === result.api && row.field === result.field &&
      row.code === (result.codeRange?.first ?? result.code) &&
      Boolean(row.codeRange) === Boolean(result.codeRange));
    if (id < 0) return null;
    const row = rows[id];
    const code = row.code === result.code ? null : result.code;
    if (code !== null && !inRange(row, code)) return null;
    if (index !== undefined && (!Number.isSafeInteger(index) || index < 0 || index > 2047)) return null;
    items.push([id, code, index ?? null]);
  }
  const hash = prefix + encodeURIComponent(JSON.stringify([1, catalog.dataVersion, items]));
  return hash.length <= limit ? hash : null;
}

export function decodeReference(catalog, hash) {
  if (!hash.startsWith(prefix) || hash.length > limit) return null;
  let payload;
  try { payload = JSON.parse(decodeURIComponent(hash.slice(prefix.length))); } catch { return null; }
  if (!Array.isArray(payload) || payload.length !== 3 || payload[0] !== 1 ||
      payload[1] !== catalog.dataVersion) return null;
  const items = payload[2];
  if (!Array.isArray(items) || !items.length || items.length > 64) return null;
  const rows = [...storedEntries(catalog)];
  const signals = [];
  for (const item of items) {
    if (!Array.isArray(item) || item.length !== 3) return null;
    const [id, code, index] = item;
    if (!Number.isSafeInteger(id) || id < 0 || id >= rows.length) return null;
    const row = rows[id];
    if (code !== null && !inRange(row, code)) return null;
    if (index !== null && (!Number.isSafeInteger(index) || index < 0 || index > 2047)) return null;
    signals.push({ field: row.field, index: index ?? undefined, result: { ...hydrateEntry(catalog, row), code: code ?? row.code } });
  }
  return signals;
}
