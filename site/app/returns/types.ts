// What the returns builder hands the pages: each function's examples, with the same call in every language it has.
import type { CodeBlock } from "../components/code.tsx";
import type { JsonBlock } from "../components/json-view.tsx";
import type { Choice } from "../language.ts";

export const FUNCTIONS = ["lookup", "inspect", "inspectBatch", "detectAndInspect", "decide", "processors"] as const;
export type FunctionName = (typeof FUNCTIONS)[number];

/**
 * One status of an HTTP call: what the route answers, with the body the server sent. The example's own
 * status has no block: its body is the shared result that lists HTTP.
 */
export interface Status {
  title: string;
  ok: boolean;
  note?: string;
  block?: JsonBlock;
}

/** One language's panel: the call, and for HTTP the route and its statuses. */
export interface Sample {
  choice: Choice;
  code: CodeBlock;
  route?: { method: string; path: string };
  statuses?: Status[];
}

/** What every panel of a language starts with, sent once per page. */
export interface CallSetup {
  /** The install line of each client library. */
  install: Partial<Record<Choice, CodeBlock>>;
  /** How each MCP client adds the server. */
  clients: { client: string; block: CodeBlock }[];
  /** The self-hosted API's address in the curl calls. */
  api: string;
}

export interface ReturnExample {
  id: string;
  tab: string;
  about: string;
  /** The call as a JavaScript expression. */
  input: string;
  samples: Sample[];
  /** The result each language prints, shared by the languages that print the same. HTTP has its own. */
  results: { for: Choice[]; block: JsonBlock }[];
}

/** Text in which `backticks` mark code, and a link to a part of the API Reference, by its id. */
export type Prose = (string | { text: string; anchor: string })[];

export interface FunctionReturns {
  name: FunctionName;
  anchor: string;
  /** Name, type and meaning of each returned field. */
  rows: [name: string, type: string, meaning: string][];
  /** What the table leaves to another function's. */
  intro?: Prose;
  examples: ReturnExample[];
  /** What the examples leave out, and where their data came from. */
  notes: Prose[];
}

