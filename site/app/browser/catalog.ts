// The browser's copy of the catalog, for comparisons and inspection. Nothing typed or pasted is sent.
import type { LookupInput, LookupResult } from "@pwngh/decline";
import { lookupIn } from "../../../clients/javascript/lookup.mjs";
import { to } from "../site.ts";

export interface Catalog {
  dataVersion: string;
  processors: { processor: string; api: string; fields: Record<string, number> }[];
  entriesByScope: Record<string, unknown>;
  sources: unknown[];
}

export interface BrowserCatalog {
  dataVersion: string;
  catalog: Catalog;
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
    .then((catalog: Partial<Catalog>) => {
      if (
        typeof catalog?.dataVersion !== "string" ||
        !catalog.entriesByScope ||
        !Array.isArray(catalog.sources) ||
        !Array.isArray(catalog.processors)
      ) {
        throw new Error("catalog.json is not a catalog.");
      }
      const loaded = catalog as Catalog;
      return {
        dataVersion: loaded.dataVersion,
        catalog: loaded,
        lookup: (input: LookupInput) => lookupIn(loaded, input) as LookupResult,
      };
    })
    .catch((error: unknown) => {
      request = undefined;
      throw error;
    });
  return request;
}
