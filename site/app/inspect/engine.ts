// The library's inspector and decide() over one catalog. The browser makes it from the catalog it fetched,
// and the unit tests from data/catalog.json, so both read responses with the same engine.
import type { LookupInput, LookupResult } from "@pwngh/decline";
import { storedEntries } from "../../../clients/javascript/catalog-format.mjs";
import { decideIn } from "../../../clients/javascript/decision.mjs";
import { detectOperationAndInspect, inspectResponse } from "../../../clients/javascript/inspection.mjs";
import { lookupIn } from "../../../clients/javascript/lookup.mjs";
import type { Engine, StoredRow } from "./run.ts";

export function createEngine(catalog: Engine["catalog"], bindings: Engine["bindings"]): Engine {
  const lookup = (input: LookupInput) => lookupIn(catalog, input) as LookupResult;
  const inspect = (input: object) => inspectResponse(bindings, lookup, input);
  return {
    bindings,
    catalog,
    scopes: Object.keys(catalog.entriesByScope),
    rows: () => [...(storedEntries(catalog) as Iterable<StoredRow>)],
    lookup,
    inspect,
    decide: (input: object) => decideIn(catalog, input, inspect),
    detect: (input: unknown) => detectOperationAndInspect(bindings, inspect, input),
  };
}
