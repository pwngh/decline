// The plain files beside the pages, written when the site is built: the sitemap and the index for language
// models. llms.txt keeps the old site's text, with links to the pages' new addresses.
import examples from "../../examples/providers.json";
import readme from "../../README.md?raw";
import { dataVersion } from "./catalog.server.ts";
import { PAGES } from "./pages.ts";
import { SITE_URL } from "./site.ts";

function escapeXml(text: string) {
  return text.replaceAll("&", "&amp;").replaceAll("<", "&lt;").replaceAll(">", "&gt;");
}

export function sitemap() {
  const entries = [...PAGES].sort().map((page) => `  <url><loc>${escapeXml(SITE_URL + page)}</loc></url>`);
  return [
    '<?xml version="1.0" encoding="UTF-8"?>',
    '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">',
    ...entries,
    "</urlset>",
    "",
  ].join("\n");
}

/** The command the README gives for starting the MCP server. */
function mcpLaunch() {
  const part = readme.split(/^#{2,3} /m).find((text) => text.startsWith("MCP\n"));
  const blocks = [...(part ?? "").matchAll(/^```\w*\n(.*?)\n```$/gms)];
  if (blocks.length !== 1) throw new Error("The README's MCP section should hold exactly one code block.");
  return blocks[0]![1]!;
}

export function llms() {
  const raw = "https://raw.githubusercontent.com/pwngh/decline/main/";
  const exampleCount = new Set(Object.values(examples)).size;
  return `# Decline

> Offline payment response lookup. Catalog ${dataVersion} uses the processor, API, field, and exact code string to identify each result.

## Agent use

Launch \`${mcpLaunch()}\` over stdio with Node 22.12+. The first run may download the package. Check \`dataVersion\` in results. Send only the relevant fields. The complete JSON-RPC request must fit on one line of at most 65,536 UTF-8 bytes excluding the final LF. Limit each batch to 1,000 items within that size.

Use \`lookup\` for an exact field and string code. Use \`decide\` for the next step from one response, \`inspect\` for its signals alone, \`inspect_batch\` for independent responses and \`detect_and_inspect\` for an unknown operation. MCP, HTTP and CLI omit unmapped codes. Identify unknown signals by field and index. Leave a null primary unresolved.

Read every \`signals[].result.baseAction\` and cite its sources. Report each \`stop\` or \`stop_recurring\` even on a secondary signal. Braintree \`2001\` means contact the customer. Advice \`21\` also stops the affected recurring payment. \`decide\` collects both actions in \`stops\`. An empty list never permits a retry. Check \`cardStatus\` and \`pause_customer_transfers\` separately.

Check the installed catalog before diagnosing advice. From \`0.74.0\`, include Stripe’s \`error.advice_code\` with the card error, and keep Checkout.com’s \`approved\` and \`status\` with both \`processing\` advice fields. The published \`0.73.0\` server cannot interpret these fields. Review missing advice against the provider’s guidance before acting.

## Guides

- [Install and run](${raw}README.md): Offline clients and the self-hosted HTTP API.
- [Decline agent skill](${raw}skills/decline/SKILL.md): Look up a code or inspect a response.
- [Local MCP setup](${SITE_URL}docs/#mcp): Connect Codex, Claude Code, Cursor or Claude Desktop.
- [Node SDK recipes](${SITE_URL}docs/#sdk-replies): Stripe, Braintree, Adyen, Square, PayPal and Authorize.net.
- [API Reference](${SITE_URL}reference/): SDK signatures, input options, output fields, enums and errors.
- [Provider operations](${raw}docs/javascript.md): Response helpers and inspection in JavaScript, Python and PHP.
- [Response decisions](${SITE_URL}docs/#response-decision): \`decide\`, and \`POST /v1/decide\`.
- [Batch inspection](${SITE_URL}docs/#inspect-batch): \`inspectBatch\` or \`inspect_many\`, and \`POST /v1/inspect/batch\`.
- [Operation detection](${SITE_URL}docs/#inspect-detect): \`detectAndInspect\` or \`detect_and_inspect\`, and \`POST /v1/inspect/detect\`.
- [Provider examples](${raw}examples/README.md): ${exampleCount} standalone JavaScript, Python and PHP examples.
- [Coverage](${raw}docs/coverage.md): Supported processors and fields.
- [ISO 8583](${raw}docs/iso8583.md): Field 39 and its supported profile.

## Data

- [Merchant test vectors](${SITE_URL}merchant-test-vectors.json): Pin these inputs, expected results and sources to the same commit as the client.
- [Catalog JSON](${raw}data/catalog.json): V2 stores exact codes and ranges under \`entriesByScope\`. Resolve each entry’s \`sourceIds\` into the top-level \`sources\` array.
- [Entry schema](${raw}contracts/entry.schema.json): Schema for hydrated entries with citation objects.
`;
}
