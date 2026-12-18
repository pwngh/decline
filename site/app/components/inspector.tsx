import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState } from "react";
import { useFetcher } from "react-router";
import { label } from "../content/catalog.ts";
import { useCopy } from "./copy.tsx";
import { takeEarlyInput } from "../inspect/early.ts";
import { Editor, loadMarks } from "../inspect/editor.tsx";
import { initial, reduce, type Effect, type Event as InspectorEvent, type State } from "../inspect/machine.ts";
import { ReadNotice } from "../inspect/notice.tsx";
import { OPERATIONS } from "../inspect/operations.ts";
import { textStamp, unloaded } from "../inspect/outcome.ts";
import { chipsOf, type Trace } from "../inspect/provenance.tsx";
import { Receipt } from "../inspect/receipt.tsx";
import { reveal } from "../inspect/reveal.ts";
import { ToolLine } from "../inspect/toolline.tsx";
import type { Answer, DecisionView, Example, MatchesView } from "../inspect/types.ts";
import "../styles/inspector.css";

interface RouteFiles {
  module: string;
  clientActionModule?: string;
}

let warming: Promise<unknown> | undefined;

/**
 * Loads what reading a response needs: the library, the catalog, the reading code and the code of the
 * /inspect route. React Router fetches a route's code at its first submission and reloads the page if
 * that fails, which would lose what was pasted. Loaded here first, a failure leaves a message and a
 * retry instead. A failed load is forgotten, so the next try asks again. The box's line numbers load
 * with it, though reading does not wait for them.
 */
function warmUp() {
  void loadMarks().catch(() => {});
  const { __reactRouterManifest: manifest } = window as { __reactRouterManifest?: { routes: Record<string, RouteFiles | undefined> } };
  const route = manifest?.routes["routes/inspect"];
  const files = route ? [route.module, route.clientActionModule].filter((file) => file !== undefined) : [];
  warming ??= Promise.all([
    import("../browser/engine.ts").then(({ loadEngine }) => loadEngine()),
    import("../inspect/run.ts"),
    ...files.map((file) => import(/* @vite-ignore */ file)),
  ]).catch((error: unknown) => {
    warming = undefined;
    throw error;
  });
  return warming;
}

function scopeOf(view: DecisionView) {
  const { api, field, operation = "" } = view.call;
  if (view.found === "example") return "Example";
  if (view.found === "code") return `${api} / ${field}`;
  if (view.found === "detected") return `Detected · ${operation}`;
  if (view.found === "fields") return `Matched by its fields · ${operation}`;
  return operation;
}

/** The operation a decision was read with, named as the menu names it. */
function operationName({ call, provider }: DecisionView) {
  const value = `${call.processor} ${call.operation}`;
  return OPERATIONS.find((option) => option.value === value)?.label ?? `${provider.name} / ${call.operation}`;
}

const STOPS: Partial<Record<string, string>> = {
  stop: "Stop",
  stop_recurring: "Stop recurring",
  pause_customer_transfers: "Pause transfers",
};

function Matches({ view, picked, onPick }: { view: MatchesView; picked?: string; onPick: (id: string) => void }) {
  const [first] = view.matches;
  const sameCode = view.matches.every(({ code }) => code === first!.code);
  let intro = `${view.matches.length} fields could hold this value. Choose the one your response used.`;
  if (view.shared) intro = "Partial shared example. Catalog references only. Choose a field to see its decision.";
  else if (view.bare && sameCode) intro = `${first!.code} is a code in ${view.matches.length} fields. Choose the field your response used.`;
  else if (view.values !== undefined && view.values > 1) {
    // The response carries all of these fields, so choosing one is not choosing what it said.
    const providers = view.matches.length > view.values ? ", some under more than one provider" : "";
    const stop = view.matches.some(({ action }) => STOPS[action]) ? " Stops are listed first." : "";
    intro = `The library does not recognize this response. ${view.values} of its fields have catalog codes${providers}.${stop} Choose a field to see its decision.`;
  }
  return (
    <div className="matches">
      <p>{intro}</p>
      <ul>
        {view.matches.map((match) => {
          const stop = [STOPS[match.action], match.card === "retire" ? "Retire card" : undefined].filter(Boolean).join(" · ");
          return (
            <li key={match.id}>
              <button type="button" aria-pressed={picked === match.id} onClick={() => onPick(match.id)}>
                <strong>{match.provider}</strong>
                <span>{`${label(match.reason)} · ${match.code}`}</span>
                <code>{`${match.api} / ${match.field}`}</code>
                {stop && <b>{stop}</b>}
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

/** Where a line of the box starts: from the line numbers' copy of the text when it shows, else one row a line. */
function lineTop(node: HTMLTextAreaElement, line: number) {
  const row = node.parentElement?.querySelector(".editor-mirror")?.children[line - 1];
  return row instanceof HTMLElement ? row.offsetTop : (line - 1) * (parseFloat(getComputedStyle(node).lineHeight) || 24);
}

/** Keys that scroll the page when focus is not in a field. */
const SCROLL_KEYS = new Set(["ArrowDown", "ArrowUp", "PageDown", "PageUp", "Home", "End", " "]);

export interface InspectorProps {
  examples: Example[];
  /** Text to read as soon as the inspector opens, such as a response pasted into search. */
  initialText?: string;
  /** An old `#inspect=` link to read as soon as the inspector opens. */
  shared?: string;
  /** The receipt's torn edge and barcode, shown on the homepage only. */
  decorated?: boolean;
  /** The level of the receipt's outcome heading, which follows the headings around the inspector. */
  level?: 2 | 3;
  /** Offers code search for a word that matched no code. */
  onSearch?: (query: string, from: HTMLElement) => void;
}

/**
 * One box for a whole gateway response, part of one, or a bare code. Reading happens in this tab:
 * the box submits to routes/inspect.ts, whose clientAction runs the library over the loaded catalog.
 * What the box is doing lives in inspect/machine.ts; this component runs the effects it asks for.
 */
export function Inspector({ examples, initialText, shared, decorated = false, level = 3, onSearch }: InspectorProps) {
  const id = useId();
  const fetcher = useFetcher<Answer>();
  const [state, setState] = useState(() => initial(examples));
  // The state each event is reduced from, current even between an event and the render it causes.
  const current = useRef<State>(state);
  const box = useRef<HTMLTextAreaElement>(null);
  const menu = useRef<HTMLSelectElement>(null);
  const output = useRef<HTMLDivElement>(null);
  const timers = useRef<Partial<Record<"debounce" | "slow", ReturnType<typeof setTimeout>>>>({});
  // Scrolling and focus wait for the render that shows what they act on.
  const pending = useRef<Effect[]>([]);
  const handled = useRef<Answer>(undefined);
  const pressed = useRef(false);
  const offline = useRef<(() => void) | undefined>(undefined);
  // The control a jump into the box came from, which Esc in the box returns to.
  const returnTo = useRef<HTMLElement | null>(null);
  // Whether the person's text is taller than the box, and whether they let the box grow.
  const [overflow, setOverflow] = useState(false);
  const [expanded, setExpanded] = useState(false);
  // The signal a mouse is over, in the receipt or in the box, for the view it belongs to.
  const [hover, setHover] = useState<{ view: unknown; signal: number } | null>(null);
  // A paste or drop not yet followed by the person scrolling the box, so its result scrolls the box to it.
  const pasted = useRef(false);
  const [copy, copied] = useCopy();

  function dispatch(event: InspectorEvent) {
    const { state: next, effects } = reduce(current.current, event);
    current.current = next;
    setState(next);
    for (const effect of effects) run(effect);
  }

  function run(effect: Effect) {
    switch (effect.type) {
      case "submit": {
        const { ticket, fields } = effect;
        warmUp().then(
          () => {
            if (current.current.ticket === ticket) void fetcher.submit({ ...fields }, { method: "post", action: "/inspect" });
          },
          () => dispatch({ type: "result", ticket, view: unloaded() }),
        );
        return;
      }
      case "timer": {
        const { name, ms } = effect;
        clearTimeout(timers.current[name]);
        timers.current[name] = setTimeout(() => {
          timers.current[name] = undefined;
          dispatch({ type: name === "debounce" ? "debounced" : "slow" });
        }, ms);
        return;
      }
      case "cancel":
        clearTimeout(timers.current[effect.name]);
        timers.current[effect.name] = undefined;
        return;
      case "listen-online":
        if (offline.current) return;
        offline.current = () => {
          offline.current = undefined;
          dispatch({ type: "online" });
        };
        addEventListener("online", offline.current, { once: true });
        return;
      default:
        pending.current.push(effect);
    }
  }

  useLayoutEffect(() => {
    const effects = pending.current;
    if (!effects.length) return;
    pending.current = [];
    for (const effect of effects) {
      // A pointer held down is selecting or dragging, so the page does not move under it.
      if (effect.type === "reveal" && output.current && !pressed.current) reveal(output.current);
      if (effect.type !== "focus") continue;
      if (effect.to === "box") box.current?.focus();
      else {
        const target = { receipt: ".receipt", "first-match": ".matches button", "first-action": ".read-notice button" }[effect.to];
        output.current?.querySelector<HTMLElement>(target)?.focus({ preventScroll: true });
      }
    }
  });

  // Warm the catalog when the page is idle, so the first paste reads at once. Data savers wait. Where the
  // browser has no idle callback (WebKit), a timer stands in for it.
  useEffect(() => {
    const connection = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
    if (connection?.saveData) return;
    const warm = () => void warmUp().catch(() => {});
    if (typeof requestIdleCallback !== "function") {
      const timer = setTimeout(warm, 2000);
      return () => clearTimeout(timer);
    }
    const idle = requestIdleCallback(warm, { timeout: 10_000 });
    return () => cancelIdleCallback(idle);
  }, []);

  useEffect(
    () => () => {
      clearTimeout(timers.current.debounce);
      clearTimeout(timers.current.slow);
      if (offline.current) removeEventListener("online", offline.current);
    },
    [],
  );

  // Read what the inspector opened with, once. Text typed before the page's scripts ran comes first,
  // and is put back in the box before the browser paints the example over it.
  useLayoutEffect(() => {
    const early = takeEarlyInput();
    if (shared) dispatch({ type: "shared", link: shared });
    else if (early !== undefined) dispatch({ type: "early", text: early });
    else if (initialText?.trim()) dispatch({ type: "initial", text: initialText });
  }, []);

  // A page restored from the back-forward cache shows the first example, not what was pasted.
  useEffect(() => {
    const onHide = () => {
      setExpanded(false);
      dispatch({ type: "pagehide" });
    };
    addEventListener("pagehide", onHide);
    return () => removeEventListener("pagehide", onHide);
  }, []);

  // Someone who scrolls or holds a pointer down while a result loads is looking at something else, so the
  // result does not scroll into view when it arrives.
  useEffect(() => {
    const scrolled = (event: Event) => {
      if (event.target === box.current && event.type !== "keydown") pasted.current = false;
      if (!current.current.commit) return;
      if (event instanceof KeyboardEvent) {
        const field = event.target instanceof Element && event.target.closest("input, textarea, select, [contenteditable]");
        if (field || !SCROLL_KEYS.has(event.key)) return;
      }
      dispatch({ type: "user-scroll" });
    };
    const down = () => (pressed.current = true);
    const up = () => (pressed.current = false);
    const listeners = [
      ["wheel", scrolled],
      ["touchmove", scrolled],
      ["keydown", scrolled],
      ["pointerdown", down],
      ["pointerup", up],
      ["pointercancel", up],
    ] as const;
    for (const [type, listener] of listeners) addEventListener(type, listener, { capture: true, passive: true });
    return () => {
      for (const [type, listener] of listeners) removeEventListener(type, listener, { capture: true });
    };
  }, []);

  useEffect(() => {
    const data = fetcher.data;
    if (fetcher.state !== "idle" || !data || handled.current === data) return;
    handled.current = data;
    dispatch({ type: "result", ticket: data.ticket, view: data });
  }, [fetcher.state, fetcher.data]);

  /** Selects part of the box, with its line scrolled into view, and remembers where to return on Esc. */
  function select(start: number, end: number, line: number, from: HTMLElement) {
    const node = box.current;
    if (!node) return;
    node.focus({ preventScroll: true });
    node.setSelectionRange(start, end);
    node.scrollTop = Math.max(0, lineTop(node, line) - node.clientHeight / 3);
    node.scrollIntoView({ block: "nearest" });
    returnTo.current = from;
  }

  function goToLine(line: number, from: HTMLElement) {
    const lines = state.text.split("\n");
    const start = lines.slice(0, line - 1).reduce((sum, text) => sum + text.length + 1, 0);
    select(start, start + (lines[line - 1]?.length ?? 0), line, from);
  }

  const { phase, ui, view, list, status } = state;
  const busy = phase.name === "typing" || phase.name === "reading";
  const example = phase.name === "example" ? phase.index : null;
  // A pick keeps its list in view, marked, while its decision is read and after.
  const matches = list ?? (view?.kind === "matches" ? { view, picked: undefined } : null);
  // Expand is for the person's own text, once it is taller than the box.
  const expandable = example === null && (overflow || expanded);
  const decision = view?.kind === "decision" ? view : null;
  // After a detection the menu stays on Detect and names what it found, until new text or another choice.
  // Inspect reads the same text again, so the name stays while it does.
  const kept = phase.name === "settled" || (phase.name === "reading" && (phase.cause === "inspect" || phase.cause === "inspect-key"));
  const detected = kept && !ui.operation && decision?.found === "detected" ? operationName(decision) : "";
  const chips = useMemo(() => (decision ? chipsOf(decision) : []), [decision]);
  const typed = useMemo(() => textStamp(state.text), [state.text]);
  const edited = !!decision?.stamp && (decision.stamp.length !== typed.length || decision.stamp.hash !== typed.hash);
  const sourceOf = (signal: number) => decision?.sources?.find((found) => found.signal === signal);
  const activate = (signal: number | null) =>
    setHover((now) => (signal === null ? null : now?.view === view && now.signal === signal ? now : { view, signal }));
  const trace: Trace = {
    active: hover?.view === view ? hover.signal : null,
    edited,
    onShow(signal, from) {
      const source = sourceOf(signal);
      if (source && !edited) select(source.value.start, source.value.end, source.value.line, from);
      else box.current?.focus();
    },
    onCopy(signal) {
      const source = sourceOf(signal);
      if (source) void copy(source.path, "Path copied.");
    },
  };

  // Once a paste is read, the box shows the first line a decision came from, unless the person scrolled it.
  useLayoutEffect(() => {
    const node = box.current;
    if (pasted.current && decision?.sources?.length && !edited && node) {
      const first = Math.min(...decision.sources.map(({ value }) => value.line));
      node.scrollTop = Math.max(0, lineTop(node, first) - node.clientHeight / 3);
    }
    pasted.current = false;
  }, [view]);

  return (
    <div
      className={`inspector${decorated ? " decorated" : ""}`}
      // With a mouse, a field read in the receipt and its value in the box are marked together.
      onPointerOver={(event) => {
        if (event.pointerType !== "mouse") return;
        const signal = (event.target as Element).closest<HTMLElement>("[data-signal]")?.dataset.signal;
        activate(signal ? Number(signal) : null);
      }}
      onPointerLeave={() => activate(null)}
    >
      <form className="inspector-form" aria-label="Inspect a payment response">
        <div className="inspector-head">
          <label htmlFor={`${id}-text`}>Response, field or code</label>
          {detected && (
            <span id={`${id}-detected`} className="auto-pill">
              Auto-detected
            </span>
          )}
          <select
            ref={menu}
            className="script-only"
            aria-label="Provider and operation"
            aria-describedby={detected ? `${id}-detected` : undefined}
            value={ui.operation}
            onChange={(event) => dispatch({ type: "operation", value: event.target.value })}
          >
            <option value="">{detected ? `Detected: ${detected}` : "Detect the provider"}</option>
            {OPERATIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
        <Editor
          id={`${id}-text`}
          box={box}
          text={state.text}
          describedBy={`${id}-privacy`}
          expanded={expanded}
          selectOnFocus={example !== null}
          onText={(text, cause) => {
            pasted.current = cause === "paste" || cause === "drop";
            dispatch({ type: "input", text, cause });
          }}
          onFocus={() => void warmUp().catch(() => {})}
          onBlur={() => {
            returnTo.current = null;
          }}
          onInspectKey={() => dispatch({ type: "inspect", key: true })}
          onEscape={() => {
            if (!returnTo.current?.isConnected) return false;
            returnTo.current.focus();
            returnTo.current = null;
            return true;
          }}
          onOverflow={setOverflow}
          marks={decision && !edited ? { marks: chips, active: trace.active, onActive: activate } : undefined}
        />
        {(examples.length > 0 || expandable) && (
          <ToolLine
            examples={examples}
            example={example}
            onExample={(index) => {
              setExpanded(false);
              dispatch({ type: "example", index });
            }}
            box={`${id}-text`}
            expandable={expandable}
            expanded={expanded}
            onExpand={() => setExpanded(!expanded)}
          />
        )}
        <div className="inspector-foot">
          <span id={`${id}-privacy`} className="privacy">
            <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
              <path d="M4 7V5a4 4 0 0 1 8 0v2h1v8H3V7Zm2 0h4V5a2 2 0 0 0-4 0Z" fill="currentColor" />
            </svg>
            Stays in this tab · Runs locally in your browser
          </span>
          <button
            type="button"
            className="inspector-clear script-only"
            onClick={() => {
              setExpanded(false);
              dispatch({ type: "clear" });
            }}
          >
            Clear
          </button>
          {/* Not a submit button: before the page's scripts run, a click must not try to send the box. */}
          <button type="button" className="inspector-go script-only" onClick={() => dispatch({ type: "inspect", key: false })}>
            Inspect
          </button>
        </div>
      </form>
      <div className="inspector-output" ref={output} aria-busy={busy}>
        <p className={`inspector-status${status.quiet ? " is-quiet" : ""}`} role="status">
          {status.text}
        </p>
        {view?.kind === "invalid" && (
          <ReadNotice view={view} onClose={() => dispatch({ type: "close" })} onGoToLine={goToLine} />
        )}
        {view?.kind === "message" && view.search && onSearch && (
          <button type="button" className="inspector-search" onClick={(event) => onSearch(view.search!, event.currentTarget)}>
            {`Search codes and meanings for “${view.search}”`}
          </button>
        )}
        {view?.kind === "message" && view.retry && (
          <button
            type="button"
            className="inspector-search"
            onClick={() => {
              // The button goes away once the response is read, so focus moves first.
              box.current?.focus();
              dispatch({ type: "retry" });
            }}
          >
            Try again
          </button>
        )}
        {view?.kind === "choose" && (
          <ul className="operations">
            {view.operations.map((option) => (
              <li key={option.value}>
                <button
                  type="button"
                  onClick={() => {
                    // The list goes away with the decision, so focus moves to the menu that now names the choice.
                    menu.current?.focus();
                    dispatch({ type: "operation", value: option.value });
                  }}
                >
                  {option.label}
                </button>
              </li>
            ))}
          </ul>
        )}
        {matches && <Matches view={matches.view} picked={matches.picked} onPick={(pick) => dispatch({ type: "pick", id: pick })} />}
        {decision && <Receipt view={decision} scope={scopeOf(decision)} decorated={decorated} level={level} trace={trace} />}
        {copied}
      </div>
    </div>
  );
}
