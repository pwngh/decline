import { useRef, type KeyboardEvent } from "react";
import { useCopy } from "./copy.tsx";

/**
 * A fold: a value shown as its first line until opened, such as a decision's long `report`. Its summary line
 * stays in view and the rest, through the closing bracket, opens below it.
 */
export interface JsonFold {
  /** The value's dotted path, such as `report` or `signals.0.result`. */
  path: string;
  /** The first line, as highlighted HTML. */
  summary: string;
  /** The lines the fold hides, as highlighted HTML. */
  hidden: string[];
  /** An earlier path in view whose value is the same, when the fold only repeats it. */
  same?: string;
}

export type JsonSegment = { lines: string[] } | { fold: JsonFold };

/**
 * A result as `JsonView` shows it, made at build time by `jsonBlock()` in returns/returns.server.ts from
 * the library's own output. Its lines join to `JSON.stringify(value, null, 2)`.
 */
export interface JsonBlock {
  /** Names the block, as in "Copy decide() result". */
  label: string;
  /** The examples.json id, for a function's example. */
  example?: string;
  segments: JsonSegment[];
}

/** Lines of highlighted HTML, each numbered by the stylesheet's line counter. */
export function numbered(lines: string[]) {
  return lines.map((line) => `<span class="l">${line}</span>`).join("\n");
}

/** The powers of two that add up to `count`, largest first. */
function powers(count: number) {
  const found: number[] = [];
  for (let power = 1; power <= count; power *= 2) if (count & power) found.unshift(power);
  return found;
}

/**
 * Shows a result settled at its answer: long or repeated parts fold under their first line, and Enter or a
 * click opens them. Escape folds them again. Copy always takes the whole JSON. Line numbers come from CSS
 * counters, so they stay out of copies, and a closed fold skips the numbers of the lines it hides.
 */
export function JsonView({ block }: { block: JsonBlock }) {
  const view = useRef<HTMLDivElement>(null);
  const [copy, copyStatus] = useCopy();

  function settle(event: KeyboardEvent) {
    if (event.key !== "Escape") return;
    const open = [...view.current!.querySelectorAll<HTMLDetailsElement>("details.json-fold[open]")];
    if (!open.length) return;
    const inside = (event.target as Element).closest<HTMLDetailsElement>("details.json-fold");
    for (const fold of open) fold.open = false;
    inside?.querySelector("summary")?.focus();
    event.preventDefault();
  }

  return (
    <div ref={view} className="code-block json-view" data-example={block.example} onKeyDown={settle}>
      <div className="code-head">
        <span>{block.label}</span>
        <button
          type="button"
          className="copy"
          aria-label={`Copy ${block.label}`}
          onClick={() => {
            const parts = view.current!.querySelectorAll(".json-body :is(pre > code, summary > code)");
            copy([...parts].map((part) => part.textContent).join("\n"), `${block.label} copied.`);
          }}
        >
          Copy
        </button>
      </div>
      <div className="json-body">
        {block.segments.map((segment, i) =>
          "lines" in segment ? (
            <pre key={i}>
              <code dangerouslySetInnerHTML={{ __html: numbered(segment.lines) }} />
            </pre>
          ) : (
            <details
              key={i}
              className="json-fold"
              data-path={segment.fold.path}
              data-lines={segment.fold.hidden.length}
              data-same={segment.fold.same}
            >
              <summary>
                <code dangerouslySetInnerHTML={{ __html: numbered([segment.fold.summary]) }} />
                <span className="fold-note">
                  {segment.fold.hidden.length} lines
                  {segment.fold.same && (
                    <>
                      , same as <code>{segment.fold.same}</code>
                    </>
                  )}
                </span>
                <span className="fold-skip" aria-hidden="true">
                  {powers(segment.fold.hidden.length).map((power) => (
                    <i key={power} className={`skip-${power}`} />
                  ))}
                </span>
              </summary>
              <pre>
                <code dangerouslySetInnerHTML={{ __html: numbered(segment.fold.hidden) }} />
              </pre>
            </details>
          ),
        )}
      </div>
      {copyStatus}
    </div>
  );
}
