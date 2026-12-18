import type { Row, Section } from "./catalog.server.ts";
import { cardNote, label } from "./content/catalog.ts";
import { ACTIONS } from "./content/meanings.ts";

function words(row: Row) {
  return [label(row.reason), row.processorText, ACTIONS[row.baseAction], cardNote(row), row.baseAction]
    .join(" ")
    .toLowerCase();
}

/**
 * The codes to show in each section, keyed by the section's anchor. A complete code wins over
 * every row that merely mentions it. Returns nothing when no filter is set.
 */
export function filterRows(sections: Section[], query: string, anchor: string) {
  const text = query.trim().toLowerCase();
  if (!text && !anchor) return;

  const searched = sections.filter((section) => !anchor || section.anchor === anchor);
  const exact =
    text !== "" && searched.some(({ rows }) => rows.some(({ code }) => code.toLowerCase() === text));
  const visible = new Map(sections.map((section) => [section.anchor, new Set<string>()]));
  let total = 0;
  for (const { anchor, rows } of searched) {
    for (const row of rows) {
      const code = row.code.toLowerCase();
      if (exact ? code !== text : !code.includes(text) && !words(row).includes(text)) continue;
      visible.get(anchor)!.add(row.code);
      total++;
    }
  }

  const status = total
    ? `${total}${exact ? " exact" : ""} match${total === 1 ? "" : "es"}`
    : "No matches. Check the code or try another field.";
  return { visible, status };
}
