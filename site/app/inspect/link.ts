// A receipt's link, written only when Copy link is pressed: `#receipt=1&…` with the provider, the operation or
// the API, the fields read with their catalog codes, the tab open and the catalog's version (8.1 of the homepage
// spec). The page's base comes in as an argument, so the unit tests can import this module.
import { plural } from "./outcome.ts";
import type { ShareSpec } from "./types.ts";

export function formatLink({ mode, processor, operation, api, items, unresolved, version }: ShareSpec, { tab, base }: { tab: string; base: string }, origin: string) {
  const rows = mode === "rows";
  const scope = rows ? `a=${encodeURIComponent(api!)}` : `o=${operation}`;
  const fields = items.map(
    ({ field, code, index }) => `&${rows ? "r" : "f"}=${encodeURIComponent(field)}:${encodeURIComponent(code)}${index === undefined ? "" : `:${index}`}`,
  );
  return `${origin}${base}#receipt=1&p=${encodeURIComponent(processor)}&${scope}${fields.join("")}${unresolved ? "&u=1" : ""}&t=${tab.toLowerCase()}&c=${version}`;
}

/** What Copy link says it copied, and how many fields the link leaves out. */
export function linkNotice({ omitted }: ShareSpec) {
  const left = omitted ? ` ${plural(omitted, "field without a catalog entry is", "fields without a catalog entry are")} left out.` : "";
  return `Link copied. It holds field names and catalog codes only.${left}`;
}
