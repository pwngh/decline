// What a read of several responses, or of responses inside another, offers: a strip that steps through a
// batch's events, and buttons that read what an unrecognized response holds. They load with the box's line
// numbers, as only a read shows them.
import { useLayoutEffect, useRef, type KeyboardEvent } from "react";
import type { Event } from "./machine.ts";
import type { BatchView, Part } from "./types.ts";
import "../styles/events.css";

/** The strip had focus when it last chose an event, so the strip that shows next takes it. */
let keep = false;

export interface EventsProps {
  view: BatchView;
  index: number;
  dispatch(event: Event): void;
}

/**
 * A batch's events as radio buttons, each numbered and named by its place and the code its receipt is headed
 * by, with a red dot on each that has a stop. An event that could not be read says why in place of a receipt.
 */
export function Events({ view: { events, total }, index, dispatch }: EventsProps) {
  const group = useRef<HTMLDivElement>(null);
  const name = (i: number) => `Event ${i + 1} of ${events.length} · ${events[i]!.label}`;

  useLayoutEffect(() => {
    if (!keep) return;
    keep = false;
    group.current?.querySelector<HTMLElement>('[aria-checked="true"]')?.focus();
  });

  function choose(i: number) {
    keep = !!group.current?.contains(document.activeElement);
    dispatch({ type: "event", index: i });
  }

  function onKey(event: KeyboardEvent) {
    const last = events.length - 1;
    const to = { ArrowRight: index + 1, ArrowDown: index + 1, ArrowLeft: index - 1, ArrowUp: index - 1, Home: 0, End: last }[event.key];
    if (to === undefined) return;
    event.preventDefault();
    choose(to > last ? 0 : to < 0 ? last : to);
  }

  const strip = (
    <>
      <div ref={group} className="events" role="radiogroup" aria-label="Events" onKeyDown={onKey}>
        <span className="events-now" aria-hidden="true">
          {name(index)}
        </span>
        {events.map(({ stops }, i) => (
          <button
            key={i}
            type="button"
            role="radio"
            aria-checked={i === index}
            aria-label={name(i)}
            tabIndex={i === index ? 0 : -1}
            className={stops ? "is-stop" : undefined}
            onClick={() => choose(i)}
          >
            {i + 1}
          </button>
        ))}
      </div>
      {total > events.length && <p className="receipt-note">{`Showing ${events.length} of ${total} events.`}</p>}
    </>
  );
  const { view } = events[index]!;
  if (view.kind === "decision") return strip;
  return (
    <section className="receipt" aria-label="Decision" tabIndex={-1}>
      {strip}
      <p className="explanation">{view.text}</p>
    </section>
  );
}

/** What an unrecognized response holds that reads as a response of its own: each object by its line, and a list's all at once. */
export function Parts({ parts, dispatch }: { parts: Part[]; dispatch(event: Event): void }) {
  return (
    <div className="read-notice nested-offer">
      <p>Found inside this response:</p>
      {parts.map(({ path, label }) => (
        <button key={path} type="button" onClick={() => dispatch({ type: "part", path })}>
          {label}
        </button>
      ))}
    </div>
  );
}
