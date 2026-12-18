import { Code, Result } from "../components/code.tsx";
import { Inline } from "../components/inline.tsx";
import { RichTable } from "../components/table.tsx";
import { to } from "../site.ts";
import type { InstallProps } from "./props.ts";

/** The self-hosted HTTP API: starting it, one lookup, and where each route is shown. */
export function HttpApi({ code, results, statusCodes, decideSince }: InstallProps) {
  return (
    <section id="local-api">
      <h2>Run the self-hosted HTTP API</h2>
      <p>
        Serve lookups, decisions and inspections to <code>curl</code> or any HTTP client from your own machine.
        The API runs locally on the catalog in the checkout.
      </p>
      <Code {...code.startServer} />
      <p>
        Clones the repository and starts the API at <code>http://127.0.0.1:3000</code>. Leave it running.
      </p>
      <Code {...code.holdLookup} />
      <p>
        Looks up Authorize.net response code <code>4</code> by its exact field.
      </p>
      <Result blocks={results.holdLookup} />
      <p>
        <Inline text={statusCodes} />
      </p>
      <RichTable
        label="Routes"
        columns={["Route", "Answers", "Shown in"]}
        rows={[
          [
            <code>{"GET /v1/{processor}/{api}/{field}/{code}"}</code>,
            "One exact code. Omit the API segment when the field identifies one profile.",
            <a href={to("docs/#rest-request")}>REST request</a>,
          ],
          [
            <>
              <code>GET /v1/processors</code>, <code>{"GET /v1/{processor}/codes"}</code>,{" "}
              <code>GET /v1/vocabulary</code>, <code>GET /v1/version</code>
            </>,
            "Profiles and their fields, code lists, the vocabulary, and the changelog for the installed catalog.",
            <a href={to("docs/#catalog-discovery")}>Discover codes and vocabulary</a>,
          ],
          [
            <code>GET /v1/decide</code>,
            "The next step for one code.",
            <a href={to("docs/#http-decide")}>Get the next step for a code</a>,
          ],
          [
            <code>POST /v1/decide</code>,
            `The primary decision for a whole response. Needs ${decideSince} or later.`,
            <a href={to("docs/#response-decision")}>Get the primary decision from a response</a>,
          ],
          [
            <code>POST /v1/inspect</code>,
            "An inspection of one response.",
            <a href={to("docs/#http-inspect")}>Inspect a response over HTTP</a>,
          ],
          [
            <code>POST /v1/inspect/batch</code>,
            "Up to 1,000 inspections, each at its input position.",
            <a href={to("docs/#inspect-batch")}>Inspect a batch</a>,
          ],
          [
            <code>POST /v1/inspect/detect</code>,
            "The detected operation and its inspection.",
            <a href={to("docs/#inspect-detect")}>Detect the operation and inspect</a>,
          ],
          [
            <>
              <code>GET /healthz</code>, <code>GET /openapi.json</code>
            </>,
            "The catalog version, and a description of the routes.",
            <a href="#container">Run the API in Docker</a>,
          ],
        ]}
      />
      <RichTable
        label="HTTP API conditions"
        columns={["Condition", "Detail"]}
        rows={[
          ["Tools", "Node.js 22.12 or later and Git."],
          [
            "Existing checkout",
            <>
              Run <code>npm start</code> from its root instead.
            </>,
          ],
          [
            "Catalog version",
            <>
              A checkout can be newer than the published packages. <code>GET /healthz</code> returns the catalog
              version.
            </>,
          ],
        ]}
      />
    </section>
  );
}
