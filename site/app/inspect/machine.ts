// What the inspector is doing, as a pure reducer: each event gives the next state and the effects the
// inspector runs, such as a submission or a timer. Every submission takes a new ticket, and a result is
// shown only when its ticket is the latest, so a late one never overwrites newer text, a newer operation
// or a cleared box.
import { statusFor, stopsEarly } from "./outcome.ts";
import type { Example, InspectorView, MatchesView, Span } from "./types.ts";

/** What started a read, which decides whether its result is scrolled into view (4.4 of the spec). */
export type Cause =
  | "type"
  | "paste"
  | "drop"
  | "file"
  | "inspect"
  | "inspect-key"
  | "example"
  | "operation"
  | "pick"
  | "part"
  | "close"
  | "load"
  | "retry"
  | "online"
  | "shared"
  | "link"
  | "initial"
  | "early";

export type Phase =
  /** The box holds an example, shown as it was built. */
  | { name: "example"; index: number }
  | { name: "empty" }
  /** Text changed and waits for typing to pause. The last result stays, marked out of date. */
  | { name: "typing" }
  | { name: "reading"; cause: Cause; slow: boolean }
  | { name: "settled"; cause: Cause }
  | { name: "failed"; why: "catalog" | "offline" };

export interface Ui {
  /** The operation menu's value, `processor operation`, or "" to detect it. */
  operation: string;
  /** Someone chose the operation, so it stays for new text. One an example set does not. */
  chosen: boolean;
}

export interface SubmitFields {
  text: string;
  operation: string;
  ticket: string;
  pick?: string;
  load?: string;
  shared?: string;
  close?: "1";
  link?: string;
  /** The canonical path of an object or list inside the response, to read on its own. */
  part?: string;
}

export interface Status {
  text: string;
  /** Read out but not shown, because the receipt or list below states it. */
  quiet: boolean;
}

export interface State {
  examples: Example[];
  phase: Phase;
  ui: Ui;
  text: string;
  view: InspectorView | null;
  /** The matches a pick came from, listed above the pick's decision. */
  list: { view: MatchesView; picked: string } | null;
  /** The event a batch's receipt shows. */
  event: number;
  /** The text and operation the shown view was read from, so typing back to them reads nothing. */
  read: { text: string; operation: string } | null;
  status: Status;
  /** Counts submissions and the events that drop a pending result. */
  ticket: number;
  /** The scroll and focus owed to the pending read, until typing, a scroll or another choice cancels them. */
  commit: { ticket: number; cause: Cause } | null;
  /** What the last submission sent, whatever started it. Try again and reconnecting send it again. */
  lastSubmit: SubmitFields | null;
}

/** How text changed: typed, pasted, dropped, read from a file, or formatted or minified by the tool line. */
type TextCause = "type" | "paste" | "drop" | "file" | "format";

export type Event =
  | { type: "input"; text: string; cause: TextCause }
  | { type: "debounced" }
  | { type: "inspect"; key: boolean }
  | { type: "slow" }
  | { type: "operation"; value: string }
  | { type: "pick"; id: string }
  /** An object or list inside the response, offered by its line. */
  | { type: "part"; path: string }
  /** Another of a batch's events. */
  | { type: "event"; index: number }
  | { type: "close" }
  | { type: "example"; index: number }
  | { type: "clear" }
  /** A catalog row from search or Side by side: the box takes a response that reproduces it, or its code. */
  | { type: "load"; id: string; from: "palette" | "pair" }
  | { type: "result"; ticket: number; view: InspectorView }
  | { type: "retry" }
  | { type: "online" }
  | { type: "user-scroll" }
  | { type: "pagehide" }
  | { type: "shared"; link: string }
  | { type: "link"; link: string }
  | { type: "initial"; text: string }
  | { type: "early"; text: string };

export type Effect =
  | { type: "submit"; ticket: number; fields: SubmitFields }
  | { type: "timer"; name: "debounce" | "slow"; ms: 350 | 400 }
  | { type: "cancel"; name: "debounce" | "slow" }
  | { type: "reveal" }
  | { type: "focus"; to: "receipt" | "first-match" | "first-action" | "box" }
  /** Scrolls the box to a place in its text, as an event's, without moving the caret. */
  | { type: "scroll-box"; to: Span }
  | { type: "listen-online" };

/** Typing pauses this long before the text is read. */
export const DEBOUNCE = 350;
/** A read that takes longer than this says so. */
export const SLOW = 400;
export const READING = "Reading the response…";

/** Causes whose result is brought into view. Typing never scrolls, and neither does a retry on its own. */
const REVEALS = new Set<Cause>([
  "inspect",
  "inspect-key",
  "paste",
  "drop",
  "file",
  "example",
  "operation",
  "pick",
  "part",
  "close",
  "load",
  "retry",
  "shared",
  "link",
  "initial",
  "early",
]);

const QUIET: Status = { text: "", quiet: true };
const blank = (text: string) => !text.trim();

/** An example as it shows before anything is read: its scope says Example. */
function exampleView(example: Example): InspectorView {
  return { ...example.view, found: "example" };
}

function showExample(state: State, index: number): State {
  const example = state.examples[index];
  if (!example) return { ...state, phase: { name: "empty" }, text: "", view: null, list: null, read: null, status: QUIET };
  return {
    ...state,
    phase: { name: "example", index },
    ui: { operation: example.operation, chosen: false },
    text: example.text,
    view: exampleView(example),
    list: null,
    read: { text: example.text, operation: example.operation },
  };
}

export function initial(examples: Example[]): State {
  const state: State = {
    examples,
    phase: { name: "empty" },
    ui: { operation: "", chosen: false },
    text: "",
    view: null,
    list: null,
    event: 0,
    read: null,
    // Nothing is announced on load. An example says what it shows once it is chosen.
    status: QUIET,
    ticket: 0,
    commit: null,
    lastSubmit: null,
  };
  return examples.length ? showExample(state, 0) : state;
}

/** Sends fields now, with a new ticket, and owes the result a reveal when its cause asks for one. */
function submit(state: State, cause: Cause, fields: Omit<SubmitFields, "ticket">): { state: State; effects: Effect[] } {
  const ticket = state.ticket + 1;
  const sent = { ...fields, ticket: String(ticket) };
  return {
    state: {
      ...state,
      phase: { name: "reading", cause, slow: false },
      ticket,
      commit: REVEALS.has(cause) ? { ticket, cause } : null,
      lastSubmit: sent,
    },
    effects: [{ type: "cancel", name: "debounce" }, { type: "submit", ticket, fields: sent }, { type: "timer", name: "slow", ms: SLOW }],
  };
}

const stopTimers: Effect[] = [
  { type: "cancel", name: "debounce" },
  { type: "cancel", name: "slow" },
];

export function reduce(state: State, event: Event): { state: State; effects: Effect[] } {
  const { phase, ui } = state;
  const unchanged = { state, effects: [] };
  switch (event.type) {
    case "input": {
      // New text drops an example's operation, and keeps one that was chosen.
      const next = { ...state, text: event.text, ui: { ...ui, operation: ui.chosen ? ui.operation : "" } };
      if (blank(event.text)) {
        return {
          state: { ...next, phase: { name: "empty" }, ticket: state.ticket + 1, commit: null, view: null, list: null, read: null, status: QUIET },
          effects: stopTimers,
        };
      }
      // A paste, a drop or a file is read at once. Format and Minify wait like typing, and never scroll.
      if (event.cause !== "type" && event.cause !== "format") {
        return submit(next, event.cause, { text: event.text, operation: next.ui.operation });
      }
      // A read under way is dropped: its text is gone. The result shown stays, out of date, until the next one.
      const reading = phase.name === "reading";
      return {
        state: { ...next, phase: { name: "typing" }, ticket: reading ? state.ticket + 1 : state.ticket, commit: null },
        effects: [...(reading ? [{ type: "cancel", name: "slow" } as const] : []), { type: "timer", name: "debounce", ms: DEBOUNCE }],
      };
    }
    case "debounced": {
      if (phase.name !== "typing") return unchanged;
      if (state.read?.text === state.text && state.read.operation === ui.operation) {
        return { state: { ...state, phase: { name: "settled", cause: "type" } }, effects: [] };
      }
      return submit(state, "type", { text: state.text, operation: ui.operation });
    }
    case "inspect":
      // A blank box is read too: the reading code answers with what to do.
      return submit(state, event.key ? "inspect-key" : "inspect", { text: state.text, operation: ui.operation });
    case "slow":
      if (phase.name !== "reading" || phase.slow) return unchanged;
      return { state: { ...state, phase: { ...phase, slow: true }, status: { text: READING, quiet: false } }, effects: [] };
    case "operation": {
      const next = { ...state, ui: { operation: event.value, chosen: event.value !== "" } };
      // With nothing in the box, the choice waits for text.
      if (blank(state.text)) return { state: next, effects: [] };
      return submit(next, "operation", { text: state.text, operation: event.value });
    }
    case "pick": {
      const list = state.view?.kind === "matches" ? state.view : state.list?.view;
      // A list from text or an operation since changed is out of date, and must not drop the read of the new one.
      if (!list || state.read?.text !== state.text || state.read.operation !== ui.operation) return unchanged;
      return submit({ ...state, list: { view: list, picked: event.id } }, "pick", { text: "", operation: "", pick: event.id });
    }
    case "part":
      if (phase.name !== "settled") return unchanged;
      return submit(state, "part", { text: state.text, operation: ui.operation, part: event.path });
    case "event": {
      // The page stays where it is. Only the box moves, to where the event is.
      const shown = state.view?.kind === "batch" && state.view.events[event.index];
      if (!shown) return unchanged;
      return { state: { ...state, event: event.index, status: { text: shown.status, quiet: true } }, effects: [{ type: "scroll-box", to: shown.at }] };
    }
    case "close":
      // Only JSON that stops early, with something left to read once closed, offers this.
      if (phase.name !== "settled" || state.view?.kind !== "invalid" || !state.view.error.closable) return unchanged;
      return submit(state, "close", { text: state.text, operation: ui.operation, close: "1" });
    case "example": {
      const next = showExample({ ...state, ticket: state.ticket + 1, commit: null }, event.index);
      const view = next.view;
      return {
        state: { ...next, status: view ? statusFor(view, true) : QUIET },
        effects: [...stopTimers, { type: "reveal" }],
      };
    }
    case "clear":
      return {
        state: {
          ...state,
          phase: { name: "empty" },
          text: "",
          view: null,
          list: null,
          read: null,
          status: QUIET,
          ticket: state.ticket + 1,
          commit: null,
        },
        effects: [...stopTimers, { type: "focus", to: "box" }],
      };
    case "result": {
      if (phase.name !== "reading" || event.ticket !== state.ticket) return unchanged;
      const { view } = event;
      const cancel: Effect = { type: "cancel", name: "slow" };
      if (view.kind === "message" && (view.reason === "catalog" || view.reason === "offline")) {
        // Reconnecting retries once on its own. A retry that reconnecting started does not listen again.
        const listen = view.reason === "offline" && phase.cause !== "online";
        return {
          state: { ...state, phase: { name: "failed", why: view.reason }, view, list: null, read: null, status: statusFor(view), commit: null },
          effects: [cancel, ...(listen ? [{ type: "listen-online" } as const] : [])],
        };
      }
      // A link to several rows lists them with the first picked, and empties the box, as an old link does.
      if (phase.cause === "link" && view.kind === "matches" && !view.unresolved) {
        const listed = { ...state, view, text: "", ui: { operation: "", chosen: false }, read: { text: "", operation: "" } };
        return reduce(listed, { type: "pick", id: view.matches[0]!.id });
      }
      const owed = state.commit?.ticket === event.ticket ? state.commit.cause : undefined;
      const effects: Effect[] = [cancel];
      const receipt = view.kind === "decision" || view.kind === "batch";
      if (owed) {
        effects.push({ type: "reveal" });
        // Only the Inspect button, a loaded row and a link hand focus to the result: their job is done. Elsewhere focus stays.
        if ((owed === "inspect" || owed === "load" || owed === "link") && receipt) effects.push({ type: "focus", to: "receipt" });
        if (owed === "inspect" && view.kind === "matches") effects.push({ type: "focus", to: "first-match" });
        if (owed === "inspect" && view.kind === "invalid" && (!stopsEarly(view.error) || view.error.closable)) {
          effects.push({ type: "focus", to: "first-action" });
        }
        // The Close and part buttons go away with the read, so focus moves to what took its place.
        if (owed === "close" || owed === "part") {
          effects.push({ type: "focus", to: receipt ? "receipt" : view.kind === "matches" ? "first-match" : "box" });
        }
      }
      // A loaded row or a link puts the text it was read from in the box, without reading it again.
      const loaded = view.kind === "decision" ? view.loaded : undefined;
      let next = loaded ? { ...state, text: loaded.text, ui: { operation: loaded.operation, chosen: false } } : state;
      if (phase.cause === "link" && view.kind === "matches") next = { ...state, text: "", ui: { operation: "", chosen: false } };
      return {
        state: {
          ...next,
          phase: { name: "settled", cause: phase.cause },
          view,
          // A pick keeps the list it came from. Any other result replaces it.
          list: phase.cause === "pick" ? state.list : null,
          event: 0,
          read: { text: next.text, operation: next.ui.operation },
          status: statusFor(view),
          commit: null,
        },
        effects,
      };
    }
    case "load":
      return submit(state, "load", { text: "", operation: "", load: event.id });
    case "retry":
      if (phase.name !== "failed" || !state.lastSubmit) return unchanged;
      return submit(state, "retry", state.lastSubmit);
    case "online":
      if (phase.name !== "failed" || phase.why !== "offline" || !state.lastSubmit) return unchanged;
      return submit(state, "online", state.lastSubmit);
    case "user-scroll":
      return state.commit ? { state: { ...state, commit: null }, effects: [] } : unchanged;
    case "pagehide": {
      // A page restored from the back-forward cache shows the first example, never what was pasted.
      const reset = initial(state.examples);
      return { state: { ...reset, ticket: state.ticket + 1 }, effects: stopTimers };
    }
    case "link":
      return submit(state, "link", { text: "", operation: "", link: event.link });
    case "shared":
      if (phase.name !== "example" && phase.name !== "empty") return unchanged;
      return submit({ ...state, text: "", view: null, read: null }, "shared", { text: "", operation: "", shared: event.link });
    case "initial":
    case "early": {
      if (phase.name !== "example" && phase.name !== "empty") return unchanged;
      const next = { ...state, text: event.text, ui: { operation: "", chosen: false } };
      if (blank(event.text)) return reduce(next, { type: "input", text: event.text, cause: "type" });
      return submit(next, event.type, { text: event.text, operation: "" });
    }
  }
}
