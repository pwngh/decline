import { Code, Result } from "../components/code.tsx";
import { Inline } from "../components/inline.tsx";
import { to } from "../site.ts";
import type { DocsProps } from "./props.ts";

/** Goes before every sample that calls the local server. */
export function StartServerFirst() {
  return (
    <p className="start-first">
      Terminal 2 · <a href="#local-api">Start the local API first</a>
    </p>
  );
}

/** Running the HTTP API and looking up a code with it. */
export function LocalApi({ code, results, statusCodes }: DocsProps) {
  return (
    <>
      <section id="local-api">
        <h2>Start the local API</h2>
        <p>
          Open <strong>Example result</strong> to see what the library returns for sample data. To use curl,
          start the server on your computer. GitHub Pages serves the debugger and static files only.
        </p>
        <p>
          Leave the API running in your first terminal. Use Node 22.12+ and Git. Already in the checkout?
          Run <code>npm start</code> instead.
        </p>
        <Code {...code.startServer} />
        <p>
          To run it in Docker or keep a versioned API URL, see <a href={to("install/#container")}>Install</a>.
        </p>
      </section>
      <section id="rest-request">
        <h2>REST request</h2>
        <Code {...code.restRequest} />
        <p>
          Supply the exact processor, response field and code as strings. Preserve case, spaces and leading
          zeros. Percent-encode each path segment. You can omit the API segment when the field identifies
          one profile for that processor. <code>GET /v1/processors</code> lists the profiles and their
          fields.
        </p>
        <StartServerFirst />
        <Code {...code.holdLookup} />
        <Result blocks={results.holdLookup} />
        <p>
          <Inline text={statusCodes} />
        </p>
      </section>
      <section id="catalog-discovery">
        <h2>Discover codes and vocabulary</h2>
        <p>
          On the self-hosted API, <code>{"GET /v1/{processor}/codes"}</code> returns <code>processor</code>,{" "}
          <code>dataVersion</code> and <code>profiles</code>. Each profile names its <code>api</code> and
          maps each exact field to a sorted list of code strings, including every value in a documented
          range. An unknown processor returns <code>404</code>.
        </p>
        <StartServerFirst />
        <Code {...code.discovery} />
        <p>
          <code>GET /v1/vocabulary</code> returns <code>dataVersion</code> and the entry schema’s{" "}
          <code>vocabulary</code>. For example, <code>vocabulary.baseAction</code> lists the values a lookup
          can return for the next step.
        </p>
        <p>
          To see what changed in the installed catalog, request <code>GET /v1/version</code>. Resolve its{" "}
          <code>changelog</code> link relative to the response URL. The report identifies both snapshots by
          data version and SHA-256 and lists the added, removed and changed codes and fields.
        </p>
      </section>
    </>
  );
}
