import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { versionNote, type Band } from "./outcome.ts";

export interface StampProps {
  heading: string;
  /** The primary code, large when it is short. */
  code?: { text: string; short: boolean };
  level: 2 | 3;
  bands: Band[];
  /** On the JSON and Code tabs each band keeps only its label line. */
  compact: boolean;
}

/** How many lines of a band's advice show before "more", by the widest screen each applies to. */
const CLAMPS = [
  ["(max-width: 30rem)", 3],
  ["(max-width: 47rem)", 4],
] as const;

const same = (a: readonly boolean[], b: readonly boolean[]) => a.length === b.length && a.every((value, i) => value === b[i]);

/**
 * The outcome and every band, above the receipt's tabs, so the verdict and each stop show on every tab.
 * A band's advice is cut to a few lines on narrow screens, with "more" to show the rest. Only the
 * browser cuts it, once it has measured that the advice is longer: the prerendered page shows all of
 * it, so stop advice is never cut where the page's scripts did not run.
 */
export function Stamp({ heading, code, level, bands, compact }: StampProps) {
  const id = useId();
  const texts = useRef<(HTMLParagraphElement | null)[]>([]);
  const [clampable, setClampable] = useState<readonly boolean[]>([]);
  const [open, setOpen] = useState<readonly boolean[]>([]);
  const Heading = `h${level}` as const;

  const measure = useRef(() => {});
  measure.current = () => {
    const lines = CLAMPS.find(([query]) => matchMedia(query).matches)?.[1] ?? 0;
    const next = bands.map((_, i) => {
      const text = texts.current[i];
      if (!text || !lines) return false;
      // The whole advice's height, whether or not it is cut. A hidden band measures 0 and is not cut.
      return text.scrollHeight > parseFloat(getComputedStyle(text).lineHeight) * lines + 1;
    });
    setClampable((current) => (same(current, next) ? current : next));
  };
  // After every render, before paint: a new result, a tab change or a resize can change what is cut.
  useLayoutEffect(() => measure.current());
  useEffect(() => {
    const resized = () => measure.current();
    addEventListener("resize", resized);
    return () => removeEventListener("resize", resized);
  }, []);

  return (
    <div className={`stamp${compact ? " is-compact" : ""}`}>
      <div className="outcome">
        <Heading>{heading}</Heading>
        {code && <code className={code.short ? "short" : undefined}>{code.text}</code>}
      </div>
      {bands.map((band, i) => {
        const cut = clampable[i] === true;
        const opened = open[i] === true;
        return (
          <div key={`${band.field} ${band.label}`} className={`alert${cut ? " is-clampable" : ""}${opened ? " is-open" : ""}`}>
            <div className="band-head">
              <b>{band.label}</b>
              {band.adds && <span className="band-adds">{`adds to ${band.adds}`}</span>}
            </div>
            <div className="band-body">
              <p
                className="band-text"
                id={`${id}-band-${i}`}
                ref={(node) => {
                  texts.current[i] = node;
                }}
              >
                {band.text}
              </p>
              {cut && (
                <button
                  type="button"
                  className="band-more"
                  aria-expanded={opened}
                  aria-controls={`${id}-band-${i}`}
                  onClick={() => setOpen((current) => bands.map((_, j) => (j === i ? !opened : current[j] === true)))}
                >
                  {opened ? "less" : "more"}
                </button>
              )}
            </div>
            {band.addedIn && <p className="band-version">{versionNote(band.addedIn)}</p>}
          </div>
        );
      })}
    </div>
  );
}
