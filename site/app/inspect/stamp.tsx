import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { rowId } from "../content/catalog.ts";
import { to } from "../site.ts";
import { linesOf, versionNote, type Band } from "./outcome.ts";
import { bandDoes, type Trace } from "./provenance.tsx";
import type { DecisionView } from "./types.ts";

export interface StampProps {
  view: DecisionView;
  heading: string;
  /** The primary code, large when it is short. */
  code?: { text: string; short: boolean };
  level: 2 | 3;
  bands: Band[];
  /** On the JSON and Code tabs each band keeps only its label line. */
  compact: boolean;
  trace: Trace;
}

/**
 * Why a band or the next step shows: where its code sits in the text, the catalog row it maps to and what
 * that code does to the outcome. Stops add to the primary outcome, as the library reports them.
 */
export function Why({ view, signal, trace }: { view: DecisionView; signal: number; trace: Trace }) {
  const { lines, primary } = linesOf(view);
  const { field, entry } = lines[signal]!;
  if (!entry) return null;
  const source = view.sources?.find((found) => found.signal === signal);
  const { name, slug } = view.provider;
  const main = primary && lines.find((line) => line.entry === primary);
  const does = bandDoes(view, signal)?.replace("a stop", "this stop");
  let sentence = `${field} ${entry.code} ${does ?? "gives the outcome"}.`;
  if (entry === primary) sentence = `${field} ${entry.code} gives the outcome${does ? ` and ${does}` : ""}.`;
  else if (main) sentence += ` The outcome comes from ${main.field} ${main.entry!.code}.`;
  else sentence += " No field gives the outcome.";
  return (
    <div className="why">
      {source && <code>{`${source.local} → ${entry.code} · line ${source.value.line}`}</code>}
      <p>{`${name} ${entry.api} / ${entry.field} ${entry.code} → ${entry.reason} · ${entry.baseAction}`}</p>
      <p>{sentence}</p>
      <p className="why-tools">
        {slug && <a href={`${to(`providers/${slug}/`)}#${rowId(entry.processor, entry.api, entry.field, entry.code)}`}>{`${name} row`}</a>}
        {source && (
          <>
            <button type="button" className="script-only" onClick={(event) => trace.onShow(signal, event.currentTarget)}>
              Show in response
            </button>
            <button type="button" className="script-only" onClick={() => trace.onCopy(signal)}>
              Copy path
            </button>
            {/* A chip's tap leaves the keyboard closed, so a finger gets to the value from here. */}
            {trace.touch && (
              <button type="button" onClick={(event) => trace.onEdit(signal, event.currentTarget)}>
                {`Edit at line ${source.value.line}`}
              </button>
            )}
          </>
        )}
      </p>
    </div>
  );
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
export function Stamp({ view, heading, code, level, bands, compact, trace }: StampProps) {
  const id = useId();
  const texts = useRef<(HTMLParagraphElement | null)[]>([]);
  const [clampable, setClampable] = useState<readonly boolean[]>([]);
  const [open, setOpen] = useState<readonly boolean[]>([]);
  const [fold, setFold] = useState(trace.fold);
  if (fold !== trace.fold) {
    setFold(trace.fold);
    setOpen([]);
  }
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
            <details className="band-why" onToggle={trace.onWhy}>
              <summary data-signal={band.signal}>
                <b>{band.label}</b>
                {band.adds && <span className="band-adds">{`adds to ${band.adds}`}</span>}
              </summary>
              <Why view={view} signal={band.signal} trace={trace} />
            </details>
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
