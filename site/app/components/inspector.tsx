import { useEffect, useId, useLayoutEffect, useMemo, useRef, useState, type DragEvent as CardDrag, type KeyboardEvent, type ReactNode } from "react";
import { useFetcher } from "react-router";
import { label } from "../content/catalog.ts";
import { useCopy } from "./copy.tsx";
import { registerTarget } from "./search.tsx";
import { takeEarlyInput } from "../inspect/early.ts";
import { Editor, loadMarks, useMarks } from "../inspect/editor.tsx";
import type { Look } from "../inspect/marks.tsx";
import { MAX_INPUT, TOO_LONG } from "../inspect/limits.ts";
import { initial, reduce, type Effect, type Event as InspectorEvent, type State } from "../inspect/machine.ts";
import { ReadNotice } from "../inspect/notice.tsx";
import { OPERATIONS } from "../inspect/operations.ts";
import { textStamp, unloaded } from "../inspect/outcome.ts";
import { chipsOf, type Trace } from "../inspect/provenance.tsx";
import { loadPanels, Receipt } from "../inspect/receipt.tsx";
import { reveal } from "../inspect/reveal.ts";
import { ToolLine } from "../inspect/toolline.tsx";
import type { Answer, DecisionView, Example, MatchesView, Part, TextStamp } from "../inspect/types.ts";
import "../styles/inspector.css";

interface RouteFiles {
  module: string;
  clientActionModule?: string;
}

let warming: Promise<unknown> | undefined;

/** Scrub PII on, and the settled view showing the lines a read used: as the box starts, and after Clear. */
const LOOK: Look = { scrub: true, fold: "matched" };

/**
 * Loads what reading a response needs: the library, the catalog, the reading code and the code of the
 * /inspect route. React Router fetches a route's code at its first submission and reloads the page if that
 * fails, which would lose what was pasted. Loaded here first, a failure leaves a message and a retry instead.
 * A failed load is forgotten, so the next try asks again.
 *
 * The box's line numbers load with it, with a batch's events and the offers for what a response holds, and so
 * do the receipt's JSON and Code tabs, so all of them show with the read. Reading waits for them, though not
 * for a failure to load them.
 *
 * WebKit, Safari's engine, does not load a file again once one that it imports has failed, until the page is
 * reloaded. So a file that another one imports is loaded first, and the other only after it. test/pages.py lists
 * these pairs and fails on a new one.
 */
function warmUp() {
  const { __reactRouterManifest: manifest } = window as { __reactRouterManifest?: { routes: Record<string, RouteFiles | undefined> } };
  const route = manifest?.routes["routes/inspect"];
  const load = async (file?: string) => file && import(/* @vite-ignore */ file);
  const optional = () => {};
  const run = import("../inspect/run.ts");
  warming ??= Promise.all([
    run,
    run.then(loadMarks).catch(optional),
    import("../browser/catalog.ts").then(async ({ loadCatalog }) => {
      const [{ loadEngine }] = await Promise.all([import("../browser/engine.ts"), loadCatalog()]);
      return loadEngine();
    }),
    load(route?.clientActionModule).then(() => load(route?.module)),
    loadPanels().catch(optional),
  ]).catch((error: unknown) => {
    warming = undefined;
    throw error;
  });
  return warming;
}

function scopeOf(view: DecisionView) {
  const { api, field, operation = "" } = view.call;
  const named = view.loaded ?? view.via;
  if (named) return named.scope;
  if (view.found === "example") return "Example";
  if (view.found === "code") return `${api} / ${field}`;
  if (view.found === "detected") return `Detected · ${operation}`;
  if (view.found === "fields") return `Matched by its fields · ${operation}`;
  return operation;
}

/** The operation a decision was read with, named as the menu names it. */
function operationName({ call, provider }: DecisionView) {
  const value = `${call.processor} ${call.operation}`;
  return OPERATIONS.find((option) => option.value === value)?.label ?? `${provider.name} / ${call.operation}`;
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
  if (view.intro) intro = view.intro;
  else if (view.shared) intro = "Partial shared example. Catalog references only. Choose a field to see its decision.";
  else if (view.bare && sameCode) intro = `${first!.code} is a code in ${view.matches.length} fields. Choose the field your response used.`;
  else if (view.values !== undefined && view.values > 1) {
    // The response carries all of these fields, so choosing one is not choosing what it said.
    const providers = view.matches.length > view.values ? ", some under more than one provider" : "";
    const stop = view.matches.some(({ action }) => STOPS[action]) ? " Stops are listed first." : "";
    intro = `The library does not recognize this response. ${view.values} of its fields have catalog codes${providers}.${stop} Choose a field to see its decision.`;
  }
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

/** Where a line of the box starts: from the line numbers' copy of the text when it shows, else one row a line. */
function lineTop(node: HTMLTextAreaElement, line: number) {
  const row = node.parentElement?.querySelector(".editor-mirror")?.children[line - 1];
  return row instanceof HTMLElement ? row.offsetTop : (line - 1) * (parseFloat(getComputedStyle(node).lineHeight) || 24);
}

/** Scrolls the box so a line sits a third of the way down, without moving the caret or the page. */
function scrollBox(node: HTMLTextAreaElement, line: number) {
  node.scrollTop = Math.max(0, lineTop(node, line) - node.clientHeight / 3);
}

/** Keys that scroll the page when focus is not in a field. */
const SCROLL_KEYS = new Set(["ArrowDown", "ArrowUp", "PageDown", "PageUp", "Home", "End", " "]);

/** The events that put other text in the box, or are about to. */
const REPLACES = new Set<InspectorEvent["type"]>(["input", "clear", "example", "load", "link", "shared", "pagehide"]);

/** Whether a drag carries files, as dragging one from the desktop does, rather than text. */
const carriesFiles = (data: DataTransfer | null) => !!data?.types.includes("Files");
/** Whether an event happened on an inspector's card, which reads a file dropped on it. */
const onCard = (target: EventTarget | null) => target instanceof Element && !!target.closest(".inspector-form");

export interface InspectorProps {
  examples: Example[];
  /** Text to read as soon as the inspector opens, such as a response pasted into search. */
  initialText?: string;
  /** An old `#inspect=` link to read as soon as the inspector opens. */
  shared?: string;
  /** A catalog row to load as soon as the inspector opens, from search on a page without the homepage's inspector. */
  load?: string;
  /**
   * A receipt's link, `receipt=1&…`, read when it changes. A new object reads it again, as when the page comes
   * back from the back-forward cache with the link still in its address.
   */
  link?: { fragment: string };
  /** The receipt's torn edge, and what its ticket shows beside the scope, such as a barcode: on the homepage only. */
  decorated?: (view: DecisionView) => ReactNode;
  /** The level of the receipt's outcome heading, which follows the headings around the inspector. */
  level?: 2 | 3;
  /** Offers code search for a word that matched no code. */
  onSearch?: (query: string, from: HTMLElement) => void;
  /** Takes rows and operations from search and Side by side: the homepage's inspector. */
  target?: boolean;
  /** Side by side follows the receipt: the pair its decision matches, if any. */
  onPair?: (pair: number | undefined) => void;
  /** Opens a pair in Side by side, for the receipt's Compare side by side. */
  onCompare?: (pair: number) => void;
}

/**
 * One box for a whole gateway response, part of one, or a bare code. Reading happens in this tab:
 * the box submits to routes/inspect.ts, whose clientAction runs the library over the loaded catalog.
 * What the box is doing lives in inspect/machine.ts; this component runs the effects it asks for.
 */
export function Inspector({
  examples,
  initialText,
  shared,
  load,
  link,
  decorated,
  level = 3,
  onSearch,
  target,
  onPair,
  onCompare,
}: InspectorProps) {
  const id = useId();
  const fetcher = useFetcher<Answer>();
  const [state, setState] = useState(() => initial(examples));
  // The state each event is reduced from, current even between an event and the render it causes.
  const current = useRef<State>(state);
  const box = useRef<HTMLTextAreaElement>(null);
  const menu = useRef<HTMLSelectElement>(null);
  const output = useRef<HTMLDivElement>(null);
  const timers = useRef<Partial<Record<"debounce" | "slow", ReturnType<typeof setTimeout>>>>({});
  // Scrolling and focus wait for the render that shows what they act on.
  const pending = useRef<Effect[]>([]);
  const handled = useRef<Answer>(undefined);
  const pressed = useRef(false);
  const offline = useRef<(() => void) | undefined>(undefined);
  // The control a jump into the box came from, which Esc in the box returns to.
  const returnTo = useRef<HTMLElement | null>(null);
  // Whether the person's text is taller than the box, and whether they let the box grow.
  const [overflow, setOverflow] = useState(false);
  const [expanded, setExpanded] = useState(false);
  // Scrub PII, on until switched off and on again after Clear, and what the box shows once focus leaves it.
  const look = useState(LOOK);
  // The signal a mouse is over, in the receipt or in the box, or a finger last showed, for the view it belongs to.
  const [hover, setHover] = useState<{ view: unknown; signal: number } | null>(null);
  // The signals of the open Why panels, as the receipt shows them, which the box marks.
  const [whys, setWhys] = useState("");
  // How the last press in the inspector began, and whether that was a finger.
  const input = useRef("");
  const [touch, setTouch] = useState(false);
  // A paste or drop not yet followed by the person scrolling the box, so its result scrolls the box to it.
  const pasted = useRef(false);
  const [copy, copied] = useCopy();
  // What the tool line last said, such as "Formatted.", or why a file was not read.
  const [notice, setNotice] = useState("");
  // A file dragged over the card, and how many of the card's elements it is over: one it enters is
  // counted before the one it leaves.
  const [dropping, setDropping] = useState(false);
  const drags = useRef(0);
  const picker = useRef<HTMLInputElement>(null);
  // Counts the files opened and the changes to what the box holds. A file is read into the box only if none came since.
  const changes = useRef(0);
  // Format and Minify, which load with the line numbers, and whether the box's text is changing by them.
  const tools = useMarks();
  const formatting = useRef(false);
  // Counts the Esc presses that closed what the receipt had open.
  const [fold, setFold] = useState(0);

  function dispatch(event: InspectorEvent) {
    if (REPLACES.has(event.type)) changes.current++;
    const { state: next, effects } = reduce(current.current, event);
    current.current = next;
    setState(next);
    for (const effect of effects) run(effect);
  }

  function run(effect: Effect) {
    switch (effect.type) {
      case "submit": {
        const { ticket, fields } = effect;
        warmUp().then(
          () => {
            if (current.current.ticket === ticket) void fetcher.submit({ ...fields }, { method: "post", action: "/inspect" });
          },
          () => dispatch({ type: "result", ticket, view: unloaded() }),
        );
        return;
      }
      case "timer": {
        const { name, ms } = effect;
        clearTimeout(timers.current[name]);
        timers.current[name] = setTimeout(() => {
          timers.current[name] = undefined;
          dispatch({ type: name === "debounce" ? "debounced" : "slow" });
        }, ms);
        return;
      }
      case "cancel":
        clearTimeout(timers.current[effect.name]);
        timers.current[effect.name] = undefined;
        return;
      case "listen-online":
        if (offline.current) return;
        offline.current = () => {
          offline.current = undefined;
          dispatch({ type: "online" });
        };
        addEventListener("online", offline.current, { once: true });
        return;
      default:
        pending.current.push(effect);
    }
  }

  useLayoutEffect(() => {
    const effects = pending.current;
    if (!effects.length) return;
    pending.current = [];
    for (const effect of effects) {
      // A pointer held down is selecting or dragging, so the page does not move under it.
      if (effect.type === "reveal" && output.current && !pressed.current) reveal(output.current);
      if (effect.type === "scroll-box" && box.current) scrollBox(box.current, effect.to.line);
      if (effect.type !== "focus") continue;
      if (effect.to === "box") box.current?.focus();
      else {
        const target = { receipt: ".receipt", "first-match": ".matches button", "first-action": ".read-notice button" }[effect.to];
        output.current?.querySelector<HTMLElement>(target)?.focus({ preventScroll: true });
      }
    }
  });

  // Warm the catalog when the page is idle, so the first paste reads at once. Data savers wait. Where the
  // browser has no idle callback (WebKit), a timer stands in for it.
  useEffect(() => {
    const connection = (navigator as Navigator & { connection?: { saveData?: boolean } }).connection;
    if (connection?.saveData) return;
    const warm = () => void warmUp().catch(() => {});
    if (typeof requestIdleCallback !== "function") {
      const timer = setTimeout(warm, 2000);
      return () => clearTimeout(timer);
    }
    const idle = requestIdleCallback(warm, { timeout: 10_000 });
    return () => cancelIdleCallback(idle);
  }, []);

  useEffect(
    () => () => {
      clearTimeout(timers.current.debounce);
      clearTimeout(timers.current.slow);
      if (offline.current) removeEventListener("online", offline.current);
    },
    [],
  );

  // Read what the inspector opened with, once. Text typed before the page's scripts ran comes first,
  // and is put back in the box before the browser paints the example over it.
  useLayoutEffect(() => {
    const early = takeEarlyInput();
    if (shared) dispatch({ type: "shared", link: shared });
    else if (load) dispatch({ type: "load", id: load, from: "palette" });
    else if (early !== undefined) dispatch({ type: "early", text: early });
    else if (initialText?.trim()) dispatch({ type: "initial", text: initialText });
  }, []);

  useEffect(
    () =>
      target
        ? registerTarget({
            load: (id, from) => {
              // A card in Side by side brings the inspector's top into view.
              if (from === "pair") output.current?.parentElement?.scrollIntoView();
              dispatch({ type: "load", id, from });
            },
            setOperation: (value) => dispatch({ type: "operation", value }),
            focus: () => box.current?.focus(),
            operations: OPERATIONS,
          })
        : undefined,
    [],
  );

  useEffect(() => {
    if (link) dispatch({ type: "link", link: link.fragment });
  }, [link]);

  // A page restored from the back-forward cache shows the first example, not what was pasted.
  useEffect(() => {
    const onHide = () => {
      setExpanded(false);
      setNotice("");
      dispatch({ type: "pagehide" });
    };
    addEventListener("pagehide", onHide);
    return () => removeEventListener("pagehide", onHide);
  }, []);

  // Someone who scrolls or holds a pointer down while a result loads is looking at something else, so the
  // result does not scroll into view when it arrives.
  useEffect(() => {
    const scrolled = (event: Event) => {
      if (event.target === box.current && event.type !== "keydown") pasted.current = false;
      if (!current.current.commit) return;
      if (event instanceof KeyboardEvent) {
        const field = event.target instanceof Element && event.target.closest("input, textarea, select, [contenteditable]");
        if (field || !SCROLL_KEYS.has(event.key)) return;
      }
      dispatch({ type: "user-scroll" });
    };
    const down = () => (pressed.current = true);
    const up = () => (pressed.current = false);
    const listeners = [
      ["wheel", scrolled],
      ["touchmove", scrolled],
      ["keydown", scrolled],
      ["pointerdown", down],
      ["pointerup", up],
      ["pointercancel", up],
    ] as const;
    for (const [type, listener] of listeners) addEventListener(type, listener, { capture: true, passive: true });
    return () => {
      for (const [type, listener] of listeners) removeEventListener(type, listener, { capture: true });
    };
  }, []);

  // A file dropped anywhere but on the card is refused, so the browser does not open it in place of the page.
  useEffect(() => {
    const refuse = (event: DragEvent) => {
      if (!carriesFiles(event.dataTransfer) || onCard(event.target)) return;
      event.preventDefault();
      event.dataTransfer!.dropEffect = "none";
      drags.current = 0;
      setDropping(false);
    };
    addEventListener("dragover", refuse);
    addEventListener("drop", refuse);
    return () => {
      removeEventListener("dragover", refuse);
      removeEventListener("drop", refuse);
    };
  }, []);

  useEffect(() => {
    const data = fetcher.data;
    if (fetcher.state !== "idle" || !data || handled.current === data) return;
    handled.current = data;
    dispatch({ type: "result", ticket: data.ticket, view: data });
  }, [fetcher.state, fetcher.data]);

  /**
   * Reads a file dropped on the card or opened with Open file…, as a paste of its text. Only its type, its
   * size and its text are read: its name is never shown or kept.
   */
  async function openFile(file: File) {
    const opened = ++changes.current;
    if (file.type && !/^text\/|json|xml/.test(file.type)) return setNotice("Use a JSON or text file.");
    // A character takes at most three bytes, after a byte order mark of three, so a larger file is too long.
    if (file.size > MAX_INPUT * 3 + 3) return setNotice(TOO_LONG);
    const read = await file.text().catch(() => undefined);
    if (changes.current !== opened) return;
    if (read === undefined) return setNotice("This file could not be read.");
    // The box keeps each line break as one character, so text with others would never match it.
    const text = read.replace(/\r\n?/g, "\n");
    if (text.length > MAX_INPUT) return setNotice(TOO_LONG);
    // An empty file leaves the box as it was.
    if (!text.trim()) return setNotice("This file is empty.");
    setNotice("");
    pasted.current = true;
    dispatch({ type: "input", text, cause: "file" });
  }

  /** A file dragged over the card shows the drop frame, and is read once dropped. Dragged text is the box's own. */
  function onDrag(event: CardDrag) {
    if (!carriesFiles(event.dataTransfer)) return;
    event.preventDefault();
    const { type } = event;
    if (type === "dragover") event.dataTransfer.dropEffect = "copy";
    else {
      drags.current = type === "dragenter" ? drags.current + 1 : type === "dragleave" ? Math.max(0, drags.current - 1) : 0;
      setDropping(drags.current > 0);
    }
    const file = type === "drop" && event.dataTransfer.files[0];
    if (file) void openFile(file);
  }

  /** Formats the person's JSON, or minifies it once formatted, as an edit that ⌘/Ctrl+Z undoes. */
  function format() {
    const node = box.current;
    if (!node || !tools || shown === undefined) return;
    let undoable = false;
    formatting.current = true;
    try {
      undoable = tools.replaceText(node, formatted ? tools.reindent(shown, "") : shown);
    } finally {
      formatting.current = false;
    }
    if (!undoable) dispatch({ type: "input", text: node.value, cause: "format" });
    setNotice(`${formatted ? "Minified." : "Formatted."}${undoable ? "" : " Undo is not available in this browser."}`);
  }

  /**
   * Selects part of the box, with its line scrolled into view, and remembers where to return on Esc. For a finger
   * the box only scrolls to the line, without focus, so a phone keeps its keyboard closed.
   */
  function select(start: number, end: number, line: number, from: HTMLElement, tap = false) {
    const node = box.current;
    if (!node) return;
    if (!tap) {
      node.focus({ preventScroll: true });
      node.setSelectionRange(start, end);
      returnTo.current = from;
    }
    scrollBox(node, line);
    node.scrollIntoView({ block: "nearest" });
  }

  /**
   * The first Esc closes what the receipt has open: Why panels, Sources, a band's "more" and "+n more", which
   * leaves a seventh chip only while it is open. And the fold rows opened in the box's settled view. It is used up,
   * so the search dialog around the inspector stays open. Focus in a panel that closes goes to its summary.
   */
  function onEscape(event: KeyboardEvent<HTMLElement>) {
    const root = event.currentTarget;
    if (event.key !== "Escape" || event.nativeEvent.isComposing || !root.querySelector("[open],.is-open,.chip-slot:nth-child(7)")) return;
    event.preventDefault();
    event.stopPropagation();
    for (const panel of root.querySelectorAll("details")) {
      if (panel.contains(document.activeElement)) (panel.firstElementChild as HTMLElement).focus();
      panel.open = false;
    }
    setFold(fold + 1);
  }

  function goToLine(line: number, from: HTMLElement) {
    const lines = state.text.split("\n");
    const start = lines.slice(0, line - 1).reduce((sum, text) => sum + text.length + 1, 0);
    select(start, start + (lines[line - 1]?.length ?? 0), line, from);
  }

  const { phase, ui, view, list, status, event } = state;
  const busy = phase.name === "typing" || phase.name === "reading";
  const example = phase.name === "example" ? phase.index : null;
  // A pick keeps its list in view, marked, while its decision is read and after.
  const matches = list ?? (view?.kind === "matches" ? { view, picked: undefined } : null);
  // Expand is for the person's own text, once it is taller than the box. So are Format and Minify, for JSON.
  const expandable = example === null && (overflow || expanded);
  // A batch's receipt is its chosen event's.
  const batch = view?.kind === "batch" ? view : null;
  const selected = batch ? batch.events[event]!.view : view;
  const decision = selected?.kind === "decision" ? selected : null;
  const parts = (view as { parts?: Part[] } | null)?.parts;
  // After a detection the menu stays on Detect and names what it found, until new text or another choice.
  // Inspect reads the same text again, so the name stays while it does.
  const kept = phase.name === "settled" || (phase.name === "reading" && (phase.cause === "inspect" || phase.cause === "inspect-key"));
  const detected = kept && !ui.operation && /^(detected|nested)$/.test(decision?.found ?? "") ? operationName(decision!) : "";
  const chips = useMemo(() => (decision ? chipsOf(decision) : []), [decision]);
  const typed = useMemo(() => textStamp(state.text), [state.text]);
  // Whether the box still holds the text a read was made from.
  const holds = (stamp?: TextStamp) => stamp?.length === typed.length && stamp.hash === typed.hash;
  const edited = !!decision?.stamp && !holds(decision.stamp);
  // The box's settled view: the decision's, that of the list a field was picked from, or a batch's.
  const settle = [decision, matches?.view, batch].find((one) => holds(one?.settle?.stamp))?.settle;
  const sourceOf = (signal: number) => decision?.sources?.find((found) => found.signal === signal);
  const pair = decision?.pair;
  const activate = (signal: number | null) =>
    setHover((now) => (signal === null ? null : now?.view === view && now.signal === signal ? now : { view, signal }));
  const active = hover?.view === view ? hover.signal : null;
  const trace: Trace = {
    active,
    edited,
    fold,
    scrub: look[0].scrub,
    compare: onCompare && pair !== undefined ? () => onCompare(pair) : undefined,
    touch,
    onShow(signal, from) {
      const source = sourceOf(signal);
      const tap = input.current === "touch";
      if (tap) activate(signal);
      if (source && !edited) select(source.value.start, source.value.end, source.value.line, from, tap);
      else if (!tap) box.current?.focus();
    },
    onCopy(signal) {
      const source = sourceOf(signal);
      if (source) void copy(source.path, "Path copied.");
    },
    onEdit(signal, from) {
      const source = sourceOf(signal);
      if (source && !edited) select(source.value.end, source.value.end, source.value.line, from);
      else box.current?.focus();
    },
    onWhy() {
      const open = output.current?.querySelectorAll<HTMLElement>("details[open] > [data-signal]") ?? [];
      setWhys([...open].map((summary) => summary.dataset.signal).join(" "));
    },
  };

  // Side by side marks the pair the receipt matches.
  useEffect(() => onPair?.(pair), [pair]);

  // Once a paste is read, the box shows the first line a decision came from, unless the person scrolled it.
  useLayoutEffect(() => {
    const node = box.current;
    if (pasted.current && decision?.sources?.length && !edited && node) {
      scrollBox(node, Math.min(...decision.sources.map(({ value }) => value.line)));
    }
    pasted.current = false;
  }, [view]);

  const shown = useMemo(() => (example === null ? tools?.pretty(state.text) : undefined), [tools, example, state.text]);
  const formatted = shown === state.text.trim();
  // A batch's events, as a strip in its receipt, once it has loaded with the line numbers.
  const strip = batch && tools && <tools.Events view={batch} index={event} dispatch={dispatch} />;

  return (
    <div
      className={`inspector${decorated ? " decorated" : ""}`}
      // With a mouse, a field read in the receipt and its value in the box are marked together.
      onPointerOver={(event) => {
        if (event.pointerType !== "mouse") return;
        const signal = (event.target as Element).closest<HTMLElement>("[data-signal]")?.dataset.signal;
        activate(signal ? Number(signal) : null);
      }}
      onPointerLeave={(event) => event.pointerType === "mouse" && activate(null)}
      // WebKit reports a tap's click as a mouse's, so a press is known by how it began.
      onPointerDownCapture={(event) => setTouch((input.current = event.pointerType) === "touch")}
      onKeyDownCapture={() => (input.current = "")}
      onKeyDown={onEscape}
    >
      <form
        className="inspector-form"
        aria-label="Inspect a payment response"
        onDragEnter={onDrag}
        onDragOver={onDrag}
        onDragLeave={onDrag}
        onDrop={onDrag}
      >
        <div className="inspector-head">
          <label htmlFor={`${id}-text`}>Response, field or code</label>
          {detected && (
            <span id={`${id}-detected`} className="auto-pill">
              Auto-detected
            </span>
          )}
          <select
            ref={menu}
            className="script-only"
            aria-label="Provider and operation"
            aria-describedby={detected ? `${id}-detected` : undefined}
            value={ui.operation}
            onChange={(event) => dispatch({ type: "operation", value: event.target.value })}
          >
            <option value="">{detected ? `Detected: ${detected}` : "Detect the provider"}</option>
            {OPERATIONS.map((option) => (
              <option key={option.value} value={option.value}>
                {option.label}
              </option>
            ))}
          </select>
        </div>
        <Editor
          id={`${id}-text`}
          box={box}
          text={state.text}
          describedBy={`${id}-privacy`}
          expanded={expanded}
          selectOnFocus={example !== null}
          onText={(text, cause) => {
            // The edit Format or Minify makes comes as an input event, like typing.
            if (formatting.current) return dispatch({ type: "input", text, cause: "format" });
            setNotice("");
            pasted.current = cause === "paste" || cause === "drop";
            dispatch({ type: "input", text, cause });
          }}
          onFocus={() => void warmUp().catch(() => {})}
          onBlur={() => {
            returnTo.current = null;
          }}
          onInspectKey={() => dispatch({ type: "inspect", key: true })}
          onEscape={() => {
            if (!returnTo.current?.isConnected) return false;
            returnTo.current.focus();
            returnTo.current = null;
            return true;
          }}
          onOverflow={setOverflow}
          marks={decision && !edited ? { marks: chips, active: `${active ?? ""} ${whys}`, onActive: activate } : undefined}
          settled={settle && { settle, ...look[0], closed: fold }}
        />
        <ToolLine
          examples={examples}
          example={example}
          onExample={(index) => {
            setExpanded(false);
            setNotice("");
            dispatch({ type: "example", index });
          }}
          box={`${id}-text`}
          canFormat={shown !== undefined}
          formatted={formatted}
          onFormat={format}
          expandable={expandable}
          expanded={expanded}
          onExpand={() => setExpanded(!expanded)}
          onOpenFile={() => picker.current?.click()}
          notice={notice}
          views={settle && tools && <tools.BoxView look={look} />}
        />
        {/* The picker Open file… opens. Its value is emptied at once, so the page keeps no file name. */}
        <input
          ref={picker}
          type="file"
          accept=".json,.txt,application/json,text/plain"
          hidden
          onChange={(event) => {
            const file = event.target.files?.[0];
            event.target.value = "";
            if (file) void openFile(file);
          }}
        />
        <div className="inspector-foot">
          <span id={`${id}-privacy`} className="privacy">
            <svg viewBox="0 0 16 16" width="14" height="14" aria-hidden="true">
              <path d="M4 7V5a4 4 0 0 1 8 0v2h1v8H3V7Zm2 0h4V5a2 2 0 0 0-4 0Z" fill="currentColor" />
            </svg>
            Stays in this tab · Runs locally in your browser
            {example === null && state.text.trim() && tools && <tools.ScrubSwitch look={look} />}
          </span>
          <button
            type="button"
            className="inspector-clear script-only"
            onClick={() => {
              setExpanded(false);
              setNotice("");
              look[1](LOOK);
              dispatch({ type: "clear" });
            }}
          >
            Clear
          </button>
          {/* Not a submit button: before the page's scripts run, a click must not try to send the box. */}
          <button type="button" className="inspector-go script-only" onClick={() => dispatch({ type: "inspect", key: false })}>
            Inspect
          </button>
        </div>
        {dropping && (
          <p className="drop-note" aria-hidden="true">
            Drop to read. It stays in this tab.
          </p>
        )}
      </form>
      <div className="inspector-output" ref={output} aria-busy={busy}>
        <p className={`inspector-status${status.quiet ? " is-quiet" : ""}`} role="status">
          {status.text}
        </p>
        {view?.kind === "invalid" && (
          <ReadNotice view={view} onClose={() => dispatch({ type: "close" })} onGoToLine={goToLine} />
        )}
        {view?.kind === "message" && tools && <tools.Try view={view} box={box} dispatch={dispatch} />}
        {view?.kind === "message" && view.search && onSearch && (
          <button type="button" className="inspector-search" onClick={(event) => onSearch(view.search!, event.currentTarget)}>
            {`Search codes and meanings for “${view.search}”`}
          </button>
        )}
        {view?.kind === "message" && view.retry && (
          <button
            type="button"
            className="inspector-search"
            onClick={() => {
              // The button goes away once the response is read, so focus moves first.
              box.current?.focus();
              dispatch({ type: "retry" });
            }}
          >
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
                    // The list goes away with the decision, so focus moves to the menu that now names the choice.
                    menu.current?.focus();
                    dispatch({ type: "operation", value: option.value });
                  }}
                >
                  {option.label}
                </button>
              </li>
            ))}
          </ul>
        )}
        {parts && tools && <tools.Parts parts={parts} dispatch={dispatch} />}
        {matches && <Matches view={matches.view} picked={matches.picked} onPick={(pick) => dispatch({ type: "pick", id: pick })} />}
        {decision ? (
          <Receipt
            // A shared link's receipt opens on the link's tab.
            key={decision.tab && (decision as Answer).ticket}
            view={decision}
            scope={scopeOf(decision)}
            decorated={decorated}
            level={level}
            trace={trace}
            onCopy={copy}
            head={strip}
          />
        ) : (
          strip
        )}
        {copied}
      </div>
    </div>
  );
}
