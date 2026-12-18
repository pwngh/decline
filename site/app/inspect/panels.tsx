// The JSON and Code tabs' contents, with the code that highlights the result and writes the call. They load
// with the reading code, so a read's tabs show at once, or when one of these tabs opens first.
import { useEffect, useState } from "react";
import { Code } from "../components/code.tsx";
import { addedIn, label } from "../content/catalog.ts";
import { to } from "../site.ts";
import { callCode, highlightCode, literal } from "./code.ts";
import { linesOf, versionNote } from "./outcome.ts";
import type { Trace } from "./provenance.tsx";
import { LANGUAGES, type DecisionView, type Language } from "./types.ts";

/**
 * For each value the catalog does not have, its field and line, never the value, with the nearest catalog codes, what
 * each means and its row. Then the catalog fields that hold a value no signal was read from, by key and line.
 */
export function NotInCatalog({ view }: { view: DecisionView }) {
  if (!view.unknown) return null;
  const { name, slug } = view.provider;
  return (
    <div className="not-in-catalog">
      <p>
        <strong>Not in the catalog</strong>
      </p>
      {view.unknown.map(({ signal, field, scope, line, nearest }) => (
        <div key={signal} data-signal={signal}>
          <p>{`${field}${line ? ` · line ${line}` : ""}`}</p>
          <p>{`This value is not in the catalog for ${name} ${scope.split("|")[1]} / ${field}.`}</p>
          {nearest.length > 0 && (
            <>
              <p>Nearest catalog codes:</p>
              <ul>
                {nearest.map(({ code, reason, action, rowId }) => (
                  <li key={code}>
                    <code>{code}</code> {`${label(reason)} → ${label(action)}`}{" "}
                    {slug && (
                      <a href={`${to(`providers/${slug}/`)}#${rowId}`}>
                        {`${name} row`}
                        <span aria-hidden="true"> ↗</span>
                      </a>
                    )}
                  </li>
                ))}
              </ul>
            </>
          )}
        </div>
      ))}
      {view.unmapped && <p>{`Not read: ${view.unmapped.map(({ key, line }) => `${key} · line ${line}`).join(", ")}`}</p>}
    </div>
  );
}

let JsonView: typeof import("./tree.tsx").default | undefined;
let loading: Promise<unknown> | undefined;

/**
 * Loads the JSON tab's view and its stylesheet once. The load starts as these panels load, with the reading code, so
 * the tab shows at once and still shows offline after the first read. A failed load is forgotten, so the tab asks again.
 */
function loadView() {
  if (!loading) {
    // Kept apart from the import. Chained onto it, the build moves the handlers inside the stylesheet's load, and a
    // stylesheet that fails to load is then left unhandled.
    const view = import("./tree.tsx");
    loading = view.then(
      (module) => {
        JsonView = module.default;
      },
      () => {
        loading = undefined;
      },
    );
  }
  return loading;
}
void loadView();

/** The JSON tab: decide()'s result as a tree or as raw JSON. */
export function Json(props: { view: DecisionView; trace: Trace }) {
  const [, setLoaded] = useState(false);
  useEffect(() => {
    if (!JsonView) void loadView().then(() => setLoaded(true));
  }, []);
  return JsonView ? <JsonView {...props} /> : null;
}

interface CallCodeProps {
  view: DecisionView;
  language: Language;
  /** The Install section shows the command line or the MCP server, which have no snippet here yet. */
  waiting: boolean;
  onLanguage: (next: Language) => void;
}

export function CallCode({ view, language, waiting, onLanguage }: CallCodeProps) {
  // A response goes in as its smallest reproduction when that decides the same, else as the person's own body.
  const { reproduction } = view;
  const response = "report" in view.result ? (reproduction ? literal(reproduction.response, language) : language === "PHP" ? "$body" : "body") : undefined;
  const version = linesOf(view)
    .lines.map(({ entry }) => entry && addedIn(entry))
    .find(Boolean);
  return (
    <>
      <div className="receipt-languages" role="group" aria-label="Language">
        {LANGUAGES.map((name) => (
          <button key={name} type="button" aria-pressed={name === language} onClick={() => onLanguage(name)}>
            {name}
          </button>
        ))}
      </div>
      {waiting && <p className="receipt-note">CLI and MCP snippets show here once the published package can run decide.</p>}
      <Code label={language} html={highlightCode(callCode(language, view.call, response), language)} />
      <p className="receipt-warning">
        {response
          ? "Read stops as well as primaryDecision. A stop applies even when the primary outcome is unresolved, and an empty list never authorizes a retry."
          : "One field can miss a stop that another field of the same response carries. When you have the whole response, pass it as response instead."}
      </p>
      {version && <p className="receipt-version">{versionNote(version)}</p>}
    </>
  );
}
