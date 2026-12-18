// What the box shows beside its text once the page is idle or the box is used: a number for each line, and
// a line under each value a receipt read. A mirror copies the box's text in the same font and width, so its
// lines wrap where the box's do, and it scrolls with the box. Each line's number sits in the box's left
// padding, beside the line's first row. The mirror is drawn only when the box is wide enough for the numbers,
// and only while it lines up with the box: when its height drifts from the box's, the numbers and marks hide.
// The mirror's text is hidden, so only the box holds the response as text. A marked value a mouse points at from
// the receipt, scrolled out of the box, gets an arrow on the box's edge.
import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState, type ReactNode, type RefObject } from "react";
import type { Traced } from "./editor.tsx";
import "../styles/marks.css";

// Format and Minify load here too: only the person's own text uses them, never the first example. So do a
// batch's events and the offers for what an unrecognized response holds, which only a read shows.
export { Events, Parts } from "./events.tsx";
export { pretty, reindent, replaceText } from "./format.ts";

export interface MarksProps {
  box: RefObject<HTMLTextAreaElement | null>;
  frame: RefObject<HTMLDivElement | null>;
  text: string;
  traced?: Traced;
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
  return (
    <div className={active ? "editor-line is-active" : "editor-line"}>
      <span className="editor-num">{number}</span>
      {text ? parts : <br />}
    </div>
  );
});

/** How wide a box's scroll bar is, besides its borders. */
function scrollbar(node: HTMLElement) {
  const style = getComputedStyle(node);
  return node.offsetWidth - node.clientWidth - parseFloat(style.borderLeftWidth) - parseFloat(style.borderRightWidth);
}

export function Marks({ box, frame, text, traced }: MarksProps) {
  const mirror = useRef<HTMLDivElement>(null);
  const [wide, setWide] = useState(false);
  const [aligned, setAligned] = useState(true);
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

  // The mirror takes the box's width inside its scroll bar, so its lines wrap where the box's do, and the
  // box's scroll position. When its height differs from the box's text, it has not lined up.
  const sync = useRef(() => {});
  sync.current = () => {
    const node = box.current;
    const outer = frame.current;
    if (!node || !outer) return;
    const rem = parseFloat(getComputedStyle(document.documentElement).fontSize);
    setWide(outer.getBoundingClientRect().width >= WIDE * rem);
    const copy = mirror.current;
    if (!copy) return;
    copy.style.paddingRight = `${parseFloat(getComputedStyle(node).paddingRight) + scrollbar(node)}px`;
    copy.scrollTop = node.scrollTop;
    setAligned(Math.abs(copy.scrollHeight - node.scrollHeight) <= 1);
    point.current();
  };
  useLayoutEffect(() => sync.current());

  useEffect(() => {
    const node = box.current;
    const outer = frame.current;
    if (!node || !outer) return;
    const scrolled = () => {
      if (mirror.current) mirror.current.scrollTop = node.scrollTop;
      point.current();
    };
    // With a mouse over a line that holds a marked value, the value and its field in the receipt are marked.
    const moved = (event: PointerEvent) => {
      if (event.pointerType !== "mouse") return;
      const copy = mirror.current;
      const shown = copy && !copy.classList.contains("is-off") ? copy.querySelectorAll<HTMLElement>(".editor-mark") : [];
      const hit = [...shown].find((mark) => {
        const { top, bottom } = mark.parentElement!.getBoundingClientRect();
        return top <= event.clientY && event.clientY < bottom;
      });
      latest.current?.onActive(hit ? Number(hit.dataset.signal) : null);
    };
    const left = () => latest.current?.onActive(null);
    const observer = new ResizeObserver(() => sync.current());
    observer.observe(outer);
    observer.observe(node);
    node.addEventListener("scroll", scrolled, { passive: true });
    node.addEventListener("pointermove", moved, { passive: true });
    node.addEventListener("pointerleave", left);
    return () => {
      observer.disconnect();
      node.removeEventListener("scroll", scrolled);
      node.removeEventListener("pointermove", moved);
      node.removeEventListener("pointerleave", left);
    };
  }, [box, frame]);

  if (!wide) return null;
  const active = traced?.active.split(" ") ?? [];
  return (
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
  );
}
