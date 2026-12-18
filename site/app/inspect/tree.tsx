// The JSON tab: decide()'s result as a tree, its first view, or as the raw JSON. The tree follows the WAI-ARIA tree
// pattern: each object and array with something in it is a branch, and every other value a leaf with its type. Signals
// that set neither the primary outcome nor a stop start folded, and so does each list of sources. Matched only leaves
// out the signals the catalog has no entry for. ⌘/Ctrl+C copies the focused item's path, and so does the button a
// pointer finds on each item. This module and its stylesheet load just after the tabs' panels, with the reading code.
import type { ResponseDecision } from "@pwngh/decline";
import { useId, useLayoutEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { useCopy } from "../components/copy.tsx";
import { highlightCode } from "./code.ts";
import { linesOf } from "./outcome.ts";
import type { Trace } from "./provenance.tsx";
import type { DecisionView } from "./types.ts";
import "../styles/json.css";

const VIEWS = ["Tree", "Raw"] as const;
/** The JSON view chosen last, kept in memory for the next result, as the Code tab keeps its language. */
let chosen: (typeof VIEWS)[number] = "Tree";

/**
 * The library's output, as it returned it. Either way it shows, Copy writes the JSON, and the tree's paths give their
 * notice in the same place. With Scrub PII on, the copy writes `"•••"` for each value the library echoed as unknown
 * that the strict rule refuses, and says how many. The output is not translated: page translation would send its text,
 * which may hold such a value, away.
 */
export default function JsonView({ view, trace }: { view: DecisionView; trace: Trace }) {
  const [shown, setShown] = useState(chosen);
  const [copy, status] = useCopy();
  const name = useId();
  const { result } = view;
  const json = JSON.stringify(result, null, 2);
  const echoes = trace.scrub && "report" in result ? (view.echoes ?? []) : [];
  let copied: [string, string] = [json, "decide() result copied."];
  if (echoes.length) {
    const masked = structuredClone(result) as ResponseDecision;
    for (const i of echoes) (masked.report.signals[i]!.result as { code: string }).code = "•••";
    copied = [JSON.stringify(masked, null, 2), `decide() result copied with ${echoes.length} ${echoes.length > 1 ? "values" : "value"} masked by Scrub PII.`];
  }
  // The signals that set the primary outcome or a stop, whose branches the tree opens.
  const deciding = useMemo(() => {
    const { lines, primary } = linesOf(view);
    const main = lines.findIndex(({ entry }) => primary && entry?.field === primary.field && entry.code === primary.code);
    return new Set([main, ...("stops" in result ? result.stops.map((stop) => stop.signalIndex) : [])]);
  }, [view, result]);
  return (
    <div translate="no">
      <div className="json-view" role="radiogroup" aria-label="JSON view">
        {VIEWS.map((one) => (
          <label key={one}>
            <input type="radio" name={name} checked={one === shown} onChange={() => setShown((chosen = one))} />
            {one}
          </label>
        ))}
      </div>
      <div className="code-block">
        <div className="code-head">
          <span>decide() result</span>
          <button type="button" className="copy" aria-label="Copy decide() result" onClick={() => copy(...copied)}>
            Copy
          </button>
        </div>
        {shown === "Raw" ? (
          <pre>
            <code dangerouslySetInnerHTML={{ __html: highlightCode(json, "JSON") }} />
          </pre>
        ) : (
          <JsonTree value={result} deciding={deciding} fold={trace.fold} onCopy={(path) => copy(path, "Path copied.")} />
        )}
        {status}
      </div>
    </div>
  );
}

export interface JsonTreeProps {
  value: unknown;
  /** The signals that set the primary outcome or a stop. */
  deciding: Set<number>;
  /** Counts the Esc presses that close what the receipt has open. Each one puts the tree back as it first was. */
  fold: number;
  onCopy(path: string): void;
}

interface Row {
  path: string;
  key: string;
  value: unknown;
  level: number;
  size: number;
  at: number;
  parent: string;
  /** The signal the item is part of, which a pointer over it marks in the box and the chips. */
  signal?: number;
}

const SIGNALS = "$.report.signals";
const isObject = (value: unknown): value is object => typeof value === "object" && value !== null;
const entries = (value: object): [string | number, unknown][] => (Array.isArray(value) ? value.map((item, i) => [i, item]) : Object.entries(value));
/** An object or array with something in it, which opens and closes. */
const branches = (value: unknown) => isObject(value) && Object.keys(value).length > 0;
/** A child's JSONPath: `$.report.signals[0]`, with a key that is no identifier quoted in brackets. */
const child = (path: string, key: string | number) =>
  typeof key === "number" ? `${path}[${key}]` : /^[A-Za-z_$][\w$]*$/.test(key) ? `${path}.${key}` : `${path}[${JSON.stringify(key)}]`;
const typeOf = (value: unknown) => (value === null ? "null" : Array.isArray(value) ? "array" : typeof value);

export function JsonTree({ value, deciding, fold, onCopy }: JsonTreeProps) {
  // The branches open at first: all but the signals that decide nothing and the lists of sources.
  const start = useMemo(() => {
    const open = new Set<string>();
    const walk = (node: unknown, path: string, key: string | number, parent: string) => {
      if (!isObject(node)) return;
      if (key !== "sources" && (parent !== SIGNALS || deciding.has(key as number))) open.add(path);
      for (const [name, item] of entries(node)) walk(item, child(path, name), name, path);
    };
    walk(value, "$", "", "");
    return open;
  }, [value, deciding]);
  // What the person opened, closed and left out. Esc and another result put the tree back as it first was.
  const [state, setState] = useState({ fold, value, open: null as Set<string> | null, matched: false });
  let { open: opened, matched } = state;
  if (state.fold !== fold || state.value !== value) {
    opened = null;
    matched = false;
    setState({ fold, value, open: null, matched: false });
  }
  const open = opened ?? start;
  const changed = !!opened || matched;
  const update = (next: Set<string>, only = matched) => setState({ fold, value, open: next, matched: only });
  const toggle = (path: string) => {
    const next = new Set(open);
    if (!next.delete(path)) next.add(path);
    update(next);
  };

  const rows = useMemo(() => {
    const out: Row[] = [];
    const walk = (node: object, path: string, level: number, signal?: number) => {
      let items = entries(node);
      if (matched && path === SIGNALS) items = items.filter(([, item]) => isObject(item) && "result" in item && isObject(item.result) && "sources" in item.result);
      items.forEach(([key, item], i) => {
        const at = child(path, key);
        const part = path === SIGNALS ? (key as number) : signal;
        out.push({ path: at, key: String(key), value: item, level, size: items.length, at: i + 1, parent: path, signal: part });
        if (branches(item) && open.has(at)) walk(item as object, at, level + 1, part);
      });
    };
    if (isObject(value)) walk(value, "$", 1);
    return out;
  }, [value, open, matched]);

  // The item that takes Tab, and that a key moves focus to.
  const [focus, setFocus] = useState("");
  const current = rows.find((row) => row.path === focus) ?? rows[0];
  const tree = useRef<HTMLDivElement>(null);
  const moved = useRef(false);
  useLayoutEffect(() => {
    if (!moved.current) return;
    moved.current = false;
    tree.current?.querySelector<HTMLElement>('[tabindex="0"]')?.focus();
  });
  const go = (path?: string) => {
    if (path === undefined) return;
    moved.current = true;
    setFocus(path);
  };

  function onKey(event: KeyboardEvent) {
    if (!current) return;
    const { key } = event;
    const index = rows.indexOf(current);
    const branch = branches(current.value);
    if ((event.metaKey || event.ctrlKey) && key.toLowerCase() === "c") {
      // With text selected, the keys copy the text, as anywhere else.
      if (String(getSelection())) return;
      onCopy(current.path);
    } else if (key === "Escape") {
      // The inspector puts a changed tree back as it first was, so focus goes to the nearest item that stays.
      if (!changed) return;
      const byPath = new Map(rows.map((row) => [row.path, row]));
      const stays = (row: Row) => {
        for (let path = row.parent; path !== "$"; path = byPath.get(path)!.parent) if (!start.has(path)) return false;
        return true;
      };
      let row = current;
      while (!stays(row)) row = byPath.get(row.parent)!;
      // The key goes on to the inspector, which does the rest.
      return go(row.path);
    } else if (key === "ArrowDown" || key === "ArrowUp" || key === "Home" || key === "End") {
      go(rows[{ ArrowDown: index + 1, ArrowUp: index - 1, Home: 0, End: rows.length - 1 }[key]]?.path);
    } else if (key === "ArrowRight") {
      if (!branch) return;
      if (!open.has(current.path)) toggle(current.path);
      else go(rows[index + 1]?.path);
    } else if (key === "ArrowLeft") {
      if (branch && open.has(current.path)) toggle(current.path);
      else if (current.level > 1) go(current.parent);
    } else if (key === "Enter") {
      if (branch) toggle(current.path);
    } else if (key === "*") {
      update(new Set([...open, ...rows.filter((row) => row.parent === current.parent && branches(row.value)).map((row) => row.path)]));
    } else return;
    event.preventDefault();
  }

  return (
    // A changed tree counts as open, so the inspector's first Esc puts it back.
    <div className={changed ? "json-tree-view is-open" : "json-tree-view"}>
      <button type="button" className="tree-matched" aria-pressed={matched} onClick={() => update(open, !matched)}>
        Matched only
      </button>
      <div ref={tree} className="json-tree" role="tree" aria-label="decide() result" onKeyDown={onKey}>
        {rows.map((row) => {
          const branch = branches(row.value);
          const size = isObject(row.value) ? Object.keys(row.value).length : 0;
          return (
            <div
              key={row.path}
              role="treeitem"
              aria-level={row.level}
              aria-setsize={row.size}
              aria-posinset={row.at}
              aria-expanded={branch ? open.has(row.path) : undefined}
              tabIndex={row === current ? 0 : -1}
              data-signal={row.signal}
              // Focus that arrives another way, such as from a screen reader, moves the keys' place too.
              onFocus={() => setFocus(row.path)}
              onClick={() => {
                go(row.path);
                if (branch) toggle(row.path);
              }}
            >
              <span className="tree-key">{row.key}</span>
              {branch ? (
                <span className="tree-size">{Array.isArray(row.value) ? `[${size}]` : `{${size}}`}</span>
              ) : (
                <span className={typeof row.value === "string" ? "tok-string" : "tok-constant"}>{JSON.stringify(row.value)}</span>
              )}
              <span className="tree-type">{typeOf(row.value)}</span>
              {/* A pointer's way to copy the path. The keyboard's is ⌘/Ctrl+C. */}
              <button
                type="button"
                className="tree-copy"
                tabIndex={-1}
                aria-hidden="true"
                onClick={(event) => {
                  event.stopPropagation();
                  onCopy(row.path);
                }}
              >
                Copy path
              </button>
            </div>
          );
        })}
      </div>
    </div>
  );
}
