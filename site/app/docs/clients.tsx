import { Code, Result } from "../components/code.tsx";
import { ExternalLink } from "../components/external-link.tsx";
import type { DocsProps } from "./props.ts";

/** The offline clients and the MCP server. */
export function Clients({ code, results }: DocsProps) {
  return (
    <>
      <section>
        <h2>Read the same code offline</h2>
        <div className="example-grid">
          <Code {...code.holdJs} />
          <Code {...code.holdPython} />
          <Code {...code.holdPhp} />
        </div>
        <Result blocks={results.holdStatus} />
        <p>
          The installed packages include TypeScript declarations, Python type hints and PHPStan signatures.
          See the{" "}
          <ExternalLink href="https://github.com/pwngh/decline/blob/main/docs/javascript.md#type-checking">
            type-checking guide
          </ExternalLink>{" "}
          for narrowing matched, unknown and invalid results.
        </p>
      </section>
      <section id="mcp">
        <h2>Use Decline with an MCP client</h2>
        <p>
          Use Node 22.12 or later. Choose one client. The first <code>npx</code> run may download the
          package. The server handles requests locally over stdio. Send only the response fields needed for
          diagnosis.
        </p>
        <Code {...code.codex} />
        <Code {...code.claudeCode} />
        <p>
          For Cursor or Claude Desktop, merge this entry into your existing <code>mcpServers</code>{" "}
          configuration. Keep other servers in place.
        </p>
        <Code {...code.mcpConfig} />
        <p>
          For a local install or the optional agent skill, follow the{" "}
          <ExternalLink href="https://github.com/pwngh/decline/blob/main/skills/decline/references/registration.md">
            registration guide
          </ExternalLink>.
        </p>
        <h3>Try two questions</h3>
        <ol>
          <li>“What does Braintree processor response code <code>2001</code> mean?”</li>
          <li>
            “The same transaction has merchant advice <code>21</code>. Inspect both fields and cite both
            sources.”
          </li>
        </ol>
        <p>
          Expect insufficient funds and advice to contact the customer. The second answer must also say to{" "}
          <strong>stop the affected recurring payment</strong>. Check <code>dataVersion</code> against your
          pin.
        </p>
        <h3>Read all the signals</h3>
        <p>
          Check the server’s catalog version. Servers before 0.74.0 have no <code>decide</code> tool and
          cannot read the 0.74.0 advice fields.
        </p>
        <p>
          <code>lookup</code> takes an exact field and string code. <code>decide</code> and{" "}
          <code>inspect</code> take a processor, its response, and an operation when required.{" "}
          <code>decide</code> returns the suggested next step and every stop ahead of the inspection.{" "}
          <code>inspect_batch</code> takes <code>{"{items}"}</code> and returns <code>{"{results}"}</code>{" "}
          in the same order. <code>detect_and_inspect</code> takes <code>{"{response}"}</code> and reports
          an explicit diagnostic when the parsed response does not identify a single operation. The tools
          read the installed catalog and reply over stdio. Unmapped results omit the code in both text and
          structured content. On a field error, use the returned <code>choices</code> to select a field and
          API for that processor.
        </p>
        <p>
          Check every signal’s <code>result.baseAction</code>, even when <code>primary</code> is null.
          Report each <code>stop</code> and <code>stop_recurring</code> with its scope and source. Neither a
          missing stop nor a soft decline authorizes a retry. Check <code>cardStatus</code> and{" "}
          <code>pause_customer_transfers</code> separately.
        </p>
        <p>
          Send at most 1,000 items per batch. Each complete JSON-RPC request fits on one line of up to
          65,536 UTF-8 bytes. The limit excludes the terminating LF and counts any preceding CR. For larger
          requests, the server returns <code>-32600</code> with the request ID when it can read the outer
          envelope. Malformed or excessively large envelopes may prevent identification. Split large batches
          and omit unrelated data.
        </p>
      </section>
    </>
  );
}
