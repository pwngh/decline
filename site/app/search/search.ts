// Code search runs in the browser over search-index.json. Queries never leave the tab.
import type { Audience, BaseAction, CardStatus, ErrorKind, Reason } from "@pwngh/decline";
import { label, rowId } from "../content/catalog.ts";
import { to } from "../site.ts";

/** One code, as the provider pages list it. */
export type IndexRow = [
  code: string,
  reason: Reason,
  meaning: string,
  action: BaseAction,
  audience: Audience,
  kind: ErrorKind,
  card: CardStatus,
];

export interface SearchIndex {
  dataVersion: string;
  /** `processor|api|field`, with the provider's name and page. */
  scopes: Record<string, [name: string, path: string]>;
  entriesByScope: Record<string, IndexRow[]>;
  /** Documentation that a query can find: title, address and the words that find it. */
  guides: [title: string, path: string, terms: string][];
}

export interface SearchRecord {
  processor: string;
  api: string;
  field: string;
  code: string;
  reason: Reason;
  meaning: string;
  action: BaseAction;
  audience: Audience;
  kind: ErrorKind;
  card: CardStatus;
  /** The provider's name and page. */
  display: string;
  path: string;
  /** The row's id on its provider page. */
  anchor: string;
  codeWords: string;
  reasonWords: string;
  meaningWords: string;
}

export interface LoadedIndex {
  records: SearchRecord[];
  guides: SearchIndex["guides"];
  dataVersion: string;
}

/** Lowercase, with underscores, hyphens and runs of spaces as single spaces. */
export function words(value: string) {
  return value.toLowerCase().replace(/[_\s-]+/g, " ").trim();
}

function unpack(index: SearchIndex): LoadedIndex {
  const records = Object.entries(index.entriesByScope).flatMap(([scope, rows]) => {
    const [processor = "", api = "", field = ""] = scope.split("|");
    const [display, path] = index.scopes[scope]!;
    return rows.map(([code, reason, meaning, action, audience, kind, card]) => ({
      processor,
      api,
      field,
      code,
      reason,
      meaning,
      action,
      audience,
      kind,
      card,
      display,
      path,
      anchor: rowId(processor, api, field, code),
      codeWords: words(code),
      reasonWords: words(reason),
      meaningWords: words(meaning),
    }));
  });
  return { records, guides: index.guides, dataVersion: index.dataVersion };
}

let request: Promise<LoadedIndex> | undefined;

/** Fetches the index once per page. A failed request is forgotten, so Retry asks again. */
export function loadIndex() {
  request ??= fetch(to("search-index.json"))
    .then((response) => {
      if (!response.ok) throw new Error(`search-index.json: ${response.status}`);
      return response.json() as Promise<SearchIndex>;
    })
    .then(unpack)
    .catch((error: unknown) => {
      request = undefined;
      throw error;
    });
  return request;
}

const FILTERS = /(?:^|\s)(processor|api|field|reason|baseAction|audience|errorKind|cardStatus):(?:"([^"]+)"|(\S+))/gi;

type FilterKey = "processor" | "api" | "field" | "reason" | "baseaction" | "audience" | "errorkind" | "cardstatus";

function filterValue(record: SearchRecord, key: FilterKey): string {
  switch (key) {
    case "baseaction":
      return record.action;
    case "errorkind":
      return record.kind;
    case "cardstatus":
      return record.card;
    default:
      return record[key];
  }
}

/** Splits `processor:stripe lost card` into its filters and the remaining text. */
export function parseQuery(query: string) {
  const filters: [FilterKey, string][] = [];
  const text = query
    .replace(FILTERS, (_, key: string, quoted?: string, plain?: string) => {
      filters.push([key.toLowerCase() as FilterKey, (quoted ?? plain ?? "").toLowerCase()]);
      return " ";
    })
    .trim()
    .replace(/^(["'])(.*)\1$/, "$2");
  return { text, filters };
}

/**
 * Lower ranks come first: the exact code, the code in another case, a whole code or reason, the start
 * of a code, then words in a reason or meaning. A number matches only as a whole code.
 */
function rank(record: SearchRecord, text: string, needle: string) {
  if (!text || record.code === text) return 0;
  if (/^[+-]?[0-9]+$/.test(text)) return -1;
  if (record.code.toLowerCase() === text.toLowerCase()) return 1;
  if (record.codeWords === needle || record.reasonWords === needle) return 2;
  if (record.codeWords.startsWith(needle)) return 3;
  if (record.reasonWords.includes(needle) || record.meaningWords.includes(needle)) return 4;
  return -1;
}

export interface Results {
  matches: SearchRecord[];
  /** Said above the results when the same code means different things. */
  warning: string;
  /** The query to put in a shared link, spelled as the catalog spells it. Empty when nothing can be shared. */
  share: string;
}

export function search(records: SearchRecord[], query: string): Results {
  const { text, filters } = parseQuery(query);
  const needle = words(text);
  const groups: SearchRecord[][] = [[], [], [], [], []];
  if (filters.length || needle) {
    for (const record of records) {
      if (!filters.every(([key, value]) => filterValue(record, key).toLowerCase() === value)) continue;
      const position = rank(record, text, needle);
      if (position >= 0) groups[position]!.push(record);
    }
  }
  const matches = groups.flat();
  const exact = text ? [...groups[0]!, ...groups[1]!] : [];
  let warning = "";
  if (new Set(exact.map(({ reason }) => reason)).size > 1) warning = "Meaning depends on the processor, API and field.";
  else if (new Set(exact.map(({ action }) => action)).size > 1) warning = "Same reason, different next steps.";

  // A shared link repeats only catalog spellings, never the text someone typed.
  let share = "";
  const sample = matches.find((r) => !text || r.codeWords === needle || r.reasonWords === needle);
  if (sample && !/[\r\n\t]/.test(text)) {
    const terms = filters.map(([key]) => {
      const value = filterValue(sample, key);
      return `${key}:${/\s/.test(value) ? `"${value}"` : value}`;
    });
    if (text) terms.push(sample.codeWords === needle ? sample.code : sample.reason);
    share = terms.join(" ");
  }
  return { matches, warning, share };
}

const STEPS: Partial<Record<BaseAction, string>> = {
  ask_new_card: "Ask for a different card",
  ask_new_bank: "Ask for another bank account",
  stop: "Stop the attempt",
  stop_recurring: "Stop affected recurring payments",
  treat_as_dispute: "Treat as a dispute",
  no_action: "No action indicated",
};

/** A short next step for a result line, including what to do with a saved card. */
export function nextStep({ action, card }: Pick<SearchRecord, "action" | "card">) {
  const step = STEPS[action] ?? label(action);
  if (card === "retire") return `${step} · Retire card`;
  if (card === "reverify" && action !== "reverify_card") return `${step} · Reverify card`;
  return step;
}

/** True when the next step ends something: the attempt, a series of payments, transfers or the card. */
export function isRisk({ action, card }: Pick<SearchRecord, "action" | "card">) {
  return card === "retire" || action === "stop" || action === "stop_recurring" || action === "pause_customer_transfers";
}

/** One line for a ticket. It holds catalog values only. */
export function summary(record: SearchRecord, url: string) {
  const terms = [
    record.display,
    record.api,
    `${record.field}=${JSON.stringify(record.code)}`,
    record.reason,
    `Next step: ${record.action}`,
    `Error kind: ${record.kind}`,
  ];
  if (record.card !== "unknown") terms.push(`Card status: ${record.card}`);
  terms.push(url);
  return terms.join(" · ");
}

/** A code as a comparison names it: the provider's name, the API, the field and the code. */
export type Named = Pick<SearchRecord, "display" | "api" | "field" | "code">;

/** The shortest name that tells this code apart from the others being compared. */
export function pickLabel(record: Named, picks: Named[]) {
  const full = [record.display, record.api, record.field, record.code].join(" ");
  const peers = picks.filter((other) => other !== record && other.display === record.display && other.code === record.code);
  const names = [
    (r: Named) => r.display,
    (r: Named) => r.field.split(".").pop(),
    (r: Named) => r.api,
    (r: Named) => r.field,
  ];
  const distinct = names.find((name) => peers.every((other) => name(other) !== name(record)));
  return { short: distinct ? `${distinct(record)} ${record.code}` : full, full };
}

/** The address of the comparison page for these rows. */
export function comparisonPath(anchors: string[]) {
  return to(`compare/?${new URLSearchParams(anchors.map((anchor) => ["compare", anchor]))}`);
}
