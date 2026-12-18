// Catalog codes near a value the catalog does not have (7.6 of the homepage spec): codes of the same field spelt
// within one or two edits, and for digit codes the nearest codes below and above it. And, for a code typed on its
// own, the code one edit away that the most fields have. Only values the strict rule passes get any, so nothing
// shaped like a name, a card number or a token is ever compared, or named back.
import { rowId } from "../content/catalog.ts";
import { patternOf, type Engine } from "./run.ts";
import { strictCode } from "./strict.ts";
import type { EventView, InspectorView, Sibling } from "./types.ts";

interface Row {
  code: string;
  reason: string;
  baseAction: string;
  codeRange?: { first: string; last: string };
}

const rowsOf = (engine: Engine, scope: string) =>
  engine.catalog.entriesByScope[scope] as { exact: Record<string, Row>; ranges: Row[] } | undefined;

/**
 * The Damerau–Levenshtein distance between two codes, ignoring case, counting a swap of neighbours as one edit.
 * Past `most` it gives `most + 1`.
 */
export function distance(a: string, b: string, most: number) {
  a = a.toLowerCase();
  b = b.toLowerCase();
  if (Math.abs(a.length - b.length) > most) return most + 1;
  // The table's rows two back, one back and this one.
  let two: number[] = [];
  let one = [...Array(b.length + 1).keys()];
  for (let i = 1; i <= a.length; i++) {
    const row = [i];
    for (let j = 1; j <= b.length; j++) {
      row[j] = Math.min(
        one[j]! + 1,
        row[j - 1]! + 1,
        one[j - 1]! + (a[i - 1] === b[j - 1] ? 0 : 1),
        a[i - 1] === b[j - 2] && a[i - 2] === b[j - 1] ? two[j - 2]! + 1 : most + 1,
      );
    }
    if (Math.min(...row) > most) return most + 1;
    [two, one] = [one, row];
  }
  return Math.min(one[b.length]!, most + 1);
}

/**
 * Up to three of a field's catalog codes near a value it does not have: by spelling, then by how far apart they are
 * as numbers. A digit code also gets the nearest code below and above it, which may be a range's last or first.
 * `scope` is the field's `processor|api|field`, and `pattern` its codes' pattern, when it has one.
 */
export function nearest(engine: Engine, scope: string, value: string, pattern?: string): Sibling[] {
  const rows = rowsOf(engine, scope);
  if (!rows || !strictCode(value, pattern)) return [];
  const [processor = "", api = "", field = ""] = scope.split("|");
  const most = value.length > 3 ? 2 : 1;
  const number = /^\d+$/u.test(value) ? +value : NaN;
  const codes: [string, Row, Sibling["why"]][] = Object.values(rows.exact).map((row) => [row.code, row, "numeric"]);
  for (const row of rows.ranges) if (row.codeRange) codes.push([row.codeRange.first, row, "range"], [row.codeRange.last, row, "range"]);
  // The nearest below and above: codes that are not all digits are no number, and never nearer.
  const side = (sign: number) => codes.filter(([code]) => /^\d+$/u.test(code) && (+code - number) * sign > 0).sort(([a], [b]) => (+a - +b) * sign)[0];
  const seen = new Set([value]);
  return [...codes.filter(([code, , why]) => why !== "range" && distance(value, code, most) <= most), side(-1), side(1)]
    .flatMap((found) => {
      if (!found || seen.has(found[0])) return [];
      seen.add(found[0]);
      const [code, row, why] = found;
      const spelling = distance(value, code, most);
      const apart = /^\d+$/u.test(code) && number >= 0 ? Math.abs(+code - number) : Infinity;
      return [{ code, reason: row.reason, action: row.baseAction, rowId: rowId(processor, api, field, row.code), why, spelling, apart }];
    })
    .sort((a, b) => a.spelling - b.spelling || a.apart - b.apart)
    .slice(0, 3)
    .map(({ spelling, apart, why, ...sibling }) => ({ ...sibling, why: spelling > most ? why : "spelling", distance: spelling > most ? apart : spelling }));
}

/**
 * The catalog code one edit away from a code typed on its own, with how many fields have it: of several, the one
 * the most fields have.
 */
export function didYouMean(engine: Engine, value: string) {
  if (!strictCode(value)) return;
  const fields = new Map<string, number>();
  for (const scope of engine.scopes) {
    for (const code in rowsOf(engine, scope)?.exact) if (code !== value && distance(value, code, 1) <= 1) fields.set(code, (fields.get(code) ?? 0) + 1);
  }
  let best: { code: string; fields: number } | undefined;
  for (const [code, count] of fields) if (!best || count > best.fields) best = { code, fields: count };
  return best;
}

/**
 * `view` with the codes nearest each value of its decisions, its events' too, that the catalog does not have, and for
 * a code typed on its own the code one edit away.
 */
export function near(engine: Engine, view: InspectorView): InspectorView {
  if (view.kind === "batch") return { ...view, events: view.events.map((event) => ({ ...event, view: near(engine, event.view) as EventView["view"] })) };
  if (view.kind === "message") {
    const found = view.reason === "bare-code" && didYouMean(engine, view.search!);
    return found ? { ...view, near: found } : view;
  }
  if (view.kind !== "decision" || !view.unknown || !("report" in view.result)) return view;
  const { processor, api, signals } = view.result.report;
  const unknown = view.unknown.map((one) => {
    const found = signals[one.signal]!.result;
    if (!("reason" in found) || found.reason !== "unknown") return one;
    return { ...one, nearest: nearest(engine, one.scope, found.code, patternOf(engine, processor, api, one.field)) };
  });
  return { ...view, unknown };
}
