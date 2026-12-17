// The browser's copy of the catalog, for comparisons and inspection. Nothing typed or pasted is sent.
import type { LookupInput, LookupResult } from "@pwngh/decline";
import { lookupIn } from "../../../clients/javascript/lookup.mjs";
import { to } from "../site.ts";

export interface BrowserCatalog {
  dataVersion: string;
  /** The library's own lookup, run in this tab. */
  lookup: (input: LookupInput) => LookupResult;
}

let request: Promise<BrowserCatalog> | undefined;

/** Fetches catalog.json once per page. A failed request is forgotten, so a retry asks again. */
export function loadCatalog() {
  request ??= fetch(to("catalog.json"))
    .then((response) => {
      if (!response.ok) throw new Error(`catalog.json: ${response.status}`);
      return response.json();
    })
    .then((catalog: { dataVersion?: unknown; entriesByScope?: unknown; sources?: unknown }) => {
      if (typeof catalog?.dataVersion !== "string" || !catalog.entriesByScope || !Array.isArray(catalog.sources)) {
        throw new Error("catalog.json is not a catalog.");
      }
      return {
        dataVersion: catalog.dataVersion,
        lookup: (input: LookupInput) => lookupIn(catalog, input) as LookupResult,
      };
    })
    .catch((error: unknown) => {
      request = undefined;
      throw error;
    });
  return request;
}
