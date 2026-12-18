// What Copy note writes: a receipt in a few lines that Markdown and Slack render alike, with backticks, `> ` quotes and
// a bare link (8.4 of the homepage spec). Every word comes from the catalog, the site's own wording or the library's
// field names. A field read without a catalog code is named, never its value, so nothing typed or pasted gets in.
import { bandsOf, headline, item, linesOf, nextStep } from "./outcome.ts";
import type { Copy, DecisionView, NoteParts } from "./types.ts";

/** The Read line names this many fields, then how many more. */
const READ = 6;

/** A receipt's note, in parts. `version` is the catalog's that decided it. */
export function noteParts(view: DecisionView, version: string): NoteParts {
  const { lines, primary } = linesOf(view);
  const { call, provider } = view;
  const read = lines.map((line) => {
    const { field, entry } = line;
    if (!entry) return `\`${field}\`${item(line)} (${line.invalid ? "a value the library does not accept" : "a value not in the catalog"})`;
    return `\`${field}\` ${entry.code}${item(line)} (${entry.reason})`;
  });
  const parts: NoteParts = {
    headline: headline(view),
    scope: call.field ? `${provider.name} · ${call.api} / ${call.field}` : `${provider.name} / ${call.operation}`,
    bands: bandsOf(view).map(({ signal, label, adds, field, text, addedIn }) => {
      // The label names what the band does, then its code: `STOP_RECURRING · 21`.
      const at = label.indexOf(" · ") + 3;
      const code = lines[signal]!.entry!.code;
      const named = `${label.slice(0, at)}\`${code}\`${label.slice(at + code.length)}`;
      const added = adds ? ` (adds to \`${adds}\`, from \`${field}\`)` : "";
      return `${named}${added}: ${text}${addedIn ? ` This advice requires decline ${addedIn} or later.` : ""}`;
    }),
    read: read.slice(0, READ),
    more: Math.max(0, read.length - READ),
    version,
  };
  if (primary) parts.code = primary.code;
  const next = nextStep(primary);
  if (next) parts.next = next;
  return parts;
}

const escape = (text: string) => text.replace(/[&<>"]/g, (char) => `&#${char.charCodeAt(0)};`);
/** A line as HTML, its backticked parts as code. */
const marked = (text: string) => escape(text).replace(/`([^`]*)`/g, "<code>$1</code>");

/** The note as plain text, and as HTML for editors that paste it formatted. `link` is the receipt's, when it has one. */
export function formatNote({ headline, code, scope, bands, next, read, more, version }: NoteParts, link?: string) {
  const lines = [
    `${headline}${code === undefined ? "" : ` · \`${code}\``} · ${scope}`,
    ...bands.map((band) => `> ${band}`),
    ...(next ? [`Next step: ${next}`] : []),
    ...(read.length ? [`Read: ${read.join(", ")}${more ? `, +${more} more` : ""}`] : []),
    `decline ${version}${link ? ` · ${link}` : ""}`,
  ];
  return {
    text: lines.join("\n"),
    html: lines.map((line) => (line.startsWith("> ") ? `<blockquote>${marked(line.slice(2))}</blockquote>` : `<p>${marked(line)}</p>`)).join(""),
  };
}

/**
 * Copies a receipt's note, as text and, where the browser writes both, as HTML. An example's note is made now,
 * from its link's catalog version, so the page does not carry it.
 */
export function copyNote(view: DecisionView, link: string | undefined, copy: Copy) {
  const { text, html } = formatNote(view.note ?? noteParts(view, view.share!.version), link);
  copy(text, "Note copied.", () =>
    typeof ClipboardItem == "function"
      ? navigator.clipboard.write([new ClipboardItem({ "text/plain": new Blob([text], { type: "text/plain" }), "text/html": new Blob([html], { type: "text/html" }) })])
      : navigator.clipboard.writeText(text),
  );
}
