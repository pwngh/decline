// Fields a response holds that the catalog has codes for, but that no signal was read from (7.6 of the homepage
// spec): a key named as the last part of one of the provider's catalog fields, with a value. Only the key, which is
// a catalog name, and its line are kept, never the value.
import type { Leaf } from "./locate.ts";
import type { Engine } from "./run.ts";
import type { Span, UnmappedKey } from "./types.ts";

/** How deep a value may sit, and how many are listed. */
const DEEPEST = 8;
const MOST = 12;

/**
 * The values of `leaves` under a key that ends one of `processor`'s catalog fields, in the text's order, that are not
 * empty and that no signal was read from: `read` holds where each signal's value sits.
 */
export function unmapped(engine: Engine, processor: string, leaves: Leaf[], read: Span[]): UnmappedKey[] {
  const fields = new Map<string, UnmappedKey["readBy"]>();
  for (const scope of engine.scopes) {
    const [provider = "", api = "", field = ""] = scope.split("|");
    const key = field.split(".").at(-1)!.replace("[]", "");
    if (provider === processor) fields.set(key, [...(fields.get(key) ?? []), { provider, api, field }]);
  }
  const out: UnmappedKey[] = [];
  for (const { steps, value, key, span } of leaves) {
    const name = steps.at(-1);
    const readBy = typeof name === "string" ? fields.get(name) : undefined;
    if (!readBy || !key || steps.length > DEEPEST || value === null || value === "" || value === false) continue;
    if (read.some((at) => at.start >= span.start && at.end <= span.end)) continue;
    out.push({ key: name as string, line: key.line, readBy });
    if (out.length === MOST) break;
  }
  return out;
}
