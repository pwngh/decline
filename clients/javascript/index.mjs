import catalog from "../../data/catalog.json" with { type: "json" };
import { responseHelpers } from "./responses.mjs";
import { lookupIn } from "./lookup.mjs";

export function processors() {
  return structuredClone(catalog.processors);
}

export function lookup(input) {
  return lookupIn(catalog, input);
}

export const decline = responseHelpers(lookup);
