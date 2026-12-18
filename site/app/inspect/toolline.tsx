import type { Example } from "./types.ts";

export interface ToolLineProps {
  examples: Example[];
  /** The example the box shows, if it shows one. */
  example: number | null;
  onExample(index: number): void;
  /** The textarea the tools act on. */
  box: string;
  /** The person's text is taller than the box, or the box was let grow. */
  expandable: boolean;
  expanded: boolean;
  onExpand(): void;
}

/** The line under the box: the examples, or what to do when the page's scripts do not run, then the tools. */
export function ToolLine({ examples, example, onExample, box, expandable, expanded, onExpand }: ToolLineProps) {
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
      {expandable && (
        <div className="tools script-only">
          <button type="button" aria-expanded={expanded} aria-controls={box} onClick={onExpand}>
            {expanded ? "Collapse" : "Expand"}
          </button>
        </div>
      )}
    </div>
  );
}
