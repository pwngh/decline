// The JSON and Code tabs' contents, with the code that highlights the result and writes the call. They load
// with the reading code, so a read's tabs show at once, or when one of these tabs opens first.
import { Code } from "../components/code.tsx";
import { addedIn } from "../content/catalog.ts";
import { callCode, highlightCode, literal } from "./code.ts";
import { linesOf, versionNote } from "./outcome.ts";
import { LANGUAGES, type DecisionView, type Language } from "./types.ts";

export function Json({ view }: { view: DecisionView }) {
  const json = JSON.stringify(view.result, null, 2);
  return <Code label="decide() result" html={highlightCode(json, "JSON")} />;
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
