// Precompute the demos with the same inspector the page loads on demand.
import { readFileSync } from "node:fs";
import { inspectResponse } from "../clients/javascript/inspection.mjs";
import { lookupIn } from "../clients/javascript/lookup.mjs";

const read = (path) => JSON.parse(readFileSync(new URL(path, import.meta.url)));
const catalog = read("../data/catalog.json");
const bindings = read("../clients/operations.json");
function demo(processor, operation, response) {
  const input = { processor, operation, response };
  const report = inspectResponse(bindings, (request) => lookupIn(catalog, request), input);
  if (!report.primary || report.signals.some(({ result }) => !result.baseAction)) {
    throw new Error("Incomplete demo for " + processor);
  }
  return { input, report };
}

const demos = [
  demo("braintree", "transaction", {
    processorResponseCode: "2001",
    merchantAdviceCode: "21",
  }),
  demo("authorize.net", "transaction", {
    transactionResponse: { responseCode: "4", avsResultCode: "N" },
  }),
  demo("stripe", "error", {
    error: {
      type: "card_error",
      code: "card_declined",
      decline_code: "do_not_honor",
    },
  }),
  demo("nacha", "returnEntry", { returnCode: "R10" }),
  demo("nacha", "returnEntry", { returnCode: "R11" }),
];
const operations = Object.entries(bindings)
  .filter(([name]) => name !== "authorizeNet.status")
  .map(([name, spec]) => [spec.processor, name.split(".")[1]]);
console.log("export const demos = " + JSON.stringify(demos) + ";");
console.log("export const operations = " + JSON.stringify(operations) + ";");
