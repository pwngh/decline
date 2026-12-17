import { useRef } from "react";
import { useCopy } from "./copy.tsx";

export interface CodeBlock {
  label: string;
  /** Made by highlight.server.ts from code in this repository. */
  html: string;
}

export function Code({ label, html }: CodeBlock) {
  const code = useRef<HTMLElement>(null);
  const [copy, copyStatus] = useCopy();
  return (
    <div className="code-block">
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
        <code ref={code} dangerouslySetInnerHTML={{ __html: html }} />
      </pre>
      {copyStatus}
    </div>
  );
}

/** What the library returned for an example's sample data. */
export function Result({ blocks }: { blocks: CodeBlock[] }) {
  return (
    <details className="result">
      <summary>Example result</summary>
      <p>Sample data, run through the JavaScript client when this page was built.</p>
      {blocks.map((block) => (
        <Code key={block.label} {...block} />
      ))}
    </details>
  );
}
