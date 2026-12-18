// Each function's examples, run through the library when the site is built, with the same call in every language
// it has and what each program prints for it. Every result shown is the library's own output.
import type { CodeBlock } from "../components/code.tsx";
import type { JsonBlock, JsonSegment } from "../components/json-view.tsx";
import { highlight } from "../highlight.server.ts";
import { installCommand } from "../markdown.server.ts";
import type { Choice } from "../language.ts";
import { calls, MCP_CLIENTS, type CallCode } from "./calls.server.ts";
import examples from "./examples.json";
import { folds } from "./fold.ts";
import { cli, http, mcp, type Answer, type Exchange } from "./programs.server.ts";
import { run, type Call } from "./run.ts";
import type { CallSetup, FunctionName, FunctionReturns, ReturnExample, Sample } from "./types.ts";

/** JSON on one line, with a space after each colon and comma, as Python's json.dumps writes it. */
export function inline(value: unknown) {
  return JSON.stringify(value, null, 1)
    .replace(/(?<=[[{])\n\s*|\n\s*(?=[\]}])/g, "")
    .replace(/\n\s*/g, " ");
}

interface BlockOptions {
  /** Paths to fold, such as `report`. Long values that repeat one in view fold too. */
  fold?: readonly string[];
  /** Paths that must stay in view while the folds are closed. */
  answer?: readonly string[];
  /** The examples.json id, for a function's example. */
  example?: string;
}

/** A result for `JsonView`: the library's JSON, highlighted once and cut into lines and folds. */
export function jsonBlock(label: string, value: unknown, { fold = [], answer = [], example }: BlockOptions = {}): JsonBlock {
  const { layout, segments } = folds(value, fold, answer);
  if (layout.lines.length > 999) throw new Error(`${label} has ${layout.lines.length} lines; line numbers fit 999`);
  const html = highlight(layout.text, "json").split("\n");
  if (html.length !== layout.lines.length) throw new Error(`${label}: the highlighter changed the line count`);
  const plain: string[] = [];
  const cut: JsonSegment[] = segments.map((segment) => {
    if ("lines" in segment) {
      const [from, to] = segment.lines;
      plain.push(...layout.lines.slice(from - 1, to));
      return { lines: html.slice(from - 1, to) };
    }
    const { line, from, to, path, same } = segment.fold;
    plain.push(...layout.lines.slice(line - 1, to));
    return { fold: { path, summary: html[line - 1]!, hidden: html.slice(from - 1, to), ...(same ? { same } : {}) } };
  });
  if (plain.join("\n") !== layout.text) throw new Error(`${label}: the folds lost lines`);
  return { label, ...(example ? { example } : {}), segments: cut };
}

// The checks read plain JSON.
type Value = Record<string, any>;

/** What each example must still show, so a catalog change can't quietly empty a tab. */
const CHECKS: Record<string, [string, (value: Value) => boolean]> = {
  "decide/resolved-with-stop": ["a primary action and a stop", (v) => typeof v.primaryDecision?.action === "string" && v.stops.length >= 1],
  "decide/unresolved-with-stop": ["no primary decision and a stop", (v) => v.primaryDecision === null && v.stops.length >= 1],
  "decide/error": ["operation_required", (v) => v.error === "operation_required"],
  "decide/single-field-matched": ["an action that context could change", (v) => typeof v.action === "string" && v.wouldChangeWith.length >= 1],
  "decide/single-field-unmapped": ["an unknown code without its code", (v) => v.reason === "unknown" && !("code" in v)],
  "lookup/matched": ["a base action", (v) => "baseAction" in v],
  "lookup/code-range": ["a code range", (v) => "codeRange" in v],
  "lookup/sandbox-tested": ["a sandbox test", (v) => "tested" in v],
  "lookup/unmapped": ["an unknown code with its code", (v) => v.reason === "unknown" && "code" in v],
  "lookup/invalid-input": ["invalid_input", (v) => v.error === "invalid_input"],
  "inspect/matched": ["a primary entry, a signal index and a sandbox test", (v) =>
    v.primary !== null && v.signals.some((signal: Value) => "index" in signal) &&
    v.signals.some((signal: Value) => "tested" in signal.result)],
  "inspect/unmapped-signal": ["an unknown signal", (v) => v.signals.some((signal: Value) => signal.result.reason === "unknown")],
  "inspect/operation-required": ["operation_required", (v) => v.error === "operation_required"],
  "inspectBatch/batch": ["an inspection and an error", (v) => Boolean(v[0]?.primary) && Boolean(v[1]?.error)],
  "detectAndInspect/detected": ["a detected operation", (v) => "detectedOperation" in v],
  "detectAndInspect/ambiguous": ["ambiguous_operation", (v) => v.error === "ambiguous_operation"],
  "detectAndInspect/unrecognized": ["unrecognized_operation", (v) => v.error === "unrecognized_operation"],
  "processors/nacha": ["code patterns", (v) => "codePatterns" in v],
  "http-decide-unknown": ["decide()'s result without its code", (v) => {
    const { code: _, ...rest } = run({ ...examples.shapes.find(({ id }) => id === "http-decide-unknown")!, transport: false } as Call) as Value;
    return JSON.stringify(v) === JSON.stringify(rest);
  }],
};

function checked(entry: Call & { tab?: string }, value: unknown) {
  const check = CHECKS[entry.id];
  if (!check) throw new Error(`Example "${entry.tab ?? entry.id}" in site/app/returns/examples.json has no check`);
  if (!check[1](value as Value)) {
    throw new Error(`Example "${entry.tab ?? entry.id}" in site/app/returns/examples.json no longer shows ${check[0]}`);
  }
  return value;
}

const ANCHORS: Record<FunctionName, string> = {
  lookup: "lookup", inspect: "inspect", inspectBatch: "inspect-batch", detectAndInspect: "detect-and-inspect",
  decide: "decide", processors: "processors",
};

interface Example extends Call {
  tab: string;
  about: string;
  fold?: string[];
  answer: string[];
}

const count = (run({ id: "processors", call: "processors" }) as unknown[]).length;

const shell = (label: string, code: string): CodeBlock => ({ label, html: highlight(code, "shellscript") });

/** Folds and answers that name paths of the library's result, moved to where a program's output keeps them. */
function moved(paths: readonly string[] | undefined, value: unknown) {
  const exists = (path: string) => folds(value).layout.paths.has(path);
  return (paths ?? []).map((path) => (exists(path) ? path : `results.${path}`)).filter(exists);
}

function title(status: number, body: Value) {
  const name = typeof body.error === "string" ? body.error : body.reason === "unknown" && !body.sources ? "unknown" : "result";
  return `${status} ${name}`;
}

/** The statuses a route answers besides the example's own, each from a request that gets it. */
function others(exchange: Exchange): { exchange: Exchange; note?: string }[] {
  const wrong = { ...exchange, path: exchange.path.replace("/v1/", "/v2/") };
  const found: { exchange: Exchange; note?: string }[] = [];
  if (!(exchange.method === "GET" && exchange.path.startsWith("/v1/decide"))) {
    found.push({ exchange: { ...exchange, path: `${exchange.path}?debug=1` } });
  }
  found.push({ exchange: wrong });
  if (exchange.method === "POST" && exchange.path === "/v1/decide") {
    found.push({
      exchange: { method: "PUT", path: "/v1/decide" },
      note: "Servers before 0.74.0 have no POST /v1/decide and answer this.",
    });
  }
  return found;
}

const entries = Object.entries(examples.returns) as [FunctionName, Example[]][];
const values = new Map<string, unknown>();
const codes = new Map<string, CallCode[]>();
for (const [, list] of entries) {
  for (const entry of list) {
    values.set(entry.id, checked(entry, run(entry)));
    codes.set(entry.id, calls({ call: entry.call!, input: entry.input, select: entry.select }));
  }
}

// One MCP server and one HTTP server answer every example's call.
const tools = [...codes.values()].flat().filter((code) => code.mcp).map((code) => code.mcp!);
const toolResults = new Map(tools.map((tool, i) => [tool, i]));
const toolValues = await mcp(tools);
const requests = [...codes.values()].flat().filter((code) => code.http)
  .flatMap((code) => [{ exchange: code.http! }, ...others(code.http!)]);
const answers = await http(requests.map(({ exchange }) => exchange));
const key = ({ method, path, body }: Exchange) => `${method} ${path} ${JSON.stringify(body)}`;
const answerOf = new Map<string, Answer>(requests.map(({ exchange }, i) => [key(exchange), answers[i]!]));

/** The install lines and MCP client commands that every panel of their language starts with. */
export const CALL_SETUP: CallSetup = {
  install: Object.fromEntries((["JavaScript", "Python", "PHP"] as const).map((choice) => [choice, shell("Shell", installCommand(choice))])),
  clients: MCP_CLIENTS.map(({ client, code, lang }) => ({ client, block: { label: client, html: highlight(code, lang) } })),
};

function sample(code: CallCode): Sample {
  const found: Sample = { choice: code.choice, code: { label: code.label, html: highlight(code.code, code.lang) } };
  if (code.http) {
    const { method, path } = code.http;
    found.route = { method, path: path.split("?")[0]! };
    found.statuses = [{ exchange: code.http }, ...others(code.http)].map(({ exchange, note }, i) => {
      const { status, body } = answerOf.get(key(exchange))!;
      const name = title(status, body as Value);
      return {
        title: name,
        ok: status < 400,
        ...(note ? { note } : {}),
        ...(i ? { block: jsonBlock(`${name} response`, body) } : {}),
      };
    });
  }
  return found;
}

function example(fn: FunctionName, entry: Example): ReturnExample {
  const value = values.get(entry.id);
  const list = codes.get(entry.id)!;
  // The languages that print the same JSON share one block.
  const printed: { for: Choice[]; value: unknown }[] = [];
  for (const code of list) {
    const output = code.cli
      ? cli(code.cli.args, code.cli.input)
      : code.mcp
        ? toolValues[toolResults.get(code.mcp)!]
        : code.http
          ? answerOf.get(key(code.http))!.body
          : value;
    const same = printed.find((group) => JSON.stringify(group.value) === JSON.stringify(output));
    if (same) same.for.push(code.choice);
    else printed.push({ for: [code.choice], value: output });
  }
  const label = (languages: Choice[]) => {
    if (languages.includes("JavaScript")) return `${fn}() result`;
    const http = list.find((code) => code.http);
    const status = http && languages.includes("HTTP") ? answerOf.get(key(http.http!))!.status : undefined;
    return languages.map((choice) => (choice === "HTTP" ? `HTTP ${status}` : choice)).join(" and ") + " result";
  };
  return {
    id: entry.id,
    tab: entry.tab,
    about: entry.about.replace("{{count}}", String(count)),
    input: fn === "processors" ? "processors()" : `${fn}(${inline(entry.input)})`,
    samples: list.map(sample),
    results: printed.map((group) => ({
      for: group.for,
      block: jsonBlock(label(group.for), group.value, {
        fold: moved(entry.fold, group.value),
        answer: moved(entry.answer, group.value),
        ...(group.for.includes("JavaScript") ? { example: entry.id } : {}),
      }),
    })),
  };
}

export const RETURNS = Object.fromEntries(
  entries.map(([fn, list]) => [fn, { name: fn, anchor: ANCHORS[fn], examples: list.map((entry) => example(fn, entry)) }]),
) as Record<FunctionName, FunctionReturns>;

/** The inline JSON that prose shows for a result, by its examples.json id. */
export const SHAPES: Record<string, string> = Object.fromEntries(
  examples.shapes.map((entry) => {
    const value = run(entry as Call);
    if (entry.id in CHECKS) checked(entry as Call, value);
    return [entry.id, inline(value)];
  }),
);

export function shape(id: string) {
  const found = SHAPES[id];
  if (found === undefined) throw new Error(`examples.json has no shape ${id}`);
  return found;
}
