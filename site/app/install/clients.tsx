import { Code } from "../components/code.tsx";
import { ExternalLink } from "../components/external-link.tsx";
import { RichTable, Table } from "../components/table.tsx";
import { to } from "../site.ts";
import type { InstallProps } from "./props.ts";

/** The command line, from npx, an installed package or a checkout. */
export function CommandLine({ code, decideSince }: InstallProps) {
  return (
    <section id="cli">
      <h2>Run it from the command line</h2>
      <p>
        Pipe a gateway response or a lookup request into <code>decline</code> and read JSON on stdout. It runs
        locally on the installed catalog.
      </p>
      <Code {...code.cli} />
      <p>
        Runs the published package with <code>npx</code> and inspects a Braintree reply with processor code{" "}
        <code>2001</code> and merchant advice <code>21</code>.
      </p>
      <p>
        The{" "}
        <ExternalLink href="https://github.com/pwngh/decline/blob/main/docs/javascript.md#terminal">
          terminal guide
        </ExternalLink>{" "}
        has more examples.
      </p>
      <Table
        label="Commands and flags"
        columns={["Command or flag", "What it does"]}
        rows={[
          [
            "npx @pwngh/decline",
            "Runs the published package with Node.js 22.12 or later. The first run may download it.",
          ],
          ["./node_modules/.bin/decline", "Runs the package installed in your app."],
          ["node bin/decline.mjs", "Runs it from the root of a checkout or an installed package."],
          ["lookup", "Reads an exact lookup request: processor, API, field and code."],
          [
            "decide",
            `Returns \`primaryDecision\`, then \`stops\`, then the same inspection as \`report\`. Needs ${decideSince} or later.`,
          ],
          ["inspect", "Inspects a bare response."],
          ["inspect-batch", "Reads a JSON list of inspection requests."],
          ["detect-and-inspect", "Reads a parsed response and detects its operation."],
          ["--processor ID", "Names the response’s processor for `decide` and `inspect`."],
          ["--operation NAME", "Picks the operation when the processor has several, such as Authorize.net."],
          ["--ndjson", "Reads one JSON value per nonblank line. Results go to stdout in input order."],
          ["--mcp", "Starts the MCP server over stdio."],
        ]}
      />
    </section>
  );
}

/** The MCP server: the published package, a local installation and the optional skill. */
export function Mcp({ code, decideSince }: InstallProps) {
  return (
    <>
      <section id="mcp">
        <h2>Connect an MCP client</h2>
        <p>
          Give Codex, Claude Code, Cursor or Claude Desktop Decline’s lookup, decision and inspection tools. The
          server runs locally and answers over stdio.
        </p>
        <Code {...code.mcpServer} />
        <p>Starts the server over stdio. Each registration below launches this command.</p>
        <Code {...code.codex} />
        <p>Adds the server to Codex, then shows its entry.</p>
        <Code {...code.claudeCode} />
        <p>Adds the server to Claude Code at user scope, then shows its entry.</p>
        <Code {...code.mcpConfig} />
        <p>
          Merge this entry into <code>mcpServers</code> in Cursor’s MCP settings or Claude Desktop’s advanced
          configuration.
        </p>
        <RichTable
          label="MCP conditions"
          columns={["Condition", "Detail"]}
          rows={[
            ["Node.js", "22.12 or later."],
            [
              "First run",
              <>
                The first <code>npx</code> run may download the package.
              </>,
            ],
            [
              "Cursor and Claude Desktop",
              <>
                Keep other servers in place. Restart the client if needed. If the app cannot find <code>npx</code>,
                set <code>command</code> to its absolute path.
              </>,
            ],
            [
              "Tools",
              <>
                <code>lookup</code>, <code>decide</code>, <code>inspect</code>, <code>inspect_batch</code> and{" "}
                <code>detect_and_inspect</code>. <code>decide</code> needs {decideSince} or later.
              </>,
            ],
            ["Input", "Send only the response fields needed for diagnosis."],
            ["Tools missing", "Reopen the client after registering."],
            [
              "Check the connection",
              <>
                Ask the <a href={to("docs/#mcp")}>two questions in API &amp; Client Usage</a>.
              </>,
            ],
          ]}
        />
      </section>
      <section id="mcp-local">
        <h3>Register a local installation</h3>
        <p>
          Point Codex or Claude Code at a checkout or an installed npm package instead of <code>npx</code>.
        </p>
        <Code {...code.localPaths} />
        <p>
          Finds the absolute paths from the root that holds <code>bin/decline.mjs</code> and{" "}
          <code>skills/decline</code>, then checks that the command line starts.
        </p>
        <Code {...code.codexLocal} />
        <p>Adds the local server to Codex, then shows its entry.</p>
        <Code {...code.claudeCodeLocal} />
        <p>Adds the local server to Claude Code at user scope, then shows its entry.</p>
      </section>
      <section id="skill">
        <h3>Add the optional agent skill</h3>
        <p>
          The optional Decline skill guides the agent through each signal. It installs separately, from the same
          local installation.
        </p>
        <Code {...code.codexSkill} />
        <p>
          Links the skill folder into the Codex user skill directory unless a <code>decline</code> entry is
          there. Codex finds it as <code>$decline</code>.
        </p>
        <Code {...code.claudeCodeSkill} />
        <p>
          Links it into the Claude Code user skill directory the same way. Claude Code finds it as{" "}
          <code>/decline</code>.
        </p>
      </section>
    </>
  );
}
