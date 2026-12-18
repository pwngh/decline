import { useContext, useEffect, useRef, type KeyboardEvent, type MouseEvent } from "react";
import { useCopy } from "./copy.tsx";
import { ProvenanceContext } from "./provenance.tsx";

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
  /** Short notes on the lines that decided a result, such as "decided by merchantAdviceCode 21", by line number. */
  notes?: [line: number, note: string][];
  /**
   * The first and last line of each returned field the result holds, by the name its row has in the function's
   * table, such as `stops[]`. A row of that table marks these lines while it has focus or the pointer.
   */
  rows?: Record<string, [first: number, last: number]>;
}

function attribute(text: string) {
  return text.replaceAll("&", "&amp;").replaceAll('"', "&quot;").replaceAll("<", "&lt;");
}

/**
 * Lines of highlighted HTML, each numbered by the stylesheet's line counter. `first` is the number of the first
 * line, for the notes, which the stylesheet shows after their lines and copies leave out.
 */
export function numbered(lines: string[], first = 1, notes?: Map<number, string>) {
  return lines
    .map((line, i) => {
      const note = notes?.get(first + i);
      return note ? `<span class="l" data-note="${attribute(note)}">${line}</span>` : `<span class="l">${line}</span>`;
    })
    .join("\n");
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
 *
 * Inside a `Provenance`, the lines of the field a table row names are marked while that row has focus or the
 * pointer, and a click or Enter on a marked line brings the row back into view.
 */
export function JsonView({ block }: { block: JsonBlock }) {
  const view = useRef<HTMLDivElement>(null);
  const [copy, copyStatus] = useCopy();
  const { marked, reveal } = useContext(ProvenanceContext);
  const notes = new Map(block.notes);

  useEffect(() => {
    if (!block.rows) return;
    const lines = [...view.current!.querySelectorAll<HTMLElement>(".json-body .l")];
    for (const line of lines) {
      line.classList.remove("marked");
      line.removeAttribute("tabindex");
    }
    const span = marked === undefined ? undefined : block.rows?.[marked];
    if (span) for (const line of lines.slice(span[0] - 1, span[1])) line.classList.add("marked");
  }, [marked, block.rows]);

  function settle(event: KeyboardEvent) {
    if (event.key === "Enter" && (event.target as Element).matches(".l.marked")) {
      reveal();
      event.preventDefault();
      return;
    }
    if (event.key !== "Escape") return;
    const open = [...view.current!.querySelectorAll<HTMLDetailsElement>("details.json-fold[open]")];
    if (!open.length) return;
    const inside = (event.target as Element).closest<HTMLDetailsElement>("details.json-fold");
    for (const fold of open) fold.open = false;
    inside?.querySelector("summary")?.focus();
    event.preventDefault();
  }

  function follow(event: MouseEvent) {
    // A drag that selects text is not a click on a line.
    if (!(event.target as Element).closest(".l.marked") || !getSelection()?.isCollapsed) return;
    reveal();
  }

  let line = 1;
  return (
    <div ref={view} className="code-block json-view" data-example={block.example} onKeyDown={settle} onClick={follow}>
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
        {block.segments.map((segment, i) => {
          const start = line;
          if ("lines" in segment) {
            line += segment.lines.length;
            return (
              <pre key={i}>
                <code dangerouslySetInnerHTML={{ __html: numbered(segment.lines, start, notes) }} />
              </pre>
            );
          }
          line += 1 + segment.fold.hidden.length;
          return (
            <details
              key={i}
              className="json-fold"
              data-path={segment.fold.path}
              data-lines={segment.fold.hidden.length}
              data-same={segment.fold.same}
            >
              <summary>
                <code dangerouslySetInnerHTML={{ __html: numbered([segment.fold.summary], start, notes) }} />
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
                <code dangerouslySetInnerHTML={{ __html: numbered(segment.fold.hidden, start + 1, notes) }} />
              </pre>
            </details>
          );
        })}
      </div>
      {copyStatus}
    </div>
  );
}
