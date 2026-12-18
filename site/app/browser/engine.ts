// The library's inspector and decide(), run in this tab over the catalog it loaded.
import bindings from "../../../clients/operations.json" with { type: "json" };
import { createEngine } from "../inspect/engine.ts";
import type { Engine } from "../inspect/run.ts";
import { loadCatalog } from "./catalog.ts";

let engine: Promise<Engine> | undefined;

/** Loads the catalog once. A failed load is forgotten, so the next inspection asks again. */
export function loadEngine() {
  engine ??= loadCatalog().then(
    ({ catalog }) => createEngine(catalog, bindings),
    (error: unknown) => {
      engine = undefined;
      throw error;
    },
  );
  return engine;
}
