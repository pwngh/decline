import { useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import { useFetcher } from "react-router";
import { label } from "../content/catalog.ts";
import { takeEarlyInput } from "../inspect/early.ts";
import { outcomeLine, Receipt } from "../inspect/receipt.tsx";
import { OPERATIONS } from "../inspect/operations.ts";
import type { DecisionView, Example, InspectorView, MatchesView, MessageView } from "../inspect/types.ts";
import "../styles/inspector.css";

interface RouteFiles {
  module: string;
  clientActionModule?: string;
}

let warming: Promise<unknown> | undefined;

/**
 * Loads what reading a response needs: the library, the catalog and the code of the /inspect route.
 * React Router fetches a route's code at its first submission and reloads the page if that fails,
 * which would lose what was pasted. Loaded here first, a failure leaves a message and a retry instead.
 * A failed load is forgotten, so the next try asks again.
 */
function warmUp() {
  const { __reactRouterManifest: manifest } = window as { __reactRouterManifest?: { routes: Record<string, RouteFiles | undefined> } };
  const route = manifest?.routes["routes/inspect"];
  const files = route ? [route.module, route.clientActionModule].filter((file) => file !== undefined) : [];
  warming ??= Promise.all([
    import("../browser/engine.ts").then(({ loadEngine }) => loadEngine()),
    ...files.map((file) => import(/* @vite-ignore */ file)),
  ]).catch((error: unknown) => {
    warming = undefined;
    throw error;
  });
  return warming;
}

const UNLOADED: MessageView = { kind: "message", text: "The catalog could not be loaded. Check your connection and try again.", retry: true };

function scopeOf(view: DecisionView) {
  const { api, field, operation = "" } = view.call;
  if (view.found === "code") return `${api} / ${field}`;
  if (view.found === "detected") return `Detected · ${operation}`;
  if (view.found === "fields") return `Matched by its fields · ${operation}`;
  return operation;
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
 */
export function Inspector({ examples, initialText, shared, decorated = false, level = 3, onSearch }: InspectorProps) {
  const id = useId();
  const fetcher = useFetcher<InspectorView>();
  const box = useRef<HTMLTextAreaElement>(null);
  const menu = useRef<HTMLSelectElement>(null);
  const output = useRef<HTMLDivElement>(null);
  const [example, setExample] = useState<number | null>(examples.length ? 0 : null);
  const [text, setText] = useState(initialText ?? examples[0]?.text ?? "");
  const [operation, setOperation] = useState(examples[0]?.operation ?? "");
  // An operation picked from the menu stays for new input. One an example set is detected again.
  const [chosen, setChosen] = useState(false);
  const [list, setList] = useState<{ view: MatchesView; picked?: string } | null>(null);
  // Typed text that has not been read yet. The last result stays, dimmed, until the new one arrives.
  const [stale, setStale] = useState(false);
  // A submission waits for the catalog and the inspector's code before it is sent.
  const [waiting, setWaiting] = useState(false);
  // They could not be loaded, so the box offers to try again.
  const [unloaded, setUnloaded] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  // Counts submissions, so a wait that ends after a newer submission or a reset is dropped.
  const round = useRef(0);
  // What the last submission sent, which Try again sends again.
  const last = useRef<Record<string, string>>(undefined);
  // A field was picked from a list, so its decision is brought into view when it arrives.
  const reveal = useRef(false);

  // Warm the catalog when the page is idle, so the first paste reads at once. Data savers wait.
  useEffect(() => {
    const connection = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
    if (connection?.saveData || typeof requestIdleCallback !== "function") return;
    const idle = requestIdleCallback(() => void warmUp().catch(() => {}), { timeout: 10_000 });
    return () => cancelIdleCallback(idle);
  }, []);

  useEffect(() => () => clearTimeout(timer.current), []);

  // Read what the inspector opened with, once. Text typed before the page's scripts ran comes first,
  // and is put back in the box before the browser paints the example over it.
  useLayoutEffect(() => {
    const early = takeEarlyInput();
    if (shared) submit({ shared });
    else if (early !== undefined) {
      setText(early);
      setOperation("");
      inspect(early, "");
    } else if (initialText?.trim()) inspect(initialText, "");
  }, []);

  // A page restored from the back-forward cache shows the first example, not what was pasted.
  useEffect(() => {
    function onHide() {
      stop();
      setChosen(false);
      setText(examples[0]?.text ?? "");
      setOperation(examples[0]?.operation ?? "");
      setExample(examples.length ? 0 : null);
    }
    addEventListener("pagehide", onHide);
    return () => removeEventListener("pagehide", onHide);
  }, [examples]);

  useEffect(() => {
    const data = fetcher.data;
    if (fetcher.state !== "idle" || !data) return;
    // A newer input waiting for its turn keeps the result marked as out of date.
    if (timer.current === undefined) setStale(false);
    if (data.kind === "matches") setList({ view: data });
  }, [fetcher.state, fetcher.data]);

  useEffect(() => {
    if (!reveal.current || fetcher.state !== "idle" || fetcher.data?.kind !== "decision") return;
    reveal.current = false;
    output.current?.querySelector(".receipt")?.scrollIntoView({ block: "nearest" });
  }, [fetcher.state, fetcher.data]);

  /** Drops what is waiting or being read, and the result it would replace. */
  function stop() {
    clearTimeout(timer.current);
    timer.current = undefined;
    round.current += 1;
    reveal.current = false;
    setStale(false);
    setWaiting(false);
    setUnloaded(false);
    setList(null);
    fetcher.reset();
  }

  function submit(fields: Record<string, string>) {
    clearTimeout(timer.current);
    timer.current = undefined;
    setExample(null);
    setUnloaded(false);
    setWaiting(true);
    last.current = fields;
    const current = (round.current += 1);
    warmUp().then(
      () => {
        if (current !== round.current) return;
        setWaiting(false);
        void fetcher.submit(fields, { method: "post", action: "/inspect" });
      },
      () => {
        if (current !== round.current) return;
        setWaiting(false);
        setStale(false);
        setUnloaded(true);
      },
    );
  }

  function inspect(nextText = text, nextOperation = operation, delay = 0) {
    if (!nextText.trim()) {
      stop();
      setExample(null);
      return;
    }
    clearTimeout(timer.current);
    setList(null);
    setStale(true);
    if (delay) {
      setExample(null);
      timer.current = setTimeout(() => {
        timer.current = undefined;
        submit({ text: nextText, operation: nextOperation });
      }, delay);
    } else {
      submit({ text: nextText, operation: nextOperation });
    }
  }

  function showExample(index: number) {
    stop();
    setExample(index);
    setText(examples[index]!.text);
    setOperation(examples[index]!.operation);
    setChosen(false);
  }

  const busy = waiting || fetcher.state !== "idle" || stale;
  let view: InspectorView | undefined = unloaded ? UNLOADED : fetcher.data;
  if (example !== null) view = examples[example]!.view;

  // The status reads out each new outcome. "Reading" shows only while the catalog loads, so typing
  // does not repeat it.
  let status = "";
  if (waiting) status = "Reading the response…";
  else if (example === null && view?.kind === "decision") status = outcomeLine(view);
  else if (view?.kind === "matches") status = `${view.matches.length} matching fields. Choose one.`;
  else if (view?.kind === "choose") status = "This response fits more than one operation.";
  else if (view?.kind === "message") status = view.text;

  return (
    <div className={`inspector${decorated ? " decorated" : ""}`}>
      <form className="inspector-form" aria-label="Inspect a payment response">
        <div className="inspector-head">
          <label htmlFor={`${id}-text`}>Response, field or code</label>
          <select
            ref={menu}
            className="script-only"
            aria-label="Provider and operation"
            value={operation}
            onChange={(event) => {
              setOperation(event.target.value);
              setChosen(event.target.value !== "");
              inspect(text, event.target.value);
            }}
          >
            <option value="">Detect the provider</option>
            {OPERATIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
        <textarea
          ref={box}
          id={`${id}-text`}
          rows={6}
          spellCheck={false}
          autoCapitalize="none"
          autoComplete="off"
          autoCorrect="off"
          aria-describedby={`${id}-privacy`}
          placeholder="Paste a gateway response, part of one, or a code such as 2001"
          value={text}
          onFocus={(event) => {
            void warmUp().catch(() => {});
            // An example is selected whole, so a paste replaces it.
            if (example !== null) event.target.select();
          }}
          onChange={(event) => {
            const next = chosen ? operation : "";
            setText(event.target.value);
            setOperation(next);
            inspect(event.target.value, next, 350);
          }}
          onKeyDown={(event) => {
            if ((event.ctrlKey || event.metaKey) && event.key === "Enter" && !event.nativeEvent.isComposing) {
              event.preventDefault();
              inspect();
            }
          }}
        />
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
              stop();
              setText("");
              setExample(null);
              box.current?.focus();
            }}
          >
            Clear
          </button>
          {/* Not a submit button: before the page's scripts run, a click must not try to send the box. */}
          <button type="button" className="inspector-go script-only" onClick={() => inspect()}>
            Inspect
          </button>
        </div>
      </form>
      {examples.length > 0 && (
        <div className="examples script-only" role="group" aria-label="Examples">
          <span aria-hidden="true">Examples</span>
          {examples.map((item, i) => (
            <button key={item.id} type="button" aria-pressed={example === i} onClick={() => showExample(i)}>
              {item.label}
            </button>
          ))}
        </div>
      )}
      {examples.length > 0 && <p className="no-script">Enable JavaScript to inspect another response.</p>}
      <div className="inspector-output" ref={output} aria-busy={busy}>
        <p className="inspector-status" role="status">
          {status}
        </p>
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
              if (last.current) submit(last.current);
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
                    setOperation(option.value);
                    setChosen(true);
                    inspect(text, option.value);
                  }}
                >
                  {option.label}
                </button>
              </li>
            ))}
          </ul>
        )}
        {list && (
          <Matches
            view={list.view}
            picked={list.picked}
            onPick={(pick) => {
              setList({ ...list, picked: pick });
              submit({ pick });
              reveal.current = true;
            }}
          />
        )}
        {view?.kind === "decision" && (
          <Receipt view={view} scope={example !== null ? "Example" : scopeOf(view)} decorated={decorated} level={level} />
        )}
      </div>
    </div>
  );
}
