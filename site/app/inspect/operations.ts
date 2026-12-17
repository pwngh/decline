// The operations the inspector's menu offers, for the homepage and the search dialog.
import bindings from "../../../clients/operations.json";
import { operationLabel } from "./run.ts";

/** Every operation the library reads a response for, by provider name. */
export const OPERATIONS = Object.entries(bindings)
  .filter(([name]) => name !== "authorizeNet.status")
  .map(([name, binding]) => ({ value: `${binding.processor} ${name.split(".")[1]}`, label: operationLabel(name, binding) }))
  .sort((a, b) => a.label.localeCompare(b.label));
