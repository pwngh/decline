import type { Example } from "./types.ts";

export interface ToolLineProps {
  examples: Example[];
  /** The example the box shows, if it shows one. */
  example: number | null;
  onExample(index: number): void;
}

/** The line under the box: the examples, or what to do when the page's scripts do not run. */
export function ToolLine({ examples, example, onExample }: ToolLineProps) {
  return (
    <div className="tool-line">
      <div className="examples script-only" role="group" aria-label="Examples">
        <span aria-hidden="true">Examples</span>
        {examples.map((item, i) => (
          <button key={item.id} type="button" aria-pressed={example === i} onClick={() => onExample(i)}>
            {item.label}
          </button>
        ))}
      </div>
      <p className="no-script">Enable JavaScript to inspect another response.</p>
    </div>
  );
}
