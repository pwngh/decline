// The fields a receipt was read from, as chips under its matched line. Each names where its value sits in the
// box and the code read there. A value the catalog does not know, or the library does not accept, is named by
// its field and line only: it may be personal.
import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { blocks, linesOf, warns } from "./outcome.ts";
import type { DecisionView, MarkKind, Span } from "./types.ts";

export interface Chip {
  signal: number;
  kind: MarkKind;
  /** What the chip shows, such as `$.merchantAdviceCode → 21 · L3`. */
  text: string;
  /** What the chip is called once it is a button: `merchantAdviceCode 21, line 3, adds a stop`. */
  name: string;
  value: Span;
}

/** What the receipt does with the fields it read: marks one, shows one in the box or copies its path. */
export interface Trace {
  active: number | null;
  /** The box holds other text than the text the receipt read. */
  edited: boolean;
  /** Counts the Esc presses that close what the receipt has open. */
  fold: number;
  /** Opens the receipt's pair in Side by side, on the homepage. */
  compare?: () => void;
  /** A finger pressed last in the inspector, so a Why panel offers to put the caret at its line. */
  touch: boolean;
  /** Shows a value in the box: selected, or for a finger only marked and scrolled to, so the keyboard stays closed. */
  onShow(signal: number, from: HTMLElement): void;
  onCopy(signal: number): void;
  /** Puts the caret after a value, for a finger that means to change it. */
  onEdit(signal: number, from: HTMLElement): void;
  /** A Why panel opened or closed. While one is open, the box marks its line. */
  onWhy(): void;
  /** Scrub PII is on: Copy decide() result masks the values the library echoed that the strict rule refuses. */
  scrub: boolean;
}

/** What a band does, in the words of its chip and its Why panel. */
export function bandDoes(view: DecisionView, signal: number) {
  const entry = linesOf(view).lines[signal]?.entry;
  if (!entry || !warns(entry)) return;
  if (!blocks(entry)) return "retires the card";
  return entry.baseAction === "pause_customer_transfers" ? "pauses customer transfers" : "adds a stop";
}

/** A chip for each value whose place in the text is known, in the order the text holds them. */
export function chipsOf(view: DecisionView): Chip[] {
  const { lines, primary } = linesOf(view);
  return (view.sources ?? [])
    .map(({ signal, local, value }): Chip => {
      const { field = "", entry, invalid } = lines[signal] ?? {};
      const where = `line ${value.line}`;
      if (!entry) {
        const what = invalid ? "not a code" : "not in the catalog";
        return { signal, kind: invalid ? "invalid" : "unknown", text: `${field} · ${what} · L${value.line}`, name: `${field}, ${where}, ${what}`, value };
      }
      const does = bandDoes(view, signal);
      return {
        signal,
        kind: does ? "stop" : entry === primary ? "primary" : "other",
        text: `${local} → ${entry.code} · L${value.line}`,
        name: `${field} ${entry.code}, ${where}${does ? `, ${does}` : ""}`,
        value,
      };
    })
    .sort((a, b) => a.value.start - b.value.start);
}

/** How many chips show before "+n more", when that hides more than one. */
const SHOWN = 5;
/** Chips made after the page's scripts first ran are buttons from the start. */
let hydrated = false;

/**
 * The chips are plain text in the prerendered page. Once the page's scripts run they become buttons in a
 * toolbar: arrows move between them, Enter shows the value in the box and Shift+Enter copies its path. A mouse
 * over a chip shows an icon at its end that copies the path.
 */
export function Provenance({ chips, trace }: { chips: Chip[]; trace: Trace }) {
  const [ready, setReady] = useState(hydrated);
  const [all, setAll] = useState(false);
  const [current, setCurrent] = useState(0);
  const buttons = useRef<(HTMLButtonElement | null)[]>([]);
  const [fold, setFold] = useState(trace.fold);
  if (fold !== trace.fold) {
    setFold(trace.fold);
    setAll(false);
  }
  const was = useRef(all);
  useEffect(() => {
    hydrated = true;
    setReady(true);
  }, []);
  // The chip that took the place of "+n more" keeps focus, and gives it back to "+n more" when Esc hides it.
  useEffect(() => {
    if (all || (was.current && document.activeElement === document.body)) buttons.current[SHOWN]?.focus();
    was.current = all;
  }, [all]);
  const more = ready && !all && chips.length > SHOWN + 1;
  const shown = more ? chips.slice(0, SHOWN) : chips;
  const count = shown.length + (more ? 1 : 0);

  function onKey(event: KeyboardEvent) {
    const next = { ArrowRight: current + 1, ArrowLeft: current - 1, Home: 0, End: count - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    const index = (next + count) % count;
    setCurrent(index);
    buttons.current[index]?.focus();
  }

  const roving = (i: number) => ({
    ref: (node: HTMLButtonElement | null) => {
      buttons.current[i] = node;
    },
    type: "button" as const,
    tabIndex: i === current ? 0 : -1,
    onFocus: () => setCurrent(i),
  });

  return (
    // Plain text has no name: only the toolbar is called Fields read.
    <div
      className="receipt-fields"
      role={ready ? "toolbar" : undefined}
      aria-label={ready ? "Fields read" : undefined}
      onKeyDown={ready ? onKey : undefined}
    >
      {shown.map((chip, i) => {
        const className = `chip is-${chip.kind}${chip.signal === trace.active ? " is-active" : ""}`;
        return ready ? (
          <span key={chip.signal} className="chip-slot" data-signal={chip.signal}>
            <button
              {...roving(i)}
              className={className}
              aria-label={`${chip.name}. Show in response`}
              onClick={(event) => trace.onShow(chip.signal, event.currentTarget)}
              onKeyDown={(event) => {
                if (event.key !== "Enter" || !event.shiftKey) return;
                event.preventDefault();
                trace.onCopy(chip.signal);
              }}
            >
              {chip.text}
            </button>
            {/* Shown only under a mouse. Keys copy with Shift+Enter, so the icon takes no Tab stop. */}
            <button type="button" className="chip-copy" tabIndex={-1} aria-label="Copy path" onClick={() => trace.onCopy(chip.signal)}>
              <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
                <path d="M5 1h9v10h-2V3H5Zm-3 4h8v10H2Zm2 2v6h4V7Z" fill="currentColor" />
              </svg>
            </button>
          </span>
        ) : (
          <span key={chip.signal} className={className}>
            {chip.text}
          </span>
        );
      })}
      {more && (
        <button {...roving(SHOWN)} className="chip" onClick={() => setAll(true)}>
          {`+${chips.length - SHOWN} more`}
        </button>
      )}
      {trace.edited && <span className="edited">Edited since this read</span>}
    </div>
  );
}
