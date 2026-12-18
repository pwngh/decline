// The operations the inspector's menu offers, for the homepage and the search dialog. The labels live
// here rather than in run.ts, so pages that show the menu do not load the inspection code.
import bindings from "../../../clients/operations.json" with { type: "json" };
import { PROVIDERS } from "../content/catalog.ts";

/** The provider a processor id belongs to. */
export function providerFor(processor: string) {
  const provider = PROVIDERS.find(({ id }) => id === processor);
  return { name: provider?.name ?? processor, slug: provider?.slug ?? "" };
}

export function operationLabel(name: string, binding: { processor: string }) {
  return `${providerFor(binding.processor).name} / ${name.split(".")[1]}`;
}

/** Every operation the library reads a response for, by provider name. */
export const OPERATIONS = Object.entries(bindings)
  .filter(([name]) => name !== "authorizeNet.status")
  .map(([name, binding]) => ({ value: `${binding.processor} ${name.split(".")[1]}`, label: operationLabel(name, binding) }))
  // One collation for the build and every visitor: Czech sorts "Clover" before "Checkout.com", so the
  // prerendered menu would not match the one a Czech browser builds.
  .sort((a, b) => a.label.localeCompare(b.label, "en"));
