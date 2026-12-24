// What the inspector shows. The homepage's examples are made when the site is built. Pasted input is
// read in the browser by routes/inspect.ts. Both produce these shapes, so one view renders either.
import type { BaseAction, CardStatus, Decision, Reason, ResponseDecision } from "@pwngh/decline";
import type { Leaf } from "./locate.ts";
import type { Read } from "./read.ts";
import type { Kept } from "./scrub.ts";

/** The arguments decide() received, without the response body. */
export interface DecideCall {
  processor: string;
  operation?: string;
  api?: string;
  field?: string;
  code?: string;
}

export interface DecisionView {
  kind: "decision";
  call: DecideCall;
  /** decide() output, exactly as the library returned it. */
  result: ResponseDecision | Decision;
  provider: { name: string; slug: string };
  /**
   * How the operation was found: chosen, detected by its keys or the only one whose fields match. An
   * example shown as built says so instead.
   */
  found: "example" | "chosen" | "detected" | "fields" | "code" | "load" | "link" | "nested" | "part";
  /**
   * A catalog row loaded from search or Side by side, or a receipt's link: the text the box takes, the
   * operation that reads it, and how the receipt and the status name the row or the link.
   */
  loaded?: { text: string; operation: string; scope: string; status: string };
  /** The Side by side pair on the homepage whose codes mean what this decision says, by its place there. */
  pair?: number;
  /** The object inside the text that was read: a documented wrapper's, or a part someone chose. */
  via?: Via;
  /** Objects inside a response the library did not recognize that read as responses of their own. */
  parts?: Part[];
  /** What reading the text took beyond plain JSON, such as a trailing comma or closed brackets. */
  repairs?: Repair[];
  /** Where each value the decision read sits in the text, for a response read as JSON. */
  sources?: SignalSource[];
  /** The text the view was read from, to tell when the box no longer holds it. */
  stamp?: TextStamp;
  /** The smallest response that decides exactly as the receipt does, for the Code tab to write into its call. */
  reproduction?: Reproduction;
  /** What Copy link writes: field names and catalog codes only. A decision with no catalog code has none. */
  share?: ShareSpec;
  /** What Copy note writes, in parts. An example's is made when Copy note is pressed, so the page does not carry it. */
  note?: NoteParts;
  /** What the box shows once focus leaves it, for a response read as JSON. */
  settle?: Settle;
  /**
   * The signals whose value the library echoed as unknown and that fail the strict rule. With Scrub PII on,
   * Copy decide() result writes `"•••"` in their place.
   */
  echoes?: number[];
  /** The signals whose value the catalog does not have for their field, with the codes nearest it. */
  unknown?: UnknownSignal[];
  /** Beside those, catalog fields that hold a value no signal was read from. */
  unmapped?: UnmappedKey[];
  /** The tab a shared link opens on. */
  tab?: Tab;
  /** Says a shared link was made with another catalog than this page's. */
  madeWith?: string;
}

export type Tab = "Summary" | "JSON" | "Code";

/** Copies text, or writes it some other way, and says what was copied. */
export type Copy = (text: string, done: string, write?: () => Promise<void>) => void;

/**
 * What a receipt's link holds: the provider, then the operation whose fields decide alone as the receipt
 * does, or else the API whose catalog rows they are, each field with its catalog code (8.1 of the spec).
 */
export interface ShareSpec {
  mode: "response" | "rows";
  processor: string;
  operation?: string;
  api?: string;
  items: { field: string; code: string; index?: number }[];
  /** The fields read that the link leaves out: values without a catalog code, and any past 32. */
  omitted: number;
  /** The response's outcome was unresolved, so none of its rows is offered as the outcome. */
  unresolved?: boolean;
  /** The catalog version that decided the view. */
  version: string;
}

/**
 * What Copy note writes, in parts: the headline, the primary code and where it was read, a line for each band,
 * the next step, the fields read and the catalog's version. Catalog text, the site's own wording, field names
 * and catalog codes only, never a value that is not a catalog code.
 */
export interface NoteParts {
  headline: string;
  code?: string;
  /** `Provider / operation`, or `Provider · api / field` for one field. */
  scope: string;
  bands: string[];
  next?: string;
  /** At most six fields read, each with its catalog code and reason, or named alone without one. */
  read: string[];
  /** The fields read past the six. */
  more: number;
  version: string;
}

export interface Reproduction {
  /** Only field names, codes the catalog maps or that pass the strict rule, blanks and operation literals. */
  response: Record<string, unknown>;
  /** It needed a literal from operations.json besides the signals' own values. */
  literals: boolean;
}

/**
 * The object inside the text a decision was read from, and how the receipt and the status say so. Its path
 * names only words from the vocabulary, and a part is named by its line, never by its keys.
 */
export interface Via {
  /** Such as `$.subject.subscription.transactions[0]`, with any key outside the vocabulary as `*`. */
  path: string;
  line: number;
  /** The receipt's note: "Read from subject.subscription.transactions[0]." or "Read from the object at line 12." */
  note: string;
  /** What the status says first: "Read from transactions[0]. " */
  status: string;
  /** The ticket's scope: "Detected · transaction" or "Part · transaction". */
  scope: string;
}

/** An offer to read an object inside an unrecognized response, or all of an array's, by a canonical path. */
export interface Part {
  path: string;
  /** "Read the object at line 12 as Braintree / transaction" or "Read all 2 as events". */
  label: string;
}

/** Where the value of one of a decision's signals sits in the text it was read from. */
export interface SignalSource {
  /** The signal's place in the decision's report. */
  signal: number;
  /** The path into the text, with any key outside the vocabulary as `*`. Copy path copies it. */
  path: string;
  /** The same path from the object the response was read from, as chips and Why panels show it. */
  local: string;
  key: Span;
  /** The value, without the quotes around a string. */
  value: Span;
}

/**
 * A row of the box's settled view in Matched only: a line holding a value read, a line that opens or closes an
 * object around one, or a fold row for a run of other lines. A signal's line names it, so hover marks its chip.
 */
export interface OutlineLine {
  line: number;
  kind: "matched" | "ancestor" | "close" | "fold";
  signal?: number;
  /** The run of lines a fold row stands for, with up to three keys of its outermost level, each once, and how many more it has. */
  fold?: { from: number; to: number; keys: string[]; more: number };
}

/** The settled view of the text a read was made from: what marks.tsx works out its rows in Matched only and what Scrub PII masks from. */
export interface Settle {
  stamp: TextStamp;
  /**
   * The reading, its values that are no object or array, those the reads used, and `processor operation` as the menu
   * has it, whose fields Scrub PII does not count as personal. A function gives them, so the view's own data holds
   * no key or value pasted, as a copy of it would show.
   */
  cover(): { read: Read; leaves: Leaf[]; kept: Kept[]; operation?: string };
}

/** A catalog code near a value the catalog does not have, with its reason, next step and row. */
export interface Sibling {
  code: string;
  reason: string;
  action: string;
  rowId: string;
  /** How it is near: spelt within an edit or two, or the nearest code, or range end, below or above. */
  why: "spelling" | "numeric" | "range";
  /** Edits for spelling, how far apart as numbers otherwise. */
  distance: number;
}

/** A signal whose value the catalog does not have: its field, its scope, its line and the codes near it. Never the value. */
export interface UnknownSignal {
  signal: number;
  field: string;
  /** `processor|api|field`. */
  scope: string;
  line?: number;
  nearest: Sibling[];
}

/** A key, the last part of one of the provider's catalog fields, whose value no signal was read from. Never the value. */
export interface UnmappedKey {
  key: string;
  line: number;
  readBy: { provider: string; api: string; field: string }[];
}

/** The length and FNV-1a hash of a text. */
export interface TextStamp {
  length: number;
  hash: number;
}

/** What a value read is to its decision: the primary, a band's, another code, a value not in the catalog, or no code. */
export type MarkKind = "primary" | "stop" | "other" | "unknown" | "invalid";

/** A place in the box's text, with the 1-based line and column of its start. */
export interface Span {
  start: number;
  end: number;
  line: number;
  column: number;
}

export type RepairKind =
  | "bom"
  | "comment"
  | "trailing-comma"
  | "single-quote"
  | "python-literal"
  | "unquoted-key"
  | "http-headers"
  | "curl"
  | "log-prefix"
  | "quoted-code"
  | "closed-brackets";

/** One kind of repair, how often it was needed and on which lines. */
export interface Repair {
  kind: RepairKind;
  count: number;
  lines: number[];
}

/** Where JSON stops being readable, named by line, column and kinds of token, never by its text. */
export interface ParseError {
  line: number;
  column: number;
  offset: number;
  /** Such as "a comma or a closing brace". */
  expected: string;
  found: "a letter" | "a digit" | "a string" | "a symbol" | "the end of the text";
  /** Brackets still open at the end of the text. */
  open: number;
  /** Closing them, without a member cut off part way, leaves at least one member to read. */
  closable: boolean;
}

/** One catalog row a code or a field and value could be. */
export interface Match {
  /** The row's id on its provider page, as in rowId(). */
  id: string;
  processor: string;
  provider: string;
  slug: string;
  api: string;
  field: string;
  code: string;
  reason: Reason;
  action: BaseAction;
  card: CardStatus;
}

export interface MatchesView {
  kind: "matches";
  parts?: Part[];
  /** True when the input was a bare code rather than a field and value. */
  bare: boolean;
  /** True for the rows a link names. */
  shared?: boolean;
  /** What the list says above its rows, where that is not one of the usual lines. */
  intro?: string;
  /** True for a link to a response whose outcome was unresolved: no row is picked for the person. */
  unresolved?: boolean;
  /**
   * For a response the library did not recognize, how many of its values have rows. Above one, the
   * rows are fields the response carries together, not candidates for one value.
   */
  values?: number;
  /** True when a key matched under parents its field does not have, as in a logged request. */
  elsewhere?: boolean;
  matches: Match[];
  /** For a response read as JSON, what the box shows once focus leaves it, with the codes matched kept. */
  settle?: Settle;
}

/** Text that opens like JSON and cannot be read as it stands. */
export interface InvalidView {
  kind: "invalid";
  error: ParseError;
  repairs: Repair[];
}

/** The response fits more than one operation. */
export interface ChoiceView {
  kind: "choose";
  parts?: Part[];
  operations: { value: string; label: string }[];
}

export interface MessageView {
  kind: "message";
  text: string;
  /** Why there is no result, one reason for each text. */
  reason: MessageReason;
  /** Text to offer to code search, when the input was a word or phrase. */
  search?: string;
  /** The catalog code one edit away from a typed code, and how many fields have it. */
  near?: { code: string; fields: number };
  /** The catalog did not load, so the same input can be tried again. */
  retry?: boolean;
  parts?: Part[];
}

export type MessageReason =
  | "empty"
  | "too-long"
  | "catalog"
  | "offline"
  | "refused"
  | "misfit"
  | "no-match"
  | "no-fields"
  | "bare-code"
  | "choose-operation"
  | "unknown-operation"
  | "unknown-row"
  | "old-link"
  | "invalid-link"
  | "newer-link"
  | "stops-early"
  | "invalid-json";

/** One response of several pasted together: where it sits, what it says and whether it has a stop. */
export interface EventView {
  /** The code the event's receipt is headed by, such as "2001". */
  label: string;
  /** What the status says once it is chosen: "Event 2 of 4: Do not honor". */
  status: string;
  /** The event's place in the text. */
  at: Span;
  /** How many bands the event's receipt has. */
  stops: number;
  view: DecisionView | MessageView;
}

/** Several responses pasted together: a list of them, one per line, or the ones an unrecognized response holds. */
export interface BatchView {
  kind: "batch";
  shape: "array" | "ndjson" | "nested";
  events: EventView[];
  /** How many there were, of which the first 50 are events. */
  total: number;
  /** What the status says of the batch: "4 events. Event 1: Insufficient funds". */
  status: string;
  stamp: TextStamp;
  /** What the box shows once focus leaves it: the values of every event, and what Scrub PII masks around them. */
  settle?: Settle;
}

export type InspectorView = DecisionView | MatchesView | ChoiceView | MessageView | InvalidView | BatchView;

/** A view read in the browser, with the number of the submission it answers, so a late one can be dropped. */
export type Answer = InspectorView & { ticket: number };

/** An example response the homepage can show without loading the catalog. */
export interface Example {
  id: string;
  label: string;
  /** The response, as the box shows it. */
  text: string;
  /** The operation menu's value, `processor operation`. */
  operation: string;
  /** Its read, without a settled view: every value an example holds is a catalog code. */
  view: Omit<DecisionView, "settle">;
}

/** Code for the Code tab, highlighted when the site is built, with placeholders for the call. */
export interface CallTemplates {
  response: Record<Language, string>;
  field: Record<Language, string>;
}

export type Language = "JavaScript" | "Python" | "PHP";
export const LANGUAGES: Language[] = ["JavaScript", "Python", "PHP"];
