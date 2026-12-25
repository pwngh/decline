import type { Matched, Source } from "@pwngh/decline";
import { useEffect, useId, useLayoutEffect, useRef, useState, useSyncExternalStore, type KeyboardEvent, type ReactNode } from "react";
import { ExternalLink } from "../components/external-link.tsx";
import { addedIn, label } from "../content/catalog.ts";
import { chooseLanguage, useLanguage } from "../language.ts";
import { to } from "../site.ts";
import { formatLink, linkNotice } from "./link.ts";
import {
  bandsOf,
  headline,
  item,
  linesOf,
  matchedLine,
  nextStep,
  plural,
  repairNotes,
  staffTextOf,
  versionNote,
  warns,
  type Line,
} from "./outcome.ts";
import { chipsOf, Provenance, type Trace } from "./provenance.tsx";
import { Stamp, Why } from "./stamp.tsx";
import { LANGUAGES, type Copy, type DecisionView, type Tab } from "./types.ts";

function Sources({ sources }: { sources: Source[] }) {
  return (
    <ul className="receipt-sources">
      {sources.map(({ url, quote, checkedAt }, i) => (
        <li key={i}>
          <q>{quote}</q> <ExternalLink href={url}>{new URL(url).hostname}</ExternalLink> · <time dateTime={checkedAt}>{checkedAt}</time>
        </li>
      ))}
    </ul>
  );
}

/** The sentence naming the release a signal's field arrived in, under a signal that is no band. */
function SignalVersion({ entry }: { entry: Matched }) {
  const version = addedIn(entry);
  return version ? <p className="signal-version">{versionNote(version)}</p> : null;
}

function Summary({ view, trace }: { view: DecisionView; trace: Trace }) {
  const { lines, primary } = linesOf(view);
  const mapped = lines.flatMap((line, signal) => (line.entry ? [{ ...line, entry: line.entry, signal }] : []));
  const main = mapped.find(({ entry }) => entry === primary);
  const decision = "primaryDecision" in view.result ? view.result.primaryDecision : undefined;
  const staffText = staffTextOf(view);
  const invalid = lines.filter((line) => line.invalid).length;
  const unknown = lines.length - mapped.length - invalid;

  const step = nextStep(primary);
  return (
    <>
      {primary && !warns(primary) && <p className="explanation">{staffText}</p>}
      {!primary && mapped.length > 0 && <p className="explanation">No primary outcome. Review each signal before acting.</p>}
      {!mapped.length && (
        <p className="explanation">
          {invalid && !unknown
            ? "Check the value's type and the rest of the response. This is not a retry decision."
            : "Check the operation and the exact codes. This is not a retry decision."}
        </p>
      )}
      {unknown > 0 && <p className="notice">{`${plural(unknown, "field has", "fields have")} no catalog entry for the value sent.`}</p>}
      {invalid > 0 && (
        <p className="notice">{`${plural(invalid, "field has a value", "fields have values")} the library does not accept.`}</p>
      )}
      {panels && <panels.NotInCatalog view={view} />}
      {step && (
        // Below a stop band the next step is plain text, not a second box.
        <div className={mapped.some(({ entry }) => warns(entry)) ? "next after-stop" : "next"}>
          <details className="next-why" onToggle={trace.onWhy}>
            <summary data-signal={main?.signal}>
              <strong>Next step</strong>
            </summary>
            {main && <Why view={view} signal={main.signal} trace={trace} />}
          </details>
          <p>{step}</p>
          {primary && !warns(primary) && <SignalVersion entry={primary} />}
        </div>
      )}
      {mapped
        .filter(({ entry }) => entry !== primary && !warns(entry))
        .map((line) => (
          <div key={`${line.field}${item(line)}`} className="signal" data-signal={line.signal}>
            <strong>{`${label(line.entry.reason)} · ${line.entry.code}${item(line)}`}</strong>
            <p>
              {primary?.cardStatus === "retire" && line.field === "error.advice_code"
                ? "The issuer advice is listed in the sources. Do not reuse the retired card."
                : line.entry.processorText}
            </p>
            <SignalVersion entry={line.entry} />
          </div>
        ))}
      {mapped.length > 0 && !mapped.some(({ entry }) => entry.baseAction === "stop" || entry.baseAction === "stop_recurring") && (
        <p className="caution">This result does not authorize a retry.</p>
      )}
      {trace.compare && (
        <button type="button" className="bridge script-only" onClick={trace.compare}>
          Compare side by side <span aria-hidden="true">↓</span>
        </button>
      )}
      {mapped.length > 0 && (
        // Each new result starts with its sources closed.
        <details key={matchedLine(view)} className="receipt-cited">
          <summary>Sources</summary>
          {cited(mapped, primary, decision).map(({ line: { entry, field, index }, sources }) => (
            <div key={`${field}${index ?? ""}`}>
              <code>{`${entry.api} / ${field} ${entry.code}${item({ field, index })}`}</code>
              <Sources sources={sources} />
            </div>
          ))}
        </details>
      )}
    </>
  );
}

/**
 * Every signal the Summary shows, the primary first, each with its sources. The primary decision can
 * also cite the context it used, such as an AVS result. Any of its sources no signal lists go with it.
 */
function cited(mapped: (Line & { entry: Matched })[], primary: Matched | undefined, decision: unknown) {
  const ordered = [...mapped.filter(({ entry }) => entry === primary), ...mapped.filter(({ entry }) => entry !== primary)];
  const groups = ordered.map((line) => ({ line, sources: line.entry.sources }));
  const listed = new Set(groups.flatMap(({ sources }) => sources.map(({ url, quote }) => `${url} ${quote}`)));
  const extra =
    decision && typeof decision === "object" && "sources" in decision
      ? (decision as { sources: Source[] }).sources.filter(({ url, quote }) => !listed.has(`${url} ${quote}`))
      : [];
  if (extra.length && groups[0]?.line.entry === primary) groups[0] = { ...groups[0]!, sources: [...groups[0]!.sources, ...extra] };
  return groups;
}

type Panels = typeof import("./panels.tsx");

let panels: Panels | undefined;
let loading: Promise<unknown> | undefined;
const listeners = new Set<() => void>();

/** Loads the JSON and Code tabs' contents once, with the reading code or when one of them opens. A failed load is forgotten. */
export function loadPanels() {
  loading ??= import("./panels.tsx").then(
    (module) => {
      panels = module;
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

// The Install section's languages. The Code tab follows its JavaScript, Python and PHP.
const INSTALL = [...LANGUAGES, "CLI", "MCP"] as const;

const TABS: Tab[] = ["Summary", "JSON", "Code"];

export interface ReceiptProps {
  view: DecisionView;
  scope: string;
  /** Draws the receipt as a printed ticket, with what this gives for the decision beside its scope. */
  decorated?: (view: DecisionView) => ReactNode;
  /** The outcome heading's level, which follows the headings around the inspector. */
  level?: 2 | 3;
  trace: Trace;
  onCopy: Copy;
  /** What goes under the ticket, such as a batch's events. */
  head?: ReactNode;
}

export function Receipt({ view, scope, decorated, level = 3, trace, onCopy, head }: ReceiptProps) {
  const id = useId();
  const { lines, primary } = linesOf(view);
  // A short code shows large beside the heading, unless it is one item of several.
  const main = primary && lines.find(({ entry }) => entry && entry.field === primary.field && entry.code === primary.code);
  const [tab, setTab] = useState(view.tab ?? "Summary");
  // The Code tab follows the language chosen anywhere on the site, and keeps it while Install shows CLI or MCP.
  const language = useLanguage(LANGUAGES);
  const install = useLanguage(INSTALL);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);
  // A Why panel can go without a toggle, with its tab or its result, so the open ones are reported after each render.
  useLayoutEffect(trace.onWhy);
  const Panels = useSyncExternalStore(subscribe, () => panels, () => undefined);
  // Whether the JSON and Code tabs could not be loaded, and how often one was pressed: each press tries again.
  const [failed, setFailed] = useState(false);
  const [presses, setPresses] = useState(0);
  useEffect(() => {
    if (tab === "Summary") return;
    loadPanels().then(() => setFailed(false), () => setFailed(true));
  }, [tab, presses]);

  /** The receipt's link, on the tab open now. */
  const link = () => view.share && formatLink(view.share, { tab, base: to("") }, location.origin);

  function onKey(event: KeyboardEvent) {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const next = TABS[(TABS.indexOf(tab) + step + TABS.length) % TABS.length]!;
    setTab(next);
    tabs.current[TABS.indexOf(next)]?.focus();
  }

  return (
    // Inspect moves focus here once the result shows, so the next Tab starts in the result.
    <section className={`receipt${decorated ? " decorated" : ""}`} aria-label="Decision" tabIndex={-1}>
      <div className="ticket">
        <strong>{view.provider.slug ? <a href={to(`providers/${view.provider.slug}/`)}>{view.provider.name}</a> : view.provider.name}</strong>
        <span>{scope}</span>
        {decorated?.(view)}
      </div>
      {head}
      <Stamp
        // Each new result starts with its bands cut and closed again.
        key={matchedLine(view)}
        view={view}
        heading={headline(view)}
        code={primary && { text: primary.code, short: primary.code.length < 6 && !main?.index }}
        level={level}
        bands={bandsOf(view)}
        compact={tab !== "Summary"}
        trace={trace}
      />
      <p className="matched">{matchedLine(view)}</p>
      {[view.via?.note, ...repairNotes(view.repairs), view.madeWith].map(
        (note) =>
          note && (
            <p key={note} className="receipt-note">
              {note}
            </p>
          ),
      )}
      {view.sources && <Provenance chips={chipsOf(view)} trace={trace} />}
      <div className="receipt-bar">
        <div className="receipt-tabs script-only" role="tablist" aria-label="Result" onKeyDown={onKey}>
          {TABS.map((name, i) => (
            <button
              key={name}
              ref={(node) => {
                tabs.current[i] = node;
              }}
              type="button"
              role="tab"
              id={`${id}-${name}`}
              aria-controls={`${id}-panel`}
              aria-selected={tab === name}
              tabIndex={tab === name ? 0 : -1}
              onClick={() => {
                setTab(name);
                setPresses(presses + 1);
              }}
            >
              {name}
            </button>
          ))}
        </div>
        <div className="receipt-actions script-only">
          {/* The link is written only now, from the codes the read kept, never from the box. */}
          <button
            type="button"
            disabled={!view.share}
            title={view.share ? undefined : "Nothing in this receipt has a catalog code to link to."}
            onClick={() => onCopy(link()!, linkNotice(view.share!))}
          >
            Copy link
          </button>
          <button
            type="button"
            title="Copy as Markdown or Slack note"
            onClick={() => void import("./run.ts").then(({ copyNote }) => copyNote(view, link(), onCopy), () => {})}
          >
            Copy note
          </button>
        </div>
      </div>
      <div className="receipt-panel" role="tabpanel" id={`${id}-panel`} aria-labelledby={`${id}-${tab}`}>
        {tab === "Summary" && <Summary view={view} trace={trace} />}
        {!Panels && failed && tab !== "Summary" && <p role="status">This tab could not be loaded. Check your connection, then press it again.</p>}
        {Panels && tab === "JSON" && <Panels.Json view={view} trace={trace} />}
        {Panels && tab === "Code" && (
          <Panels.CallCode view={view} language={language} waiting={install === "CLI" || install === "MCP"} onLanguage={chooseLanguage} />
        )}
      </div>
    </section>
  );
}
