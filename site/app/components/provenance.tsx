import { createContext, useEffect, useRef, useState, type KeyboardEvent, type ReactNode, type SyntheticEvent } from "react";

interface Provenance {
  /** Whether a fields table and its results are linked here. */
  linked: boolean;
  /** The row whose field is marked in the result shown, by its name in the fields table, such as `stops[]`. */
  marked?: string;
  /** Whether the rows mark lines. Only once the page's scripts run: without them nothing is marked. */
  live: boolean;
  /** Brings the marked row into view and gives it focus. */
  reveal: () => void;
}

export const ProvenanceContext = createContext<Provenance>({ linked: false, live: false, reveal: () => {} });

const ROW = "tr[data-row]";

function rowAt(event: SyntheticEvent) {
  return (event.target as Element).closest<HTMLTableRowElement>(ROW);
}

/**
 * A function's fields table beside its results, linked both ways. A row that has focus or the pointer marks
 * its field's lines in the result shown, and the marks stay while the pointer crosses to the result. A click on
 * a marked line, or Enter on it, brings the row back into view. From the keyboard, Enter on a row moves to its
 * first marked line, and Escape clears the marks.
 */
export function Provenance({ className, children }: { className: string; children: ReactNode }) {
  const root = useRef<HTMLDivElement>(null);
  const [marked, setMarked] = useState<string>();
  const [live, setLive] = useState(false);
  useEffect(() => setLive(true), []);

  // Beside the table, the result scrolls on its own: bring the marked lines into its view, and leave the page
  // where it is. Stacked on a phone, the result is in the page's own flow, so nothing moves.
  useEffect(() => {
    const lines = [...root.current!.querySelectorAll<HTMLElement>(".json-view .l.marked")].filter(
      (line) => line.getClientRects().length,
    );
    const column = lines[0]?.closest<HTMLElement>(".call-example");
    if (!column || getComputedStyle(column).overflowY === "visible" || column.scrollHeight <= column.clientHeight) return;
    const view = column.getBoundingClientRect();
    const top = lines[0]!.getBoundingClientRect().top - view.top;
    const bottom = lines.at(-1)!.getBoundingClientRect().bottom - view.top;
    if (top >= 0 && bottom <= column.clientHeight) return;
    column.scrollTop += top - column.clientHeight / 4;
  }, [marked]);

  function reveal() {
    const row = [...root.current!.querySelectorAll<HTMLTableRowElement>(ROW)].find((each) => each.dataset.row === marked);
    if (!row) return;
    row.scrollIntoView({ block: "nearest" });
    row.focus({ preventScroll: true });
  }

  function keys(event: KeyboardEvent) {
    const row = rowAt(event);
    if (!row || event.target !== row) return;
    if (event.key === "Escape") {
      setMarked(undefined);
      return;
    }
    if (event.key !== "Enter") return;
    const line = [...root.current!.querySelectorAll<HTMLElement>(".json-view .l.marked")].find(
      (each) => each.getClientRects().length,
    );
    if (!line) return;
    line.tabIndex = -1;
    line.scrollIntoView({ block: "nearest" });
    line.focus({ preventScroll: true });
    event.preventDefault();
  }

  /** Clears the marks once the pointer has left the table and its results, and focus is on neither a row nor a line. */
  function leave() {
    requestAnimationFrame(() => {
      const here = root.current;
      const focused = document.activeElement;
      const kept = here?.contains(focused) && focused!.matches(`${ROW}, .l.marked`);
      if (here && !here.matches(":hover") && !kept) setMarked(undefined);
    });
  }

  return (
    <ProvenanceContext value={{ linked: true, marked, live, reveal }}>
      <div
        ref={root}
        className={className}
        onMouseOver={(event) => {
          const row = rowAt(event);
          if (row) setMarked(row.dataset.row);
        }}
        onFocus={(event) => {
          const row = rowAt(event);
          if (row && event.target === row) setMarked(row.dataset.row);
        }}
        onKeyDown={keys}
        onMouseLeave={leave}
        onBlur={leave}
      >
        {children}
      </div>
    </ProvenanceContext>
  );
}
