// The box: a native textarea in a frame. Once the page is idle or the box is used, inspect/marks.tsx draws
// a number beside each line in the box's left padding, in step with its scrolling, marks each value a
// receipt read, covers the box with its settled view once focus leaves it, and brings Format and Minify. The
// textarea stays as the browser makes it: what is typed, pasted, undone or selected is the browser's own.
import { useEffect, useLayoutEffect, useRef, useSyncExternalStore, type ChangeEvent, type RefObject } from "react";
import type { MarkKind, Span } from "./types.ts";

type MarksModule = typeof import("./marks.tsx");
type Settled = import("./marks.tsx").Settled;

/** The values a receipt read, for the box to mark while it holds the text they were read from. */
export interface Traced {
  marks: { signal: number; kind: MarkKind; value: Span }[];
  /** The signals to mark, between spaces: first the one a pointer is on, or none, then those of open Why panels. */
  active: string;
  onActive(signal: number | null): void;
}

let loaded: MarksModule | undefined;
let loading: Promise<unknown> | undefined;
const listeners = new Set<() => void>();

/** Loads the line numbers once, when the page is idle or the box is used. A failed load is forgotten. */
export function loadMarks() {
  loading ??= import("./marks.tsx").then(
    (module) => {
      loaded = module;
      for (const listener of listeners) listener();
    },
    (error: unknown) => {
      loading = undefined;
      throw error;
    },
  );
  return loading;
}

function subscribe(listener: () => void) {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

/** What loads with the line numbers, Format and Minify among it, once it has loaded. */
export function useMarks() {
  return useSyncExternalStore(subscribe, () => loaded, () => undefined);
}

/** The kind of change an input event made: a paste or a drop is read at once, typing after a pause. */
function causeOf(event: ChangeEvent<HTMLTextAreaElement>) {
  const kind = (event.nativeEvent as InputEvent).inputType ?? "";
  if (kind.startsWith("insertFromPaste")) return "paste";
  return kind === "insertFromDrop" ? "drop" : "type";
}

export interface EditorProps {
  id: string;
  box: RefObject<HTMLTextAreaElement | null>;
  text: string;
  describedBy: string;
  /** The box may grow to 21 lines instead of 10. */
  expanded: boolean;
  /** The box shows an example: focus selects all of it, so a paste replaces it. */
  selectOnFocus: boolean;
  onText(text: string, cause: "type" | "paste" | "drop"): void;
  onFocus(): void;
  onBlur(): void;
  /** ⌘/Ctrl+Enter. */
  onInspectKey(): void;
  /** Esc in the box. True when it was used, such as to go back after a jump into the box. */
  onEscape(): boolean;
  /** Whether the text is taller than the box. */
  onOverflow(overflow: boolean): void;
  marks?: Traced;
  /** What the box shows once focus leaves it, while it holds the text a read was made from. */
  settled?: Settled;
}

export function Editor({ id, box, text, describedBy, expanded, selectOnFocus, marks, settled, ...on }: EditorProps) {
  const frame = useRef<HTMLDivElement>(null);
  const Marks = useMarks()?.Marks;

  // Where the browser cannot size the box to its text (CSS `field-sizing`), it is sized here after each
  // change of text or width, within the same limits, which the stylesheet sets. Then the box says whether
  // its text is taller than it.
  const fit = useRef(() => {});
  fit.current = () => {
    const node = box.current;
    if (!node) return;
    if (!CSS.supports("field-sizing", "content")) {
      const top = node.scrollTop;
      node.style.height = "0";
      node.style.height = `${node.scrollHeight + node.offsetHeight - node.clientHeight}px`;
      node.scrollTop = top;
    }
    on.onOverflow(node.scrollHeight > node.clientHeight + 1);
  };
  useLayoutEffect(() => fit.current(), [text, expanded]);
  useEffect(() => {
    const resized = () => fit.current();
    addEventListener("resize", resized);
    return () => removeEventListener("resize", resized);
  }, []);

  // The mirror and the settled view hold the text as the page's own, which a page translator would send away: they
  // are not translated.
  return (
    <div ref={frame} className={`editor${expanded ? " is-expanded" : ""}`} translate="no">
      <textarea
        ref={box}
        id={id}
        rows={6}
        spellCheck={false}
        autoCapitalize="none"
        autoComplete="off"
        autoCorrect="off"
        aria-describedby={describedBy}
        placeholder="Paste a gateway response, part of one, or a code such as 2001"
        value={text}
        onFocus={(event) => {
          on.onFocus();
          // An example is selected whole, so a paste replaces it.
          if (selectOnFocus) event.target.select();
        }}
        onBlur={on.onBlur}
        onChange={(event) => on.onText(event.target.value, causeOf(event))}
        onKeyDown={(event) => {
          if ((event.ctrlKey || event.metaKey) && event.key === "Enter" && !event.nativeEvent.isComposing) {
            event.preventDefault();
            on.onInspectKey();
          }
          // After a jump into the box, Esc goes back to where it came from, and does not close search.
          if (event.key === "Escape" && on.onEscape()) {
            event.preventDefault();
            event.stopPropagation();
          }
        }}
      />
      {Marks && <Marks box={box} frame={frame} text={text} traced={marks} settled={settled} />}
    </div>
  );
}
