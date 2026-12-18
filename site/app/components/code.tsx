import { useRef } from "react";
import { useCopy } from "./copy.tsx";
import { JsonView, numbered, type JsonBlock } from "./json-view.tsx";

export interface CodeBlock {
  label: string;
  /** Made by highlight.server.ts from code in this repository. */
  html: string;
}

/** A code sample with its Copy button. With `lines`, each line carries its number. */
export function Code({ label, html, lines = false }: CodeBlock & { lines?: boolean }) {
  const code = useRef<HTMLElement>(null);
  const [copy, copyStatus] = useCopy();
  return (
    <div className={lines ? "code-block numbered" : "code-block"}>
      <div className="code-head">
        <span>{label}</span>
        <button
          type="button"
          className="copy"
          aria-label={`Copy ${label}`}
          onClick={() => copy(code.current!.textContent!, `${label} copied.`)}
        >
          Copy
        </button>
      </div>
      <pre>
        <code ref={code} dangerouslySetInnerHTML={{ __html: lines ? numbered(html.split("\n")) : html }} />
      </pre>
      {copyStatus}
    </div>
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
