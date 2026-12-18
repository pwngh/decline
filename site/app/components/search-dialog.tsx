import { useEffect, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { createPortal } from "react-dom";
import { label } from "../content/catalog.ts";
import { suggest } from "../search/palette.ts";
import {
  comparisonPath,
  isRisk,
  loadIndex,
  nextStep,
  pickLabel,
  search,
  summary,
  words,
  type LoadedIndex,
  type SearchRecord,
} from "../search/search.ts";
import { to } from "../site.ts";
import "../styles/search.css";
import { inspectTarget } from "./search.tsx";

export interface SearchRequest {
  query: string;
  /** Row ids already chosen for a comparison. */
  picks: string[];
  /** A response to read in the inspector instead of searching. */
  inspect?: string;
  /** An old `#inspect=` link, which names catalog rows. */
  shared?: string;
  /** A receipt's link, `receipt=1&…`, read in the inspector. */
  link?: string;
}

export interface SearchDialogProps {
  request: SearchRequest;
  onClose: (restoreFocus: boolean) => void;
  /** Whether `/` opens search in this tab. */
  slash: boolean;
  onSlash: (on: boolean) => void;
}

const PAGE = 30;
const SAMPLES = ["4", "2001", "R10", "do_not_honor"];
const EXAMPLE = "processor:stripe cardStatus:retire";

function rowUrl(record: SearchRecord) {
  return new URL(`${to(record.path)}#${record.anchor}`, location.href);
}

type InspectorComponent = (typeof import("./inspector.tsx"))["Inspector"];

let inspectorModule: Promise<InspectorComponent> | undefined;
let loadedInspector: InspectorComponent | undefined;

/** The inspector's code and styles, loaded the first time the dialog reads a response. */
function loadInspector() {
  if (!inspectorModule) {
    const loading = import("./inspector.tsx").then((module) => (loadedInspector = module.Inspector));
    // A failed load is forgotten so the next try asks again.
    loading.catch(() => {
      if (inspectorModule === loading) inspectorModule = undefined;
    });
    inspectorModule = loading;
  }
  return inspectorModule;
}

/** Pasted text that is a response rather than a search: JSON, XML, a form body or several lines. */
function isResponse(text: string) {
  return text.length > 128 || /[\n{}<]|&\w+=|^\s*"[\w.]+"\s*:/u.test(text);
}

/** Documentation whose title or terms hold every word of the query. */
function matchingGuides(index: LoadedIndex | undefined, query: string) {
  const plain = (text: string) => words(text.replace(/[^a-z0-9_ -]/gi, " "));
  const needle = plain(query);
  if (!index || needle.length < 3 || query.includes(":")) return [];
  return index.guides.filter(([title, , terms]) => ` ${plain(`${title} ${terms}`)} `.includes(` ${needle} `));
}

export default function SearchDialog({ request, onClose, slash, onSlash }: SearchDialogProps) {
  const dialog = useRef<HTMLDialogElement>(null);
  const input = useRef<HTMLInputElement>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const manualCopy = useRef<HTMLTextAreaElement>(null);
  const [query, setQuery] = useState(request.query);
  const [index, setIndex] = useState<LoadedIndex>();
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [selected, setSelected] = useState(0);
  // Counts requests to bring the selected result into view, which can repeat for the same result.
  const [reveals, setReveals] = useState(0);
  const [limit, setLimit] = useState(PAGE);
  const [picks, setPicks] = useState<SearchRecord[]>([]);
  const [filters, setFilters] = useState(false);
  const [feedback, setFeedback] = useState<{ text: string; manual?: string }>({ text: "" });
  // The inspector's starting text while the dialog reads a response instead of searching.
  const [pasted, setPasted] = useState(request.shared === undefined && request.link === undefined ? request.inspect : "");
  // An old `#inspect=` link or a receipt's link is read by the first inspector only, not again after Back to search.
  const [shared, setShared] = useState(request.shared);
  // A row to load in the dialog's inspector, on a page without the homepage's.
  const [load, setLoad] = useState<string>();
  const [link, setLink] = useState(() => (request.link === undefined ? undefined : { fragment: request.link }));
  const inspecting = pasted !== undefined;
  const [Inspector, setInspector] = useState(() => loadedInspector);
  const [inspectorFailed, setInspectorFailed] = useState(false);
  const [inspectorAttempt, setInspectorAttempt] = useState(0);
  const back = useRef<HTMLButtonElement>(null);
  const reveal = useRef(false);
  const copies = useRef(0);

  useLayoutEffect(() => {
    const node = dialog.current!;
    node.showModal();
    return () => {
      if (node.open) node.close();
    };
  }, []);

  useLayoutEffect(() => {
    // While the inspector's code loads, focus waits on Back to search, since the search box is gone.
    (inspecting ? (dialog.current!.querySelector("textarea") ?? back.current) : input.current)?.focus();
  }, [inspecting, Inspector]);

  useEffect(() => {
    if (!inspecting || Inspector) return;
    let live = true;
    setInspectorFailed(false);
    loadInspector().then(
      (component) => live && setInspector(() => component),
      () => live && setInspectorFailed(true),
    );
    return () => {
      live = false;
    };
  }, [inspecting, Inspector, inspectorAttempt]);

  useEffect(() => {
    let live = true;
    setFailed(false);
    loadIndex().then(
      (loaded) => {
        if (!live) return;
        // Codes picked on another page come back as far as this catalog still lists them.
        const byId = new Map(loaded.records.map((record) => [record.anchor, record]));
        setPicks((current) =>
          current.length
            ? current
            : request.picks.flatMap((id) => byId.get(id) ?? []).filter((record, i, all) => all.indexOf(record) === i).slice(0, 3),
        );
        setIndex(loaded);
      },
      () => live && setFailed(true),
    );
    return () => {
      live = false;
    };
  }, [attempt, request.picks]);

  const trimmed = query.trim();
  const results = useMemo(() => (index && trimmed ? search(index.records, trimmed) : undefined), [index, trimmed]);
  const guides = useMemo(() => matchingGuides(index, trimmed), [index, trimmed]);
  const matches = results?.matches ?? [];
  const current = matches[selected];
  // The homepage's inspector takes a row or an operation from search. Elsewhere the dialog reads it.
  const target = inspectTarget();
  const suggestions = useMemo(
    () => (index ? suggest(index.records, trimmed, target?.operations ?? [], matches.length) : []),
    [index, trimmed, target, matches.length],
  );

  useEffect(() => {
    if (!reveal.current) return;
    reveal.current = false;
    document.getElementById(`search-result-${selected}`)?.scrollIntoView({ block: "nearest" });
  }, [selected, limit, reveals]);

  useEffect(() => {
    if (feedback.manual === undefined) return;
    manualCopy.current?.focus();
    manualCopy.current?.select();
  }, [feedback]);

  function say(text: string) {
    copies.current++;
    setFeedback({ text });
  }

  function close() {
    dialog.current?.close();
    onClose(true);
  }

  function changeQuery(value: string) {
    setQuery(value);
    setSelected(0);
    setLimit(PAGE);
    setFilters(false);
    say("");
    if (scroller.current) scroller.current.scrollTop = 0;
  }

  function choose(position: number, scroll = false) {
    reveal.current = scroll;
    if (scroll) setReveals((count) => count + 1);
    setSelected(position);
    say("");
  }

  function move(step: number) {
    const next = Math.max(0, Math.min(matches.length - 1, selected + step));
    if (next >= limit) setLimit(limit + PAGE);
    choose(next, true);
  }

  function showMore() {
    const next = Math.min(limit, matches.length - 1);
    setLimit(limit + PAGE);
    choose(next, true);
    input.current!.focus({ preventScroll: true });
  }

  function applyQuery(value: string) {
    changeQuery(value);
    input.current!.focus();
  }

  function openRow() {
    if (!current) return;
    const url = rowUrl(current);
    dialog.current?.close();
    onClose(false);
    // The provider page shows a row its filter has hidden. A link to the open row fires no hashchange.
    if (url.href === location.href) document.dispatchEvent(new Event("reveal-row"));
    location.assign(url);
  }

  /** Reads the selected row: in the homepage's inspector, or in this dialog on other pages. The address stays. */
  function inspectRow() {
    if (!current) return;
    if (!target) {
      setLoad(current.anchor);
      setPasted("");
      return;
    }
    close();
    target.load(current.anchor, "palette");
  }

  /** Sets the homepage's menu to an operation, ready for a paste. */
  function readAs(operation: string) {
    close();
    target?.setOperation(operation);
    target?.focus();
  }

  async function copy(text: string, done: string) {
    const sequence = ++copies.current;
    try {
      await navigator.clipboard.writeText(text);
      if (sequence === copies.current) setFeedback({ text: done });
    } catch {
      if (sequence === copies.current) {
        setFeedback({ text: "Clipboard unavailable. Select the text to copy it.", manual: text });
      }
    }
  }

  function copySummary() {
    if (current) void copy(summary(current, rowUrl(current).href), "Ticket summary copied.");
  }

  function copyLink() {
    if (!results?.share) return;
    const url = new URL(to(""), location.href);
    url.searchParams.set("q", results.share);
    void copy(url.href, "Search link copied.");
  }

  function addPick() {
    if (!current || picks.includes(current) || picks.length === 3) return;
    setPicks([...picks, current]);
    input.current!.focus();
    input.current!.select();
    say(`${current.display} ${current.code} added to comparison.`);
  }

  function removePick(record: SearchRecord) {
    setPicks(picks.filter((pick) => pick !== record));
    say(`${record.display} ${record.code} removed from comparison.`);
    input.current!.focus();
  }

  function backToSearch(nextQuery?: string) {
    setPasted(undefined);
    setShared(undefined);
    setLoad(undefined);
    setLink(undefined);
    if (nextQuery !== undefined) changeQuery(nextQuery.slice(0, 256));
  }

  function onDialogKey(event: KeyboardEvent<HTMLDialogElement>) {
    if (event.nativeEvent.isComposing) return;
    if (event.key === "Escape") {
      event.preventDefault();
      close();
    } else if (!inspecting && (event.metaKey || event.ctrlKey) && event.key === "Enter") {
      event.preventDefault();
      copySummary();
    }
  }

  function onInputKey(event: KeyboardEvent<HTMLInputElement>) {
    if (event.nativeEvent.isComposing || event.metaKey || event.ctrlKey) return;
    if (event.key === "Enter") {
      event.preventDefault();
      if (event.shiftKey) inspectRow();
      else openRow();
    } else if (matches.length && (event.key === "ArrowDown" || event.key === "ArrowUp")) {
      event.preventDefault();
      move(event.key === "ArrowDown" ? 1 : -1);
    }
  }

  let count: string;
  if (!index) count = failed ? "The search index could not be loaded." : "Loading codes…";
  else if (!trimmed) count = "Enter a code or meaning to search the catalog.";
  else if (matches.length) count = `${matches.length} result${matches.length === 1 ? "" : "s"}`;
  else count = "No matching codes.";

  return createPortal(
    <dialog
      ref={dialog}
      className="search-dialog"
      aria-labelledby="search-title"
      onKeyDown={onDialogKey}
      onCancel={(event) => {
        event.preventDefault();
        close();
      }}
      onClose={(event) => {
        // In development React opens the dialog twice. The first close event arrives after the second open.
        if (!event.currentTarget.open) onClose(false);
      }}
    >
      {inspecting ? (
        <div className="search-layout search-inspect">
          <div className="search-heading">
            <h2 id="search-title">Inspect a response</h2>
            <div className="search-tools">
              <button type="button" ref={back} onClick={() => backToSearch()}>
                Back to search
              </button>
              <button type="button" className="search-close" aria-label="Close search" onClick={close}>
                ×
              </button>
            </div>
          </div>
          {Inspector ? (
            <Inspector examples={[]} initialText={pasted} shared={shared} load={load} link={link} onSearch={backToSearch} />
          ) : (
            <div className="search-meta">
              <span className="search-count" role="status">
                {inspectorFailed ? "The inspector could not be loaded." : "Loading the inspector…"}
              </span>
              {inspectorFailed && (
                <button
                  type="button"
                  onClick={() => {
                    // The button goes away while the inspector loads, so focus moves first.
                    back.current!.focus();
                    setInspectorAttempt(inspectorAttempt + 1);
                  }}
                >
                  Try again
                </button>
              )}
            </div>
          )}
        </div>
      ) : (
      <div className="search-layout">
        <div className="search-heading">
          <h2 id="search-title">Search codes</h2>
          <div className="search-tools">
            <button type="button" onClick={() => setPasted("")}>
              Paste response
            </button>
            <button type="button" className="search-close" aria-label="Close search" onClick={close}>
              ×
            </button>
          </div>
        </div>
        <div className="search-input">
          <svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" strokeWidth="1.7" aria-hidden="true">
            <circle cx="8" cy="8" r="6" />
            <path d="m13 13 5 5" />
          </svg>
          <input
            ref={input}
            type="search"
            role="combobox"
            aria-label="Code or meaning"
            aria-controls="code-results"
            aria-autocomplete="list"
            aria-expanded={matches.length > 0}
            aria-activedescendant={current ? `search-result-${selected}` : undefined}
            autoComplete="off"
            autoCapitalize="none"
            spellCheck={false}
            maxLength={256}
            placeholder="Code or meaning"
            value={query}
            onChange={(event) => changeQuery(event.target.value)}
            onKeyDown={onInputKey}
            onPaste={(event) => {
              const text = event.clipboardData.getData("text");
              if (!isResponse(text)) return;
              event.preventDefault();
              setPasted(text);
            }}
          />
          <button
            type="button"
            className="search-filters"
            aria-expanded={filters}
            aria-controls="search-help"
            onClick={() => setFilters(!filters)}
          >
            Filters
          </button>
        </div>
        <div id="search-help" hidden={!filters}>
          <p>
            Combine a code or phrase with <code>processor:</code>, <code>api:</code>, <code>field:</code>,{" "}
            <code>reason:</code>, <code>baseAction:</code>, <code>cardStatus:</code>, <code>audience:</code> or{" "}
            <code>errorKind:</code>
          </p>
          <button type="button" className="search-example" onClick={() => applyQuery(EXAMPLE)}>
            {EXAMPLE}
          </button>
        </div>
        <div className="search-meta">
          <span className="search-count" role="status">
            {count}
          </span>
          {trimmed && (
            <button type="button" disabled={!results?.share} onClick={copyLink}>
              Copy search link
            </button>
          )}
        </div>
        {suggestions.length > 0 && (
          <div className="search-suggestions" role="group" aria-label="Suggestions">
            {suggestions.map(({ kind, label: text, query: next, operation }) => (
              <button key={text} type="button" onClick={() => (operation ? readAs(operation) : applyQuery(next!))}>
                {text}
                {kind === "read-as" && <span aria-hidden="true"> ↑</span>}
              </button>
            ))}
          </div>
        )}
        {index && !trimmed && (
          <div className="search-samples">
            {SAMPLES.map((sample) => (
              <button key={sample} type="button" className="search-example" onClick={() => applyQuery(sample)}>
                {sample}
              </button>
            ))}
          </div>
        )}
        {results?.warning && (
          <p className="search-warning" role="status">
            {results.warning}
          </p>
        )}
        <div className="search-scroll" ref={scroller}>
          {guides.length > 0 && (
            <ul className="search-guides" aria-label="Matching documentation">
              {guides.map(([title, path]) => (
                <li key={path}>
                  <a href={to(path)} onClick={close}>
                    {title}
                  </a>
                </li>
              ))}
            </ul>
          )}
          <ul id="code-results" role="listbox" aria-label="Matching codes">
            {matches.slice(0, limit).map((record, i) => (
              <li
                key={record.anchor}
                id={`search-result-${i}`}
                role="option"
                aria-selected={i === selected}
                aria-posinset={i + 1}
                aria-setsize={matches.length}
                className={isRisk(record) ? "search-risk" : undefined}
                onClick={() => {
                  choose(i, true);
                  input.current!.focus({ preventScroll: true });
                }}
              >
                <span className="search-scope">
                  {record.display}
                  <code className="search-field">{`${record.api} / ${record.field}`}</code>
                  <code className="search-code">{record.code}</code>
                </span>
                <span className="search-action" title={`${record.reason} · Next step: ${record.action}`}>
                  {label(record.reason)}
                  <span className="search-step">{` → ${nextStep(record)}`}</span>
                </span>
                <span className="search-meaning">{record.meaning}</span>
              </li>
            ))}
          </ul>
          {limit < matches.length && (
            <button type="button" onClick={showMore}>
              Show more results
            </button>
          )}
          {failed && (
            <button
              type="button"
              onClick={() => {
                input.current!.focus();
                setAttempt(attempt + 1);
              }}
            >
              Retry loading codes
            </button>
          )}
        </div>
        {matches.length > 0 && (
          <div className="search-actions">
            <button type="button" className="search-open" disabled={!current} onClick={openRow}>
              Open row
            </button>
            <button type="button" className="search-load" disabled={!current} aria-keyshortcuts="Shift+Enter" onClick={inspectRow}>
              Inspect
              {target && <span aria-hidden="true"> ↑</span>}
            </button>
            <button
              type="button"
              className="search-summary"
              disabled={!current}
              title="Ctrl or Cmd + Enter"
              aria-keyshortcuts="Control+Enter Meta+Enter"
              onClick={copySummary}
            >
              Copy summary
            </button>
            <button
              type="button"
              className="search-add"
              disabled={!current || picks.length === 3 || picks.includes(current)}
              onClick={addPick}
            >
              <span aria-hidden="true">+ </span>Compare
            </button>
          </div>
        )}
        {picks.length > 0 && (
          <div className="compare-picks">
            <div role="group" aria-label="Selected for comparison">
              {picks.map((record) => {
                const { short, full } = pickLabel(record, picks);
                return (
                  <button
                    key={record.anchor}
                    type="button"
                    className="compare-chip"
                    title={full}
                    aria-label={`Remove ${short}`}
                    onClick={() => removePick(record)}
                  >
                    {`${short} ×`}
                  </button>
                );
              })}
            </div>
            <button
              type="button"
              className="search-compare"
              disabled={picks.length < 2}
              onClick={() => location.assign(comparisonPath(picks.map(({ anchor }) => anchor)))}
            >
              {`Compare ${picks.length} code${picks.length === 1 ? "" : "s"}`}
            </button>
          </div>
        )}
        <div className="search-note">
          <span className="search-feedback" role="status">
            {feedback.text}
            {feedback.manual !== undefined && (
              <textarea ref={manualCopy} readOnly rows={2} aria-label="Text to copy" value={feedback.manual} />
            )}
          </span>
          <span className="search-tip">
            {trimmed ? "Search runs in this tab." : "Use + Compare to select two or three codes."}
          </span>
          <p className="search-keys">
            <span aria-hidden="true">{`↵ Open · ⇧↵ Inspect · ${/Mac|iP/.test(navigator.platform) ? "⌘↵" : "Ctrl+↵"} Copy summary · Esc Close`}</span>
            <button type="button" onClick={() => onSlash(!slash)}>
              {slash ? "Turn off /" : "Turn on /"}
            </button>
          </p>
        </div>
      </div>
      )}
    </dialog>,
    document.body,
  );
}
