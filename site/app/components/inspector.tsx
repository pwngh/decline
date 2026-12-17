import { useEffect, useId, useRef, useState, type FormEvent } from "react";
import { useFetcher } from "react-router";
import { label } from "../content/catalog.ts";
import { Receipt } from "../inspect/receipt.tsx";
import { OPERATIONS } from "../inspect/operations.ts";
import { MAX_INPUT } from "../inspect/limits.ts";
import type { DecisionView, Example, InspectorView, MatchesView } from "../inspect/types.ts";
import "../styles/inspector.css";

/** Starts loading the catalog and the library before the first inspection needs them. */
function warmUp() {
  void import("../browser/engine.ts").then(({ loadEngine }) => loadEngine()).catch(() => {});
}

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
  /** Offers code search for a word that matched no code. */
  onSearch?: (query: string) => void;
}

/**
 * One box for a whole gateway response, part of one, or a bare code. Reading happens in this tab:
 * the form posts to routes/inspect.ts, whose clientAction runs the library over the loaded catalog.
 */
export function Inspector({ examples, initialText, shared, decorated = false, onSearch }: InspectorProps) {
  const id = useId();
  const fetcher = useFetcher<InspectorView>();
  const box = useRef<HTMLTextAreaElement>(null);
  const [example, setExample] = useState<number | null>(examples.length ? 0 : null);
  const [text, setText] = useState(initialText ?? examples[0]?.text ?? "");
  const [operation, setOperation] = useState(examples[0]?.operation ?? "");
  // An operation picked from the menu stays for new input. One an example set is detected again.
  const [chosen, setChosen] = useState(false);
  const [list, setList] = useState<{ view: MatchesView; picked?: string } | null>(null);
  // Typed text that has not been read yet. The last result stays, dimmed, until the new one arrives.
  const [stale, setStale] = useState(false);
  // The box was emptied, so the last result no longer belongs to anything in it.
  const [cleared, setCleared] = useState(false);
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);

  // Warm the catalog when the page is idle, so the first paste reads at once. Data savers wait.
  useEffect(() => {
    const connection = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
    if (connection?.saveData || typeof requestIdleCallback !== "function") return;
    const idle = requestIdleCallback(warmUp, { timeout: 10_000 });
    return () => cancelIdleCallback(idle);
  }, []);

  useEffect(() => () => clearTimeout(timer.current), []);

  useEffect(() => {
    // Read what the inspector opened with, once.
    if (shared) submit({ shared });
    else if (initialText?.trim()) inspect(initialText, "");
  }, []);

  // A page restored from the back-forward cache shows the first example, not what was pasted.
  useEffect(() => {
    function onHide() {
      clearTimeout(timer.current);
      timer.current = undefined;
      setStale(false);
      setChosen(false);
      setText(examples[0]?.text ?? "");
      setOperation(examples[0]?.operation ?? "");
      setExample(examples.length ? 0 : null);
      setList(null);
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

  function submit(fields: Record<string, string>) {
    clearTimeout(timer.current);
    timer.current = undefined;
    setExample(null);
    setCleared(false);
    void fetcher.submit(fields, { method: "post", action: "/inspect" });
  }

  function inspect(nextText = text, nextOperation = operation, delay = 0) {
    clearTimeout(timer.current);
    setList(null);
    if (!nextText.trim()) {
      setExample(null);
      setStale(false);
      setCleared(true);
      return;
    }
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
    clearTimeout(timer.current);
    timer.current = undefined;
    setStale(false);
    setExample(index);
    setText(examples[index]!.text);
    setOperation(examples[index]!.operation);
    setChosen(false);
    setList(null);
  }

  function onSubmit(event: FormEvent) {
    event.preventDefault();
    inspect();
  }

  const busy = fetcher.state !== "idle" || stale;
  let view: InspectorView | undefined = cleared ? undefined : fetcher.data;
  if (example !== null) view = examples[example]!.view;

  let status = "";
  if (view?.kind === "message") status = view.text;
  else if (view?.kind === "choose") status = "This response fits more than one operation.";
  else if (busy) status = "Reading the response…";

  return (
    <div className={`inspector${decorated ? " decorated" : ""}`}>
      <form className="inspector-form" method="post" onSubmit={onSubmit} aria-label="Inspect a payment response">
        <div className="inspector-head">
          <label htmlFor={`${id}-text`}>Response, field or code</label>
          <select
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
          name="text"
          rows={6}
          maxLength={MAX_INPUT}
          spellCheck={false}
          autoCapitalize="none"
          autoComplete="off"
          autoCorrect="off"
          aria-describedby={`${id}-privacy`}
          placeholder="Paste a gateway response, part of one, or a code such as 2001"
          value={text}
          onFocus={(event) => {
            warmUp();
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
            className="inspector-clear"
            onClick={() => {
              clearTimeout(timer.current);
              timer.current = undefined;
              setText("");
              setExample(null);
              setList(null);
              setStale(false);
              setCleared(true);
              box.current?.focus();
            }}
          >
            Clear
          </button>
          <button type="submit" className="inspector-go">
            Inspect
          </button>
        </div>
      </form>
      {examples.length > 0 && (
        <div className="examples" role="group" aria-label="Examples">
          <span aria-hidden="true">Examples</span>
          {examples.map((item, i) => (
            <button key={item.id} type="button" aria-pressed={example === i} onClick={() => showExample(i)}>
              {item.label}
            </button>
          ))}
        </div>
      )}
      <div className="inspector-output" aria-busy={busy}>
        <p className="inspector-status" role="status">
          {status}
        </p>
        {view?.kind === "message" && view.search && onSearch && (
          <button type="button" className="inspector-search" onClick={() => onSearch(view.search!)}>
            {`Search codes and meanings for “${view.search}”`}
          </button>
        )}
        {view?.kind === "message" && view.retry && (
          <button type="button" className="inspector-search" onClick={() => inspect()}>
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
            }}
          />
        )}
        {view?.kind === "decision" && (
          <Receipt view={view} scope={example !== null ? "Example" : scopeOf(view)} decorated={decorated} />
        )}
      </div>
    </div>
  );
}
