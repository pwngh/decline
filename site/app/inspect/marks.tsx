// What the box shows beside its text once the page is idle or the box is used: a number for each line, and
// a line under each value a receipt read. A mirror copies the box's text in the same font and width, so its
// lines wrap where the box's do, and it scrolls with the box. Each line's number sits in the box's left
// padding, beside the line's first row. The mirror is drawn only when the box is wide enough for the numbers,
// and only while it lines up with the box: when its height drifts from the box's, the numbers and marks hide.
// The mirror's text is hidden, so only the box holds the response as text. A marked value a mouse points at from
// the receipt, scrolled out of the box, gets an arrow on the box's edge.
//
// Once focus leaves the box, a settled view covers it at every width: the lines a read used and those around
// them, or every line, with what Scrub PII masks shown as "•••". It takes no pointer events, so the box keeps
// its scrolling, and a press on a line puts the caret at the start of that line in the box.
import { memo, useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import type { Traced } from "./editor.tsx";
import type { Event as InspectorEvent } from "./machine.ts";
import { plural } from "./outcome.ts";
import type { MessageView, OutlineLine, Settle, Span } from "./types.ts";
import { outline } from "./outline.ts";
import { scrub as masksOf } from "./scrub.ts";
import "../styles/marks.css";

// Format and Minify load here too: only the person's own text uses them, never the first example. So do a
// batch's events and the offers for what an unrecognized response holds, which only a read shows.
export { Events, Parts } from "./events.tsx";
export { pretty, reindent, replaceText } from "./format.ts";

/** Which rows the settled view shows: the lines a read used with those around them, or every line. */
export type Fold = "matched" | "full";

/** How the settled view looks: Scrub PII on or off, and the rows it shows. */
export interface Look {
  scrub: boolean;
  fold: Fold;
}

/** The look, and what sets it, as the inspector's state holds them. */
type Looks = [Look, (look: Look) => void];

/** The box's settled view, while the box holds the text the read was made from. */
export interface Settled {
  settle: Settle;
  scrub: boolean;
  fold: Fold;
  /** How many times Esc has folded the inspector. Each time closes the fold rows opened. */
  closed: number;
}

export interface MarksProps {
  box: RefObject<HTMLTextAreaElement | null>;
  frame: RefObject<HTMLDivElement | null>;
  text: string;
  traced?: Traced;
  settled?: Settled;
}

type Mark = Traced["marks"][number];
const NONE: Mark[] = [];

/** The narrowest box that gets line numbers, in rem, as the stylesheet's container query has it. */
const WIDE = 30;

interface LineProps {
  number: number;
  text: string;
  /** Where the line starts in the box's text. */
  from: number;
  marks: Mark[];
  /** The line's marked signals, between spaces. */
  active: string;
}

/** One line of the mirror with its number and marks, drawn again only when they change. */
const Line = memo(function Line({ number, text, from, marks, active }: LineProps) {
  const parts: ReactNode[] = [];
  const lit = active.split(" ");
  let at = 0;
  for (const { signal, kind, value } of marks) {
    const start = value.start - from;
    parts.push(
      text.slice(at, start),
      <span key={start} className={`editor-mark is-${kind}${lit.includes(`${signal}`) ? " is-active" : ""}`} data-signal={signal}>
        <span>{text.slice(start, value.end - from)}</span>
      </span>,
    );
    at = value.end - from;
  }
  parts.push(text.slice(at));
  let kind = active ? "editor-line is-active" : "editor-line";
  if (marks.length) kind += " is-matched";
  return (
    <div className={kind}>
      <span className="editor-num">{number}</span>
      {text ? parts : <br />}
    </div>
  );
});

/** Each line of the text, with the spans Scrub PII masks, sorted by where they start, written as "•••". */
function maskedLines(text: string, spans: Span[]) {
  const out: ReactNode[][] = [];
  let first = 0;
  let from = 0;
  for (const line of text.split("\n")) {
    const end = from + line.length;
    const parts: ReactNode[] = [];
    let at = from;
    while (first < spans.length && spans[first]!.end <= from) first++;
    for (let i = first; i < spans.length && spans[i]!.start < end; i++) {
      const start = Math.max(spans[i]!.start, from);
      parts.push(
        text.slice(at, start),
        <span key={start} className="snapshot-mask">
          "•••"
        </span>,
      );
      at = Math.min(spans[i]!.end, end);
    }
    parts.push(text.slice(at, end));
    out.push(parts);
    from = end + 1;
  }
  return out;
}

interface RowProps {
  line: number;
  parts: ReactNode[];
  signal?: number;
  matched: boolean;
  active: boolean;
}

/** One line of the settled view, with its number. A line holding a value read carries an edge. */
const Row = memo(function Row({ line, parts, signal, matched, active }: RowProps) {
  return (
    <div className={`snapshot-line${matched ? " is-matched" : ""}${active ? " is-active" : ""}`} data-line={line} data-signal={signal}>
      <span className="snapshot-num">{line}</span>
      {parts.some((part) => part !== "") ? parts : <br />}
    </div>
  );
});

/** A row the settled view shows: a line of the text, or a fold row for a run of lines. */
type Shown = { line: number; matched: boolean; signal?: number } | { line: number; fold: NonNullable<OutlineLine["fold"]> };

/** How wide a box's scroll bar is, besides its borders. */
function scrollbar(node: HTMLElement) {
  const style = getComputedStyle(node);
  return node.offsetWidth - node.clientWidth - parseFloat(style.borderLeftWidth) - parseFloat(style.borderRightWidth);
}

/** The row of a list of stacked elements at a height on the screen. */
const rowAt = (rows: Iterable<Element>, y: number) =>
  [...rows].find((row) => {
    const { top, bottom } = row.getBoundingClientRect();
    return top <= y && y < bottom;
  }) as HTMLElement | undefined;

export function Marks({ box, frame, text, traced, settled }: MarksProps) {
  const mirror = useRef<HTMLDivElement>(null);
  const snapshot = useRef<HTMLDivElement>(null);
  const [wide, setWide] = useState(false);
  const [aligned, setAligned] = useState(true);
  const [focused, setFocused] = useState(false);
  // The fold rows opened in the settled view, until it shows another read or Esc folds the inspector.
  const [opened, setOpened] = useState<{ settle?: Settle; closed?: number; lines: number[] }>({ lines: [] });
  // Where the value a pointer is on lies, when it is scrolled out of the box: above or below.
  const [arrow, setArrow] = useState("");
  const latest = useRef(traced);
  latest.current = traced;
  const marks = traced?.marks ?? NONE;
  // Each line, where it starts in the text and the marks on it.
  const lines = useMemo(() => {
    let from = 0;
    // An empty box shows its placeholder alone.
    return (text ? text.split("\n") : []).map((line) => {
      const start = from;
      from += line.length + 1;
      const own = marks.filter(({ value }) => value.start >= start && value.end <= start + line.length);
      return { line, start, marks: own.length ? own.sort((a, b) => a.value.start - b.value.start) : NONE };
    });
  }, [text, marks]);

  const settle = settled?.settle;
  const scrub = !!settled?.scrub;
  const shown = settle && !focused;
  const open = opened.settle === settle && opened.closed === settled?.closed ? opened.lines : [];
  // The rows of Matched only, and what Scrub PII masks.
  const cover = useMemo(() => {
    if (!settle) return;
    const { read, leaves, kept, operation } = settle.cover();
    return { outline: outline(read, text, kept), ...masksOf(read, text, leaves, kept, operation) };
  }, [text, settle]);
  const parts = useMemo(
    () => (cover ? maskedLines(text, scrub ? [...cover.masks, ...cover.keyMasks].sort((a, b) => a.start - b.start) : []) : []),
    [text, cover, scrub],
  );
  // The rows the settled view shows: every line, or the outline with the fold rows opened as their lines.
  const rows = useMemo((): Shown[] => {
    if (!cover) return [];
    const signals = new Map(cover.outline.filter(({ kind }) => kind === "matched").map(({ line, signal }) => [line, signal]));
    const line = (n: number) => ({ line: n, matched: signals.has(n), signal: signals.get(n) });
    if (settled?.fold === "full") return parts.map((_, i) => line(i + 1));
    return cover.outline.flatMap<Shown>(({ line: n, fold }) =>
      !fold ? [line(n)] : open.includes(n) ? Array.from({ length: fold.to - n + 1 }, (_, i) => line(n + i)) : [{ line: n, fold }],
    );
  }, [cover, settled?.fold, parts, open]);

  // The line at the top of the box, and how far into it the box is scrolled, from the mirror's lines when they show.
  const topOf = (node: HTMLTextAreaElement) => {
    const rows = mirror.current?.children;
    const height = parseFloat(getComputedStyle(node).lineHeight) || 24;
    if (!rows?.length) return { line: Math.floor(node.scrollTop / height) + 1, into: node.scrollTop % height };
    let line = 1;
    while (line < rows.length && (rows[line] as HTMLElement).offsetTop <= node.scrollTop) line++;
    return { line, into: node.scrollTop - (rows[line - 1] as HTMLElement).offsetTop };
  };
  // Where a line starts in the box, from the mirror's lines when they show, else one row a line.
  const lineTop = (node: HTMLTextAreaElement, line: number) => {
    const row = mirror.current?.children[line - 1];
    return row instanceof HTMLElement ? row.offsetTop : (line - 1) * (parseFloat(getComputedStyle(node).lineHeight) || 24);
  };

  const point = useRef(() => {});
  point.current = () => {
    const node = box.current;
    const pointed = latest.current?.active.split(" ")[0];
    const mark = pointed && mirror.current?.querySelector(`:scope:not(.is-off) [data-signal="${pointed}"]`);
    let next = "";
    if (node && mark) {
      const { top, bottom } = mark.getBoundingClientRect();
      const inside = node.getBoundingClientRect().top + node.clientTop;
      if (bottom <= inside) next = "up";
      else if (top >= inside + node.clientHeight) next = "down";
    }
    setArrow(next);
  };

  // The settled view shows the lines the box would show: the line at the box's top, or the fold row holding it.
  const follow = useRef(() => {});
  follow.current = () => {
    const node = box.current;
    const view = snapshot.current;
    if (!node || !view) return;
    const { line, into } = topOf(node);
    const row = [...view.children].findLast((child) => Number((child as HTMLElement).dataset.line) <= line) as HTMLElement | undefined;
    view.scrollTop = row ? row.offsetTop + (Number(row.dataset.line) === line ? into : 0) : 0;
  };

  // The mirror takes the box's width inside its scroll bar, so its lines wrap where the box's do, and the
  // box's scroll position. When its height differs from the box's text, it has not lined up. The settled view
  // leaves the box's scroll bar uncovered.
  const sync = useRef(() => {});
  sync.current = () => {
    const node = box.current;
    const outer = frame.current;
    if (!node || !outer) return;
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    setWide(outer.getBoundingClientRect().width >= WIDE * rem);
    if (snapshot.current) snapshot.current.style.right = `${parseFloat(getComputedStyle(node).borderRightWidth) + scrollbar(node)}px`;
    follow.current();
    const copy = mirror.current;
    if (!copy) return;
    copy.style.paddingRight = `${parseFloat(getComputedStyle(node).paddingRight) + scrollbar(node)}px`;
    copy.scrollTop = node.scrollTop;
    setAligned(Math.abs(copy.scrollHeight - node.scrollHeight) <= 1);
    point.current();
  };
  useLayoutEffect(() => sync.current());

  // A press on the settled view goes to the box beneath it. On a fold row it opens the row, and on a line it puts
  // the caret at the start of that line, keeping the line where it was.
  const press = useRef((_: MouseEvent) => {});
  press.current = (event) => {
    const node = box.current;
    const view = snapshot.current;
    const row = view && event.button === 0 ? rowAt(view.children, event.clientY) : undefined;
    if (!node || !view || !row) return;
    event.preventDefault();
    const line = Number(row.dataset.line);
    if ("fold" in row.dataset) return setOpened({ settle, closed: settled?.closed, lines: [...open, line] });
    const top = row.getBoundingClientRect().top - view.getBoundingClientRect().top;
    const start = lines[line - 1]?.start ?? 0;
    node.focus({ preventScroll: true });
    node.setSelectionRange(start, start);
    node.scrollTop = lineTop(node, line) - top;
  };

  useEffect(() => {
    const node = box.current;
    const outer = frame.current;
    if (!node || !outer) return;
    setFocused(document.activeElement === node);
    const scrolled = () => {
      if (mirror.current) mirror.current.scrollTop = node.scrollTop;
      follow.current();
      point.current();
    };
    // With a mouse over a line that holds a marked value, the value and its field in the receipt are marked. Over
    // the settled view, its line holding a value read.
    const moved = (event: PointerEvent) => {
      if (event.pointerType !== "mouse") return;
      const view = snapshot.current;
      const copy = mirror.current;
      if (view) {
        const signal = rowAt(view.children, event.clientY)?.dataset.signal;
        return latest.current?.onActive(signal ? Number(signal) : null);
      }
      const shown = copy && !copy.classList.contains("is-off") ? copy.querySelectorAll<HTMLElement>(".editor-mark") : [];
      const hit = [...shown].find((mark) => {
        const { top, bottom } = mark.parentElement!.getBoundingClientRect();
        return top <= event.clientY && event.clientY < bottom;
      });
      latest.current?.onActive(hit ? Number(hit.dataset.signal) : null);
    };
    const left = () => latest.current?.onActive(null);
    const pressed = (event: MouseEvent) => press.current(event);
    const focus = () => setFocused(true);
    const blur = () => setFocused(false);
    const observer = new ResizeObserver(() => sync.current());
    observer.observe(outer);
    observer.observe(node);
    node.addEventListener("scroll", scrolled, { passive: true });
    node.addEventListener("pointermove", moved, { passive: true });
    node.addEventListener("pointerleave", left);
    node.addEventListener("mousedown", pressed);
    node.addEventListener("focus", focus);
    node.addEventListener("blur", blur);
    return () => {
      observer.disconnect();
      node.removeEventListener("scroll", scrolled);
      node.removeEventListener("pointermove", moved);
      node.removeEventListener("pointerleave", left);
      node.removeEventListener("mousedown", pressed);
      node.removeEventListener("focus", focus);
      node.removeEventListener("blur", blur);
    };
  }, [box, frame]);

  const active = traced?.active.split(" ") ?? [];
  return (
    <>
      {wide && (
        <>
          <div className="editor-gutter" aria-hidden="true" />
          <div ref={mirror} className={`editor-mirror${aligned ? "" : " is-off"}`} aria-hidden="true">
            {lines.map(({ line, start, marks: own }, i) => (
              <Line
                key={i}
                number={i + 1}
                text={line}
                from={start}
                marks={own}
                active={own
                  .filter(({ signal }) => active.includes(`${signal}`))
                  .map(({ signal }) => signal)
                  .join(" ")}
              />
            ))}
          </div>
          {arrow && (
            <span className={`editor-arrow is-${arrow}`} aria-hidden="true">
              <svg viewBox="0 0 10 6" width="10" height="6">
                <path d={arrow === "up" ? "M0 6 5 0l5 6Z" : "M0 0h10L5 6Z"} fill="currentColor" />
              </svg>
            </span>
          )}
        </>
      )}
      {shown && (
        <div ref={snapshot} className={`editor-snapshot${open.length ? " is-open" : ""}`} aria-hidden="true">
          {rows.map((row) =>
            "fold" in row ? (
              <div key={`f${row.line}`} className="snapshot-fold" data-line={row.line} data-fold="">
                {`${/^\s*/u.exec(text.slice(lines[row.line - 1]!.start))![0]}⋯ ${row.fold.to - row.line + 1} ${row.fold.to > row.line ? "lines" : "line"}`}
                {row.fold.keys.length > 0 && ` · ${row.fold.keys.join(", ")}${row.fold.more ? ", …" : ""}`}
              </div>
            ) : (
              <Row
                key={row.line}
                line={row.line}
                parts={parts[row.line - 1]!}
                signal={row.signal}
                matched={row.matched}
                active={row.signal !== undefined && active.includes(`${row.signal}`)}
              />
            ),
          )}
        </div>
      )}
    </>
  );
}

const SCRUB =
  "Masks values in the box when you are not typing, and in the JSON tab's copy. It runs in this tab and is a heuristic: it " +
  "can miss a name in free text. Links, notes and code never include your response's values.";

/** The switch for Scrub PII, which ends the privacy sentence while the box holds the person's own text. */
export function ScrubSwitch({ look: [look, onLook] }: { look: Looks }) {
  return (
    <>
      {" · "}
      <button
        type="button"
        role="switch"
        aria-checked={look.scrub}
        className="scrub-switch script-only"
        title={SCRUB}
        onClick={() => onLook({ ...look, scrub: !look.scrub })}
      >
        Scrub PII
      </button>
    </>
  );
}

/**
 * Puts the catalog code one edit away from a code typed on its own in the box, as an edit of the box's own, which
 * ⌘/Ctrl+Z undoes, read as typing is. Focus stays in the box.
 */
export function Try({ view: { near }, box, dispatch }: { view: MessageView; box: RefObject<HTMLTextAreaElement | null>; dispatch(event: InspectorEvent): void }) {
  return (
    near && <button
      type="button"
      className="inspector-search"
      onClick={() => {
        const node = box.current!;
        node.focus();
        node.select();
        if (!document.execCommand("insertText", false, near.code)) dispatch({ type: "input", text: near.code, cause: "type" });
      }}
    >
      {`Try ${near.code} · ${plural(near.fields, "field", "fields")}`}
    </button>
  );
}

const VIEWS: [Fold, string][] = [
  ["matched", "Matched only"],
  ["full", "Full payload"],
];

/** The pair of radios that chooses what the settled view shows. */
export function BoxView({ look: [look, onLook] }: { look: Looks }) {
  const name = useId();
  return (
    <div className="box-view script-only" role="radiogroup" aria-label="Box view when you are not typing">
      {VIEWS.map(([value, label]) => (
        <label key={value}>
          <input type="radio" name={name} checked={look.fold === value} onChange={() => onLook({ ...look, fold: value })} />
          {label}
        </label>
      ))}
    </div>
  );
}
