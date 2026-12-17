import type { Matched, Source } from "@pwngh/decline";
import { useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { Code } from "../components/code.tsx";
import { ExternalLink } from "../components/external-link.tsx";
import { label } from "../content/catalog.ts";
import { ACTIONS } from "../content/meanings.ts";
import { to } from "../site.ts";
import { callCode, highlightCode } from "./code.ts";
import { LANGUAGES, type DecisionView, type Language } from "./types.ts";

interface Line {
  field: string;
  index?: number;
  /** The catalog entry, when the code has one. */
  entry?: Matched;
}

/** The signals behind a decision, whether it came from a whole response or from one field. */
function linesOf({ result }: DecisionView): { lines: Line[]; primary?: Matched } {
  if ("report" in result) {
    const lines = result.report.signals.map(({ field, index, result: found }) => ({
      field,
      index,
      entry: "sources" in found ? found : undefined,
    }));
    return { lines, primary: result.report.primary ?? undefined };
  }
  if (!("action" in result)) return { lines: [] };
  const { action, staffText, ...rest } = result;
  const entry = { ...rest, baseAction: action, processorText: staffText, rules: [] } as Matched;
  return { lines: [{ field: result.field, entry }], primary: entry };
}

const STOPS = ["stop", "stop_recurring", "pause_customer_transfers"];
const blocks = (entry: Matched) => STOPS.includes(entry.baseAction);
const warns = (entry: Matched) => blocks(entry) || entry.cardStatus === "retire";
const item = ({ index }: Line) => (index === undefined ? "" : ` · Item ${index + 1}`);

/** One line naming what was read, such as `Braintree · matched processorResponseCode 2001`. */
export function matchedLine(view: DecisionView) {
  const { lines } = linesOf(view);
  const mapped = lines.filter((line) => line.entry);
  const unmapped = lines.length - mapped.length;
  let text = `${view.provider.name} · `;
  text += mapped.length ? `matched ${mapped.map((line) => `${line.field} ${line.entry!.code}${item(line)}`).join(", ")}` : "no field matched";
  if (unmapped) text += ` · ${unmapped} field${unmapped === 1 ? "" : "s"} without a catalog entry`;
  return text;
}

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

function Summary({ view }: { view: DecisionView }) {
  const { lines, primary } = linesOf(view);
  const mapped = lines.filter((line): line is Line & { entry: Matched } => Boolean(line.entry));
  const main = primary && mapped.find(({ entry }) => entry.field === primary.field && entry.code === primary.code);
  const decision = "primaryDecision" in view.result ? view.result.primaryDecision : undefined;
  const staffText = decision && "staffText" in decision ? decision.staffText : primary?.processorText;
  const unmapped = lines.length - mapped.length;
  const cited = mapped.filter(({ entry }) => entry === primary || warns(entry));

  let step: ReactNode;
  if (primary && !blocks(primary)) {
    step = ACTIONS[primary.baseAction];
    if (primary.cardStatus === "reverify" && primary.baseAction !== "reverify_card") step += ` ${ACTIONS.reverify_card}`;
  }
  return (
    <>
      <div className="outcome">
        <h3>{primary ? label(primary.reason) : mapped.length ? "Outcome unresolved" : "No catalog match"}</h3>
        {primary && <code className={primary.code.length < 6 && !main?.index ? "short" : undefined}>{primary.code}</code>}
      </div>
      {primary && !warns(primary) && <p className="explanation">{staffText}</p>}
      {!primary && mapped.length > 0 && <p className="explanation">No primary outcome. Review each signal before acting.</p>}
      {!mapped.length && <p className="explanation">Check the operation and the exact codes. This is not a retry decision.</p>}
      {mapped.filter(({ entry }) => warns(entry)).map((line) => (
        <div key={`${line.field}${item(line)}`} className="alert">
          <b>{`${(blocks(line.entry) ? line.entry.baseAction : "retire card").toUpperCase()} · ${line.entry.code}${item(line)}`}</b>
          <p>
            {line.entry === primary ? staffText : line.entry.processorText}
            {blocks(line.entry) && line.entry.cardStatus === "retire" && " Retire the card."}
          </p>
        </div>
      ))}
      {unmapped > 0 && (
        <p className="notice">{`${unmapped} field${unmapped === 1 ? " has" : "s have"} no catalog entry for the value sent.`}</p>
      )}
      {step && (
        <div className="next">
          <strong>Next step</strong>
          <p>{step}</p>
        </div>
      )}
      {mapped
        .filter(({ entry }) => entry !== primary && !warns(entry))
        .map((line) => (
          <div key={`${line.field}${item(line)}`} className="signal">
            <strong>{`${label(line.entry.reason)} · ${line.entry.code}${item(line)}`}</strong>
            <p>
              {primary?.cardStatus === "retire" && line.field === "error.advice_code"
                ? "The issuer advice is listed in the sources. Do not reuse the retired card."
                : line.entry.processorText}
            </p>
          </div>
        ))}
      {mapped.length > 0 && !mapped.some(({ entry }) => entry.baseAction === "stop" || entry.baseAction === "stop_recurring") && (
        <p className="caution">This result does not authorize a retry.</p>
      )}
      {cited.length > 0 && (
        <details className="receipt-cited">
          <summary>Sources</summary>
          {cited.map(({ entry, field, index }) => (
            <div key={`${field}${index ?? ""}`}>
              <code>{`${entry.api} / ${field} ${entry.code}`}</code>
              <Sources sources={entry.sources} />
            </div>
          ))}
        </details>
      )}
    </>
  );
}

function Json({ view }: { view: DecisionView }) {
  const json = JSON.stringify(view.result, null, 2);
  return <Code label="decide() result" html={highlightCode(json, "JSON")} />;
}

function CallCode({ view, language, onLanguage }: { view: DecisionView; language: Language; onLanguage: (next: Language) => void }) {
  const response = "report" in view.result;
  return (
    <>
      <div className="receipt-languages" role="group" aria-label="Language">
        {LANGUAGES.map((name) => (
          <button key={name} type="button" aria-pressed={name === language} onClick={() => onLanguage(name)}>
            {name}
          </button>
        ))}
      </div>
      <Code label={language} html={highlightCode(callCode(language, view.call, response), language)} />
      <p className="receipt-warning">
        {response
          ? "Read stops as well as primaryDecision. A stop applies even when the primary outcome is unresolved, and an empty list never authorizes a retry."
          : "One field can miss a stop that another field of the same response carries. When you have the whole response, pass it as response instead."}
      </p>
    </>
  );
}

const TABS = ["Summary", "JSON", "Code"] as const;
type Tab = (typeof TABS)[number];

/** The language last chosen in a Code tab, kept for the next result. */
let chosenLanguage: Language = "JavaScript";

export function Receipt({ view, scope, decorated = false }: { view: DecisionView; scope: string; decorated?: boolean }) {
  const id = useId();
  const [tab, setTab] = useState<Tab>("Summary");
  const [language, setLanguage] = useState(chosenLanguage);
  const tabs = useRef<(HTMLButtonElement | null)[]>([]);

  function onKey(event: KeyboardEvent) {
    const step = { ArrowRight: 1, ArrowLeft: -1 }[event.key];
    if (!step) return;
    event.preventDefault();
    const next = TABS[(TABS.indexOf(tab) + step + TABS.length) % TABS.length]!;
    setTab(next);
    tabs.current[TABS.indexOf(next)]?.focus();
  }

  return (
    <section className={`receipt${decorated ? " decorated" : ""}`} aria-label="Decision">
      <div className="ticket">
        <strong>{view.provider.slug ? <a href={to(`providers/${view.provider.slug}/`)}>{view.provider.name}</a> : view.provider.name}</strong>
        <span>{scope}</span>
      </div>
      <p className="matched">{matchedLine(view)}</p>
      <div className="receipt-tabs" role="tablist" aria-label="Result" onKeyDown={onKey}>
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
            onClick={() => setTab(name)}
          >
            {name}
          </button>
        ))}
      </div>
      <div className="receipt-panel" role="tabpanel" id={`${id}-panel`} aria-labelledby={`${id}-${tab}`}>
        {tab === "Summary" && <Summary view={view} />}
        {tab === "JSON" && <Json view={view} />}
        {tab === "Code" && (
          <CallCode
            view={view}
            language={language}
            onLanguage={(next) => {
              chosenLanguage = next;
              setLanguage(next);
            }}
          />
        )}
      </div>
    </section>
  );
}
