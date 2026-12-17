// Everything the homepage shows is made from the library when the site is built.
import { decide, lookup, type Matched } from "@pwngh/decline";
import readme from "../../../README.md?raw";
import { allRows, dataVersion } from "../catalog.server.ts";
import type { CodeBlock } from "../components/code.tsx";
import { PROVIDER_GROUPS, PROVIDERS, rowId } from "../content/catalog.ts";
import { highlight } from "../highlight.server.ts";
import { providerFor } from "../inspect/run.ts";
import type { DecideCall, DecisionView, Example } from "../inspect/types.ts";

function view(call: DecideCall, response: object): DecisionView {
  const result = decide({ ...call, response } as Parameters<typeof decide>[0]);
  if (
    !("report" in result) ||
    !result.primaryDecision ||
    !result.report.signals.length ||
    !result.report.signals.every(({ result: found }) => "sources" in found)
  ) {
    throw new Error(`The ${call.processor} example no longer has a decision for every field.`);
  }
  return { kind: "decision", call, result, provider: providerFor(call.processor), found: "chosen" };
}

function example(id: string, label: string, processor: string, operation: string, response: object): Example {
  return {
    id,
    label,
    text: JSON.stringify(response, null, 2),
    operation: `${processor} ${operation}`,
    view: view({ processor, operation }, response),
  };
}

/** The first is shown when the page opens. Braintree advice 21 appears only here. */
export const EXAMPLES = [
  example("braintree", "Braintree", "braintree", "transaction", { processorResponseCode: "2001", merchantAdviceCode: "21" }),
  example("authorize-net", "Authorize.net", "authorize.net", "transaction", {
    transactionResponse: { responseCode: "4", avsResultCode: "N" },
  }),
  example("stripe", "Stripe", "stripe", "error", {
    error: { type: "card_error", code: "card_declined", decline_code: "do_not_honor" },
  }),
  example("nacha", "Nacha", "nacha", "returnEntry", { returnCode: "R10" }),
];

export interface Side {
  id: string;
  provider: string;
  slug: string;
  api: string;
  field: string;
  code: string;
  entry: Matched;
}

function side(processor: string, api: string, field: string, code: string): Side {
  const entry = lookup({ processor, api, field, code });
  if (!("sources" in entry)) throw new Error(`${processor} ${field} ${code} is not in the catalog.`);
  const { name, slug } = providerFor(processor);
  return { id: rowId(processor, api, field, code), provider: name, slug, api, field, code, entry };
}

/** Pairs of codes from different providers that mean the same thing. */
export const PAIRS = [
  {
    title: "Held for review",
    sides: [side("authorize.net", "json", "transactionResponse.responseCode", "4"), side("paypal", "payflow-gateway", "RESULT", "126")],
  },
  {
    title: "Recurring stop",
    sides: [side("nmi", "direct-post", "response_code", "262"), side("worldpay", "access-card-payments-v7", "advice.code", "21")],
  },
  {
    title: "Lost or stolen",
    sides: [side("braintree", "node", "processorResponseCode", "2012"), side("checkout.com", "payments-201", "response_code", "30041")],
  },
  {
    title: "Unauthorized ACH",
    sides: [side("nacha", "ach", "returnCode", "R10"), side("dwolla", "ach-transfers", "code", "R10")],
  },
];

/** A code block under one heading of the README. */
function readmeCode(heading: string, index = 0) {
  const part = readme.split(/^#{2,3} /m).find((text) => text.startsWith(`${heading}\n`));
  const blocks = [...(part ?? "").matchAll(/^```\w*\n(.*?)\n```$/gms)];
  if (!blocks[index]) throw new Error(`The README's "${heading}" section has no code block ${index + 1}.`);
  return blocks[index][1]!;
}

/** The README's install command for one client. */
function installCommand(client: string) {
  const row = readme.split("\n").find((line) => line.startsWith(`| ${client} |`));
  const command = row && /`([^`]+)`/.exec(row)?.[1];
  if (!command) throw new Error(`The README has no install command for ${client}.`);
  return command;
}

const HOLD = { processor: "authorize.net", operation: "transaction", response: { transactionResponse: { responseCode: "4" } } } as const;
const held = decide(HOLD);
if (!("primaryDecision" in held) || !held.primaryDecision || !("action" in held.primaryDecision)) {
  throw new Error("The Authorize.net example no longer has a decision.");
}
/** What each example prints, as the JavaScript client returns it when the site is built. */
const PRINTS = `${held.primaryDecision.reason} ${held.primaryDecision.action}`;

export interface InstallTab {
  name: string;
  install?: CodeBlock;
  example: CodeBlock;
  prints?: string;
}

/** One example in every client: Authorize.net holds a transaction for review. */
export const INSTALL: InstallTab[] = [
  {
    name: "JavaScript",
    install: { label: "Shell", html: highlight(installCommand("JavaScript"), "shellscript") },
    example: {
      label: "JavaScript",
      html: highlight(
        `import { decide } from "@pwngh/decline";

const result = decide({
  processor: "authorize.net",
  operation: "transaction",
  response: { transactionResponse: { responseCode: "4" } },
});

const { reason, action } = result.primaryDecision;
console.log(reason, action);`,
        "javascript",
      ),
    },
    prints: PRINTS,
  },
  {
    name: "Python",
    install: { label: "Shell", html: highlight(installCommand("Python"), "shellscript") },
    example: {
      label: "Python",
      html: highlight(
        `from decline import decide

result = decide({
    "processor": "authorize.net",
    "operation": "transaction",
    "response": {"transactionResponse": {"responseCode": "4"}},
})

decision = result["primaryDecision"]
print(decision["reason"], decision["action"])`,
        "python",
      ),
    },
    prints: PRINTS,
  },
  {
    name: "PHP",
    install: { label: "Shell", html: highlight(installCommand("PHP"), "shellscript") },
    example: {
      label: "PHP",
      html: highlight(
        String.raw`<?php

use function Decline\decide;

require_once __DIR__ . '/vendor/autoload.php';

$result = decide([
    'processor' => 'authorize.net',
    'operation' => 'transaction',
    'response' => ['transactionResponse' => ['responseCode' => '4']],
]);

$decision = $result['primaryDecision'];
echo "{$decision['reason']} {$decision['action']}\n";`,
        "php",
      ),
    },
    prints: PRINTS,
  },
  {
    name: "CLI",
    example: {
      label: "Shell",
      html: highlight(
        `npx @pwngh/decline decide --processor authorize.net --operation transaction <<'JSON'
{"transactionResponse": {"responseCode": "4"}}
JSON`,
        "shellscript",
      ),
    },
  },
  {
    name: "MCP",
    install: { label: "Shell", html: highlight(readmeCode("MCP"), "shellscript") },
    example: {
      label: "decide tool arguments",
      html: highlight(JSON.stringify(HOLD, null, 2), "json"),
    },
  },
];

/** Every provider, grouped as the sidebar groups them. */
export const COVERAGE = Object.entries(PROVIDER_GROUPS).map(([group, members]) => ({
  group,
  providers: Object.keys(members).map((id) => PROVIDERS.find((provider) => provider.id === id)!),
}));

export const STATUS = { version: dataVersion, codes: allRows.length, providers: PROVIDERS.length };
