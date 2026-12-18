// What the box shows beside its text once the page is idle or the box is used: a number for each line.
// A mirror copies the box's text in the same font and width, so its lines wrap where the box's do, and it
// scrolls with the box. Each line's number sits in the box's left padding, beside the line's first row.
// The mirror is drawn only when the box is wide enough for the numbers, and only while it lines up with
// the box: when its height drifts from the box's, the numbers hide.
import { memo, useEffect, useLayoutEffect, useRef, useState, type RefObject } from "react";
import "../styles/marks.css";

export interface MarksProps {
  box: RefObject<HTMLTextAreaElement | null>;
  frame: RefObject<HTMLDivElement | null>;
  text: string;
}

/** The narrowest box that gets line numbers, in rem, as the stylesheet's container query has it. */
const WIDE = 30;

/** One line of the mirror with its number, drawn again only when it changes. */
const Line = memo(function Line({ number, text }: { number: number; text: string }) {
  return (
    <div className="editor-line">
      <span className="editor-num">{number}</span>
      {text || <br />}
    </div>
  );
});

/** How wide a box's scroll bar is, besides its borders. */
function scrollbar(node: HTMLElement) {
  const style = getComputedStyle(node);
  return node.offsetWidth - node.clientWidth - parseFloat(style.borderLeftWidth) - parseFloat(style.borderRightWidth);
}

export function Marks({ box, frame, text }: MarksProps) {
  const mirror = useRef<HTMLDivElement>(null);
  const [wide, setWide] = useState(false);
  const [aligned, setAligned] = useState(true);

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
  };
  useLayoutEffect(() => sync.current());

  useEffect(() => {
    const node = box.current;
    const outer = frame.current;
    if (!node || !outer) return;
    const scrolled = () => {
      if (mirror.current) mirror.current.scrollTop = node.scrollTop;
    };
    const observer = new ResizeObserver(() => sync.current());
    observer.observe(outer);
    observer.observe(node);
    node.addEventListener("scroll", scrolled, { passive: true });
    return () => {
      observer.disconnect();
      node.removeEventListener("scroll", scrolled);
    };
  }, [box, frame]);

  if (!wide) return null;
  // An empty box shows its placeholder alone.
  const lines = text ? text.split("\n") : [];
  return (
    <>
      <div className="editor-gutter" aria-hidden="true" />
      <div ref={mirror} className={`editor-mirror${aligned ? "" : " is-off"}`} aria-hidden="true">
        {lines.map((line, i) => (
          <Line key={i} number={i + 1} text={line} />
        ))}
      </div>
    </>
  );
}
