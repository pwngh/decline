// Everything the homepage shows is made from the library when the site is built.
import { decide, lookup, type Matched } from "@pwngh/decline";
import bindings from "../../../clients/operations.json" with { type: "json" };
import catalog from "../../../data/catalog.json";
import { allRows, dataVersion } from "../catalog.server.ts";
import type { CodeBlock } from "../components/code.tsx";
import { PROVIDER_GROUPS, PROVIDERS, rowId } from "../content/catalog.ts";
import { highlight } from "../highlight.server.ts";
import { PAIR_ROWS, type Row } from "../inspect/bridge.ts";
import { createEngine } from "../inspect/engine.ts";
import { inspectText, providerFor, type Engine } from "../inspect/run.ts";
import type { Example } from "../inspect/types.ts";
import type { Choice } from "../language.ts";
import { installCommand, mcpLaunch } from "../markdown.server.ts";

// The examples are read as a pasted response is, so each carries where its codes sit in its text.
const engine = createEngine(catalog as Engine["catalog"], bindings as Engine["bindings"]);

function example(id: string, label: string, processor: string, operation: string, response: object): Example {
  const text = JSON.stringify(response, null, 2);
  const view = inspectText(engine, { text, operation: `${processor} ${operation}` });
  if (
    view.kind !== "decision" ||
    !("report" in view.result) ||
    !view.result.primaryDecision ||
    !view.result.report.signals.length ||
    !view.result.report.signals.every(({ result: found }) => "sources" in found) ||
    view.sources?.length !== view.result.report.signals.length
  ) {
    throw new Error(`The ${processor} example no longer has a decision for every field.`);
  }
  // The Code tab writes each example in as its smallest reproduction, except a wire format's, which is never written out.
  const wire = Object.entries(bindings).some(([name, found]) => found.processor === processor && name.endsWith(`.${operation}`) && "format" in found);
  if (!wire && !view.reproduction) throw new Error(`The ${processor} example no longer reproduces in the Code tab.`);
  // Copy note writes an example's note from its link's catalog version when pressed, so the page does not carry it.
  // An example has no settled view, and every value it holds is a catalog code.
  if (!view.share) throw new Error(`The ${processor} example no longer has a link.`);
  const { note: _, settle: __, ...shown } = view;
  return { id, label, text, operation: `${processor} ${operation}`, view: shown };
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

function side(pair: number, [processor, api, field, code]: Row): Side {
  const entry = lookup({ processor, api, field, code });
  if (!("sources" in entry)) throw new Error(`${processor} ${field} ${code} is not in the catalog.`);
  const id = rowId(processor, api, field, code);
  // Load in inspector reads the row as search's Inspect does, and the receipt it gives must match this pair.
  const loaded = inspectText(engine, { text: "", operation: "", load: id });
  if (loaded.kind !== "decision" || loaded.pair !== pair) {
    throw new Error(`Loading ${processor} ${field} ${code} no longer gives a receipt that matches its pair.`);
  }
  const { name, slug } = providerFor(processor);
  return { id, provider: name, slug, api, field, code, entry };
}

/** Pairs of codes from different providers that mean the same thing. */
export const PAIRS = PAIR_ROWS.map(({ title, rows }, pair) => ({ title, sides: rows.map((row) => side(pair, row)) }));

const first = EXAMPLES[0]!.view;
/** The pair the first example matches, which Side by side marks before any script runs. */
export const MATCHED = first.kind === "decision" ? first.pair : undefined;

const HOLD = { processor: "authorize.net", operation: "transaction", response: { transactionResponse: { responseCode: "4" } } } as const;
const held = decide(HOLD);
if (!("primaryDecision" in held) || !held.primaryDecision || !("action" in held.primaryDecision)) {
  throw new Error("The Authorize.net example no longer has a decision.");
}
/** What each example prints, as the JavaScript client returns it when the site is built. */
const PRINTS = `${held.primaryDecision.reason} ${held.primaryDecision.action}`;

export interface InstallTab {
  name: Choice;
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
    install: { label: "Shell", html: highlight(mcpLaunch(), "shellscript") },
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
