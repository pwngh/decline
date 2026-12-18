import type { ReactNode } from "react";
import type { Example } from "./types.ts";

export interface ToolLineProps {
  examples: Example[];
  /** The example the box shows, if it shows one. */
  example: number | null;
  onExample(index: number): void;
  /** The textarea the tools act on. */
  box: string;
  /** The person's text is JSON that Format or Minify would change. */
  canFormat: boolean;
  /** It is formatted already, so the toggle minifies it. */
  formatted: boolean;
  onFormat(): void;
  /** The person's text is taller than the box, or the box was let grow. */
  expandable: boolean;
  expanded: boolean;
  onExpand(): void;
  onOpenFile(): void;
  /** What the last tool did, such as "Formatted.", or why a file was not read. */
  notice: string;
  /** The radios for the box's settled view, while there is one. */
  views?: ReactNode;
}

/**
 * The line under the box: the examples, or what to do when the page's scripts do not run, then the tools.
 * Open file… ends it at every width, as the way to read a file without dragging it onto the card.
 */
export function ToolLine(props: ToolLineProps) {
  const { examples, example, onExample, box, canFormat, formatted, expandable, expanded, notice } = props;
  return (
    <div className="tool-line">
      {examples.length > 0 && (
        <>
          <div className="examples script-only" role="group" aria-label="Examples">
            <span aria-hidden="true">Examples</span>
            {examples.map((item, i) => (
              <button key={item.id} type="button" aria-pressed={example === i} onClick={() => onExample(i)}>
                {item.label}
              </button>
            ))}
          </div>
          <p className="no-script">Enable JavaScript to inspect another response.</p>
        </>
      )}
      <div className="tools script-only">
        {props.views}
        {canFormat && (
          <button type="button" aria-controls={box} onClick={props.onFormat}>
            {formatted ? "Minify" : "Format"}
          </button>
        )}
        {expandable && (
          <button type="button" aria-expanded={expanded} aria-controls={box} onClick={props.onExpand}>
            {expanded ? "Collapse" : "Expand"}
          </button>
        )}
        {/* Below 35rem a document icon stands for the words, which stay its name. */}
        <button type="button" className="open-file" onClick={props.onOpenFile}>
          <svg viewBox="0 0 16 16" width="16" height="16" aria-hidden="true" focusable="false">
            <path d="M3.5 1.5h6l3 3v10h-9Zm6 0v3h3" fill="none" stroke="currentColor" strokeLinejoin="round" />
          </svg>
          <span>Open file…</span>
        </button>
      </div>
      <p className="tool-notice script-only" role="status">
        {notice}
      </p>
    </div>
  );
}
