// The words a decision is summed up in: the receipt's heading and matched line, and the inspector's status.
// Plain TypeScript with no JSX, so the unit tests import it as the page does.
import type { Matched } from "@pwngh/decline";
import { addedIn, label } from "../content/catalog.ts";
import type { DecisionView, InspectorView, MessageView } from "./types.ts";

export interface Line {
  field: string;
  index?: number;
  /** The catalog entry, when the code has one. */
  entry?: Matched;
  /** The library refused the value: a wrong type or format, or a value the field does not take here. */
  invalid?: boolean;
}

/** The signals behind a decision, whether it came from a whole response or from one field. */
export function linesOf({ result }: DecisionView): { lines: Line[]; primary?: Matched } {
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
export const blocks = (entry: Matched) => STOPS.includes(entry.baseAction);
export const warns = (entry: Matched) => blocks(entry) || entry.cardStatus === "retire";
export const item = ({ index }: Line) => (index === undefined ? "" : ` · Item ${index + 1}`);
export const plural = (count: number, one: string, many: string) => `${count} ${count === 1 ? one : many}`;

/** Labels for the actions and card states that warn, in the words the status line reads out. */
const WARNINGS: Partial<Record<string, string>> = {
  stop: "Stop",
  stop_recurring: "Stop recurring",
  pause_customer_transfers: "Pause transfers",
};

/** The primary decision's advice for staff, or the primary entry's own text when there is no decision. */
export function staffTextOf(view: DecisionView) {
  const decision = "primaryDecision" in view.result ? view.result.primaryDecision : undefined;
  return decision && "staffText" in decision ? decision.staffText : linesOf(view).primary?.processorText;
}

/** A conspicuous band for one signal: a stop, a stop to recurring payments, paused transfers or a retired card. */
export interface Band {
  kind: "stop" | "stop_recurring" | "pause" | "retire";
  /** Such as `STOP_RECURRING · 21`: what the band does, then the code. */
  label: string;
  text: string;
  field: string;
  /** The primary code a stop band adds a stop to. None for the primary's own band, or with no primary. */
  adds?: string;
  /** The release the field's codes arrived in. */
  addedIn?: string;
}

/** What a band or a signal says when an older install would not know its field's codes. */
export const versionNote = (version: string) => `This advice requires decline ${version} or later. Check the installed dataVersion.`;

/** The bands a decision shows, in the order the library read their signals. */
export function bandsOf(view: DecisionView): Band[] {
  const { lines, primary } = linesOf(view);
  const staffText = staffTextOf(view);
  return lines.flatMap((line) => {
    const { entry } = line;
    if (!entry || !warns(entry)) return [];
    const kind =
      entry.baseAction === "stop" || entry.baseAction === "stop_recurring"
        ? entry.baseAction
        : entry.baseAction === "pause_customer_transfers"
          ? "pause"
          : "retire";
    const own = entry === primary;
    let text = (own ? staffText : entry.processorText) ?? "";
    if (blocks(entry) && entry.cardStatus === "retire") text += " Retire the card.";
    const band: Band = {
      kind,
      label: `${(blocks(entry) ? entry.baseAction : "retire card").toUpperCase()} · ${entry.code}${item(line)}`,
      text,
      field: line.field,
    };
    if ((kind === "stop" || kind === "stop_recurring") && primary && !own) band.adds = primary.code;
    const version = addedIn(entry);
    if (version) band.addedIn = version;
    return [band];
  });
}

/** The Summary's heading: the primary outcome, or why there is none. */
export function headline(view: DecisionView) {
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

/**
 * What the status says once a view shows. A receipt or a list states its outcome itself, so its status
 * is quiet: read out, not shown. Everything else shows, as the only text that explains it.
 */
export function statusFor(view: InspectorView, example = false): { text: string; quiet: boolean } {
  if (view.kind === "decision") return { text: `${example ? "Example: " : ""}${outcomeLine(view)}`, quiet: true };
  if (view.kind === "matches") return { text: `${view.matches.length} matching fields. Choose one.`, quiet: true };
  if (view.kind === "choose") return { text: "This response fits more than one operation.", quiet: false };
  return { text: view.text, quiet: false };
}

/** What a failed load of the catalog or the reading code says, by whether the browser is online. */
export function unloaded(): MessageView {
  return navigator.onLine
    ? { kind: "message", text: "The catalog could not be loaded. Check your connection and try again.", reason: "catalog", retry: true }
    : { kind: "message", text: "You are offline. The catalog loads when you reconnect.", reason: "offline", retry: true };
}
