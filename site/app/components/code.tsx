import { useRef } from "react";
import { useCopy } from "./copy.tsx";
import { Inline } from "./inline.tsx";
import { JsonView, numbered, type JsonBlock } from "./json-view.tsx";

export interface CodeBlock {
  label: string;
  /** Made by highlight.server.ts from code in this repository. */
  html: string;
  /** One line under the block that says what the command does. `Backticks` mark code. */
  line?: string;
}

/**
 * A code sample with its Copy button. With `lines`, each line carries its number. `copied`, when given, is what
 * Copy writes in place of the shown text, and the notice it gives.
 */
export function Code({ label, html, line, lines = false, copied }: CodeBlock & { lines?: boolean; copied?: [string, string] }) {
  const code = useRef<HTMLElement>(null);
  const [copy, copyStatus] = useCopy();
  return (
    <>
      <div className={lines ? "code-block numbered" : "code-block"}>
        <div className="code-head">
          <span>{label}</span>
          <button
            type="button"
            className="copy"
            aria-label={`Copy ${label}`}
            onClick={() => copy(...(copied ?? [code.current!.textContent!, `${label} copied.`]))}
          >
            Copy
          </button>
        </div>
        <pre>
          <code ref={code} dangerouslySetInnerHTML={{ __html: lines ? numbered(html.split("\n")) : html }} />
        </pre>
        {copyStatus}
      </div>
      {line && (
        <p className="code-line">
          <Inline text={line} />
        </p>
      )}
    </>
  );
}

/** What the library returned for an example's sample data. */
export function Result({ blocks }: { blocks: JsonBlock[] }) {
  return (
    <details className="result">
      <summary>Example result</summary>
      <p>Sample data, run through the JavaScript client when this page was built.</p>
      {blocks.map((block) => (
        <JsonView key={block.label} block={block} />
      ))}
    </details>
  );
}
