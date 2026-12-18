import { Code, Result } from "../components/code.tsx";
import { Inline } from "../components/inline.tsx";
import { LanguageTabs } from "../components/language-tabs.tsx";
import type { DocsProps } from "./props.ts";

/** Inspecting one response, a batch, or a response of unknown origin. */
export function Inspection({ code, results, detectPrints }: DocsProps) {
  return (
    <>
      <section>
        <h2 id="http-inspect">Inspect a response over HTTP</h2>
        <p>
          On your own server, POST the same processor, operation and response you pass to{" "}
          <code>inspect</code>. Send at most 64 KiB of UTF-8 JSON. This example inspects a reporting error
          returned by Authorize.net.
        </p>
        <Code {...code.reportingError} />
        <Result blocks={results.reportingError} />
        <p>
          A complete inspection returns <code>200</code>, including when a field is unmapped. An invalid
          request or missing required operation returns <code>400</code>. The server returns{" "}
          <code>413</code> for an oversized body and <code>415</code> for an unsupported media type or
          encoding.
        </p>
      </section>
      <section id="inspect-batch">
        <h2>Inspect a batch</h2>
        <p>
          Pass an array of inspection requests. Each response stays at its input position, including{" "}
          <code>{"{error: \"invalid_input\"}"}</code> for an invalid item. Submit at most 1,000 items. A
          larger batch returns <code>{"{error: \"invalid_input\"}"}</code> for the whole batch and HTTP
          returns status 413. Send the array directly as the JSON body.
        </p>
        <LanguageTabs
          name="inspect-batch-language"
          samples={[
            { choice: "JavaScript", panel: <Code {...code.batchJs} /> },
            { choice: "Python", panel: <Code {...code.batchPython} /> },
            { choice: "PHP", panel: <Code {...code.batchPhp} /> },
          ]}
        />
        <Code {...code.batchCurl} />
      </section>
      <section id="inspect-detect">
        <h2>Detect the operation and inspect</h2>
        <p>
          Pass a parsed response object. One matching operation adds <code>detectedOperation</code> to the
          inspection. Several matches return <code>ambiguous_operation</code> with <code>candidates</code>.
          With no match, the result is <code>unrecognized_operation</code>. If you know the operation, call{" "}
          <code>inspect</code> with it explicitly. The HTTP endpoint accepts the response object as its JSON
          body and returns 400 for either detection error.
        </p>
        <LanguageTabs
          name="inspect-detect-language"
          samples={[
            { choice: "JavaScript", panel: <Code {...code.detectJs} /> },
            { choice: "Python", panel: <Code {...code.detectPython} /> },
            { choice: "PHP", panel: <Code {...code.detectPhp} /> },
          ]}
        />
        <p className="code-line">
          <Inline text={detectPrints} />
        </p>
        <Code {...code.detectCurl} />
      </section>
    </>
  );
}
