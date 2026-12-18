// The same call in each language Decline ships, for one examples.json entry. Commands and install lines are read
// from the README and the MCP registration guide, so no version or command is typed here.
import readme from "../../../README.md?raw";
import registration from "../../../skills/decline/references/registration.md?raw";
import type { Choice } from "../language.ts";
import { codeIn } from "../markdown.server.ts";
import type { Exchange } from "./programs.server.ts";

/** One language's call: the code and what the build runs to get the same call's result. */
export interface CallCode {
  choice: Choice;
  code: string;
  /** The highlighter's name for the code's language. */
  lang: "javascript" | "python" | "php" | "shellscript" | "json";
  /** Names the code block, as in "Copy decide tool arguments". */
  label: string;
  cli?: { args: string[]; input: unknown };
  mcp?: { name: string; arguments: unknown };
  http?: Exchange;
}

export interface Entry {
  call: string;
  input?: unknown;
  select?: string | Record<string, unknown>;
}

const NAMES: Record<string, { python: string; cli?: string; mcp?: string; path?: string }> = {
  lookup: { python: "lookup", cli: "lookup", mcp: "lookup" },
  decide: { python: "decide", cli: "decide", mcp: "decide", path: "/v1/decide" },
  inspect: { python: "inspect", cli: "inspect", mcp: "inspect", path: "/v1/inspect" },
  inspectBatch: { python: "inspect_many", cli: "inspect-batch", mcp: "inspect_batch", path: "/v1/inspect/batch" },
  detectAndInspect: {
    python: "detect_and_inspect", cli: "detect-and-inspect", mcp: "detect_and_inspect", path: "/v1/inspect/detect",
  },
  processors: { python: "processors" },
};

/** `npx @pwngh/decline`, as the README's command line section runs it. */
function npx() {
  const found = /^(npx \S+) /m.exec(codeIn(readme, "Command line"))?.[1];
  if (!found) throw new Error("The README's command line section no longer starts with npx.");
  return found;
}

/** The local API's address in the README's lookup example. */
export function origin() {
  const found = /(http:\/\/127\.0\.0\.1:\d+)/.exec(codeIn(readme, "Local HTTP API", 1))?.[1];
  if (!found) throw new Error("The README's local API example no longer names its address.");
  return found;
}

/** The commands that add the MCP server to each client, as the registration guide gives them. */
export const MCP_CLIENTS = [
  { client: "Codex", code: codeIn(registration, "Codex"), lang: "shellscript" as const },
  { client: "Claude Code", code: codeIn(registration, "Claude Code"), lang: "shellscript" as const },
  { client: "Cursor", code: codeIn(registration, "Cursor and Claude Desktop"), lang: "json" as const },
  { client: "Claude Desktop", code: codeIn(registration, "Cursor and Claude Desktop"), lang: "json" as const },
];

interface Style {
  indent: string;
  key: (key: string) => string;
  string: (text: string) => string;
  null: string;
  booleans: [string, string];
  pair: string;
  object: [string, string];
  list: [string, string];
  /** Space inside one-line braces, as Prettier writes JavaScript objects. */
  pad: string;
}

const JS: Style = {
  indent: "  ",
  key: (key) => (/^[A-Za-z_$][\w$]*$/.test(key) ? key : JSON.stringify(key)),
  string: (text) => JSON.stringify(text),
  null: "null",
  booleans: ["true", "false"],
  pair: ": ",
  object: ["{", "}"],
  list: ["[", "]"],
  pad: " ",
};
const PYTHON: Style = {
  indent: "    ",
  key: (key) => JSON.stringify(key),
  string: (text) => JSON.stringify(text),
  null: "None",
  booleans: ["True", "False"],
  pair: ": ",
  object: ["{", "}"],
  list: ["[", "]"],
  pad: "",
};
const PHP: Style = {
  indent: "    ",
  key: (key) => PHP.string(key),
  string: (text) => `'${text.replaceAll("\\", "\\\\").replaceAll("'", "\\'")}'`,
  null: "null",
  booleans: ["true", "false"],
  pair: " => ",
  object: ["[", "]"],
  list: ["[", "]"],
  pad: "",
};

function entries(value: object): [string | undefined, unknown][] {
  return Array.isArray(value) ? value.map((item) => [undefined, item]) : Object.entries(value);
}

function flat(value: unknown, style: Style): string {
  if (value === null || value === undefined) return style.null;
  if (typeof value === "boolean") return style.booleans[value ? 0 : 1];
  if (typeof value === "number") return String(value);
  if (typeof value === "string") return style.string(value);
  const items = entries(value).map(([key, item]) => (key === undefined ? "" : style.key(key) + style.pair) + flat(item, style));
  const [open, close] = Array.isArray(value) ? style.list : style.object;
  if (!items.length) return open + close;
  const pad = Array.isArray(value) ? "" : style.pad;
  return `${open}${pad}${items.join(", ")}${pad}${close}`;
}

/** A value as source code: on one line when it fits in 80 columns, else one entry per line with a trailing comma. */
export function literal(value: unknown, style: Style, indent = "", used = 0): string {
  const line = flat(value, style);
  if (indent.length + used + line.length <= 80 || value === null || typeof value !== "object") return line;
  const inner = indent + style.indent;
  const [open, close] = Array.isArray(value) ? style.list : style.object;
  const lines = entries(value).map(([key, item]) => {
    const head = key === undefined ? "" : style.key(key) + style.pair;
    return `${inner}${head}${literal(item, style, inner, head.length + 1)},`;
  });
  return `${open}\n${lines.join("\n")}\n${indent}${close}`;
}

const pretty = (value: unknown) => JSON.stringify(value, null, 2);

function heredoc(command: string, body: unknown) {
  return `${command} <<'JSON'\n${pretty(body)}\nJSON`;
}

/** The scope flags and the bare response of a call that reads a response from one processor. */
function scoped(input: Record<string, unknown>) {
  const flags = ["--processor", String(input.processor)];
  if (input.operation !== undefined) flags.push("--operation", String(input.operation));
  return { flags, response: input.response };
}

/** Each language's code for an examples.json call, in the order the language picker lists them. */
export function calls({ call, input, select }: Entry): CallCode[] {
  const names = NAMES[call];
  if (!names) throw new Error(`examples.json calls ${call}, which has no samples`);
  const record = (input ?? {}) as Record<string, unknown>;
  const fieldDecision = call === "decide" && !("response" in record);
  const nacha = select && typeof select === "object" ? (select as { processor?: string }).processor : undefined;
  if (select !== undefined && (call !== "processors" || !nacha)) throw new Error(`No samples pick ${JSON.stringify(select)}`);

  const argument = (style: Style, prefix: string) => (call === "processors" ? "" : literal(input, style, "", prefix.length));
  const js = call === "processors"
    ? `const result = processors().find(({ processor }) => processor === ${JSON.stringify(nacha)});`
    : `const result = ${call}(${argument(JS, `const result = ${call}(`)});`;
  const python = call === "processors"
    ? `result = next(profile for profile in processors() if profile["processor"] == ${JSON.stringify(nacha)})`
    : `result = ${names.python}(${argument(PYTHON, `result = ${names.python}(`)})`;
  const php = call === "processors"
    ? `$result = array_values(array_filter(processors(), fn ($profile) => $profile['processor'] === ${PHP.string(nacha!)}))[0];`
    : `$result = ${call}(${argument(PHP, `$result = ${call}(`)});`;

  const found: CallCode[] = [
    {
      choice: "JavaScript", lang: "javascript", label: "JavaScript",
      code: `import { ${call} } from "@pwngh/decline";\n\n${js}\n\nconsole.log(JSON.stringify(result, null, 2));`,
    },
    {
      choice: "Python", lang: "python", label: "Python",
      code: `import json\n\nfrom decline import ${names.python}\n\n${python}\n\nprint(json.dumps(result, indent=2))`,
    },
    {
      choice: "PHP", lang: "php", label: "PHP",
      code: `<?php\n\nuse function Decline\\${call};\n\nrequire_once __DIR__ . '/vendor/autoload.php';\n\n${php}\n\n`
        + `echo json_encode($result, JSON_PRETTY_PRINT | JSON_UNESCAPED_SLASHES) . "\\n";`,
    },
  ];
  // A number where the catalog expects a string can only come from code: paths and flags carry strings.
  const strings = call !== "lookup" || typeof record.code === "string";
  if (names.cli && !fieldDecision && call !== "processors") {
    const { flags, response } = call === "decide" || call === "inspect" ? scoped(record) : { flags: [], response: input };
    const args = [names.cli, ...flags];
    found.push({ choice: "CLI", lang: "shellscript", label: "CLI", code: heredoc(`${npx()} ${args.join(" ")}`, response), cli: { args, input: response } });
  }
  if (names.mcp && !fieldDecision && strings) {
    const args = call === "inspectBatch" ? { items: input } : call === "detectAndInspect" ? { response: input } : input;
    found.push({ choice: "MCP", lang: "json", label: `${names.mcp} tool arguments`, code: pretty(args), mcp: { name: names.mcp, arguments: args } });
  }
  if (strings && (names.path || call === "lookup")) {
    let exchange: Exchange;
    let code: string;
    if (call === "lookup") {
      const path = `/v1/${["processor", "api", "field", "code"].map((key) => encodeURIComponent(String(record[key]))).join("/")}`;
      exchange = { method: "GET", path };
      code = `curl ${origin()}${path}`;
    } else if (fieldDecision) {
      const query = new URLSearchParams(Object.entries(record).map(([key, value]) => [key, String(value)]));
      exchange = { method: "GET", path: `${names.path}?${query}` };
      code = [`curl --get '${origin()}${names.path}'`, ...[...query].map(([key, value]) => `  --data-urlencode '${key}=${value}'`)]
        .join(" \\\n");
    } else {
      exchange = { method: "POST", path: names.path!, body: input };
      code = heredoc(`curl --json @- ${origin()}${names.path}`, input);
    }
    found.push({ choice: "HTTP", lang: "shellscript", label: "curl", code, http: exchange });
  }
  return found;
}
