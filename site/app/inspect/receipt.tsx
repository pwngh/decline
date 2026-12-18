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
  /** The library refused the value: a wrong type or format, or a value the field does not take here. */
  invalid?: boolean;
}

/** The signals behind a decision, whether it came from a whole response or from one field. */
function linesOf({ result }: DecisionView): { lines: Line[]; primary?: Matched } {
  if ("report" in result) {
    const lines = result.report.signals.map(({ field, index, result: found }) => ({
      field,
      index,
      entry: "sources" in found ? found : undefined,
      invalid: "error" in found,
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
const plural = (count: number, one: string, many: string) => `${count} ${count === 1 ? one : many}`;

/** Labels for the actions and card states that warn, in the words the status line reads out. */
const WARNINGS: Partial<Record<string, string>> = {
  stop: "Stop",
  stop_recurring: "Stop recurring",
  pause_customer_transfers: "Pause transfers",
};

/** The Summary's heading: the primary outcome, or why there is none. */
function headline(view: DecisionView) {
  const { lines, primary } = linesOf(view);
  if (primary) return label(primary.reason);
  if (lines.some((line) => line.entry)) return "Outcome unresolved";
  if (lines.length && lines.every((line) => line.invalid)) return "Invalid for this field";
  return "No catalog match";
}

/** The outcome in one line, with each stop and retired card, for the inspector's status. */
export function outcomeLine(view: DecisionView) {
  const warnings = linesOf(view)
    .lines.flatMap(({ entry }) => (entry && warns(entry) ? [`${WARNINGS[entry.baseAction] ?? "Retire card"} ${entry.code}`] : []));
  return [headline(view), ...warnings].join(" · ");
}

/** One line naming what was read, such as `Braintree · matched processorResponseCode 2001`. */
export function matchedLine(view: DecisionView) {
  const { lines } = linesOf(view);
  const mapped = lines.filter((line) => line.entry);
  const invalid = lines.filter((line) => line.invalid).length;
  const unknown = lines.length - mapped.length - invalid;
  let text = `${view.provider.name} · `;
  text += mapped.length ? `matched ${mapped.map((line) => `${line.field} ${line.entry!.code}${item(line)}`).join(", ")}` : "no field matched";
  if (unknown) text += ` · ${plural(unknown, "field", "fields")} without a catalog entry`;
  if (invalid) text += ` · ${plural(invalid, "field", "fields")} with an invalid value`;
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

function Summary({ view, level }: { view: DecisionView; level: 2 | 3 }) {
  const { lines, primary } = linesOf(view);
  const mapped = lines.filter((line): line is Line & { entry: Matched } => Boolean(line.entry));
  const main = primary && mapped.find(({ entry }) => entry.field === primary.field && entry.code === primary.code);
  const decision = "primaryDecision" in view.result ? view.result.primaryDecision : undefined;
  const staffText = decision && "staffText" in decision ? decision.staffText : primary?.processorText;
  const invalid = lines.filter((line) => line.invalid).length;
  const unknown = lines.length - mapped.length - invalid;
  const Heading = `h${level}` as const;

  let step: ReactNode;
  if (primary && !blocks(primary)) {
    step = ACTIONS[primary.baseAction];
    if (primary.cardStatus === "reverify" && primary.baseAction !== "reverify_card") step += ` ${ACTIONS.reverify_card}`;
  }
  return (
    <>
      <div className="outcome">
        <Heading>{headline(view)}</Heading>
        {primary && <code className={primary.code.length < 6 && !main?.index ? "short" : undefined}>{primary.code}</code>}
      </div>
      {primary && !warns(primary) && <p className="explanation">{staffText}</p>}
      {!primary && mapped.length > 0 && <p className="explanation">No primary outcome. Review each signal before acting.</p>}
      {!mapped.length && (
        <p className="explanation">
          {invalid && !unknown
            ? "Check the value's type and the rest of the response. This is not a retry decision."
            : "Check the operation and the exact codes. This is not a retry decision."}
        </p>
      )}
      {mapped.filter(({ entry }) => warns(entry)).map((line) => (
        <div key={`${line.field}${item(line)}`} className="alert">
          <b>{`${(blocks(line.entry) ? line.entry.baseAction : "retire card").toUpperCase()} · ${line.entry.code}${item(line)}`}</b>
          <p>
            {line.entry === primary ? staffText : line.entry.processorText}
            {blocks(line.entry) && line.entry.cardStatus === "retire" && " Retire the card."}
          </p>
        </div>
      ))}
      {unknown > 0 && <p className="notice">{`${plural(unknown, "field has", "fields have")} no catalog entry for the value sent.`}</p>}
      {invalid > 0 && (
        <p className="notice">{`${plural(invalid, "field has a value", "fields have values")} the library does not accept.`}</p>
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

export interface ReceiptProps {
  view: DecisionView;
  scope: string;
  decorated?: boolean;
  /** The outcome heading's level, which follows the headings around the inspector. */
  level?: 2 | 3;
}

export function Receipt({ view, scope, decorated = false, level = 3 }: ReceiptProps) {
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
            onClick={() => setTab(name)}
          >
            {name}
          </button>
        ))}
      </div>
      <div className="receipt-panel" role="tabpanel" id={`${id}-panel`} aria-labelledby={`${id}-${tab}`}>
        {tab === "Summary" && <Summary view={view} level={level} />}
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
