// The library's inspector and decide(), run in this tab over the catalog it loaded.
import bindings from "../../../clients/operations.json";
import { decideIn } from "../../../clients/javascript/decision.mjs";
import { detectOperationAndInspect, inspectResponse } from "../../../clients/javascript/inspection.mjs";
import type { Engine } from "../inspect/run.ts";
import { loadCatalog } from "./catalog.ts";

let engine: Promise<Engine> | undefined;

/** Loads the catalog once. A failed load is forgotten, so the next inspection asks again. */
export function loadEngine() {
  engine ??= loadCatalog().then(
    ({ catalog, lookup }) => {
      const inspect = (input: object) => inspectResponse(bindings, lookup, input);
      return {
        bindings,
        catalog,
        scopes: Object.keys(catalog.entriesByScope),
        lookup,
        inspect,
        decide: (input: object) => decideIn(catalog, input, inspect),
        detect: (input: unknown) => detectOperationAndInspect(bindings, inspect, input),
      };
    },
    (error: unknown) => {
      engine = undefined;
      throw error;
    },
  );
  return engine;
}
