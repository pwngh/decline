import catalog from "../../data/catalog.json" with { type: "json" };
import { lookupIn } from "./lookup.mjs";

export function processors() {
  return structuredClone(catalog.processors);
}

export function lookup(input) {
  return lookupIn(catalog, input);
}
