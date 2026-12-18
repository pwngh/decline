// What the command line, the MCP server and the HTTP API print for the examples, from the programs themselves.
// The build runs each one from this checkout: the CLI per call, and one MCP server and one HTTP server on
// 127.0.0.1 for all of them.
import { spawn, spawnSync, type ChildProcessWithoutNullStreams } from "node:child_process";
import { once } from "node:events";
import { fileURLToPath } from "node:url";

const ROOT = fileURLToPath(new URL("../../..", import.meta.url));
const CLI = `${ROOT}bin/decline.mjs`;

/** What `decline <command> [flags]` prints for `input` on standard input. */
export function cli(args: string[], input: unknown): unknown {
  const done = spawnSync(process.execPath, [CLI, ...args], { input: JSON.stringify(input), encoding: "utf8" });
  if (done.error || !done.stdout.trim()) throw new Error(`decline ${args.join(" ")} printed nothing: ${done.stderr}`);
  return JSON.parse(done.stdout);
}

function lines(child: ChildProcessWithoutNullStreams, onLine: (line: string) => void) {
  let rest = "";
  child.stdout.setEncoding("utf8");
  child.stdout.on("data", (chunk: string) => {
    const parts = (rest + chunk).split("\n");
    rest = parts.pop()!;
    for (const line of parts) if (line.trim()) onLine(line);
  });
}

/** Runs tool calls through `decline --mcp`, and returns each call's structured content. */
export async function mcp(calls: { name: string; arguments: unknown }[]): Promise<unknown[]> {
  if (!calls.length) return [];
  const child = spawn(process.execPath, [CLI, "--mcp"], { stdio: "pipe" });
  const replies = new Map<number, { result?: { structuredContent?: unknown }; error?: unknown }>();
  const all = new Promise<void>((resolve) => {
    lines(child, (line) => {
      const reply = JSON.parse(line);
      replies.set(reply.id, reply);
      if (replies.size === calls.length + 1) resolve();
    });
  });
  const send = (message: object) => child.stdin.write(`${JSON.stringify({ jsonrpc: "2.0", ...message })}\n`);
  send({ id: 0, method: "initialize", params: { protocolVersion: "2025-06-18", capabilities: {}, clientInfo: { name: "site-build", version: "1" } } });
  send({ method: "notifications/initialized" });
  calls.forEach((call, i) => send({ id: i + 1, method: "tools/call", params: call }));
  await Promise.race([all, once(child, "exit").then(() => { throw new Error("decline --mcp stopped early"); })]);
  child.kill();
  return calls.map((call, i) => {
    const reply = replies.get(i + 1);
    if (!reply?.result?.structuredContent) throw new Error(`The ${call.name} tool returned no result: ${JSON.stringify(reply)}`);
    return reply.result.structuredContent;
  });
}

export interface Exchange {
  method: "GET" | "POST" | "PUT";
  /** The path and query, such as `/v1/decide`. */
  path: string;
  body?: unknown;
}

export interface Answer {
  status: number;
  body: unknown;
}

/** Sends requests to the HTTP API from this checkout, started on a free port of 127.0.0.1 for the build. */
export async function http(exchanges: Exchange[]): Promise<Answer[]> {
  if (!exchanges.length) return [];
  const child = spawn(process.execPath, [`${ROOT}api/server.mjs`], {
    stdio: "pipe",
    env: { ...process.env, HOST: "127.0.0.1", PORT: "0" },
  });
  try {
    const origin = await new Promise<string>((resolve, reject) => {
      lines(child, (line) => {
        const found = /Local API at (http:\/\/127\.0\.0\.1:\d+)/.exec(line);
        if (found) resolve(found[1]!);
      });
      child.once("exit", () => reject(new Error("The HTTP API stopped before it started")));
    });
    const answers: Answer[] = [];
    for (const { method, path, body } of exchanges) {
      const response = await fetch(origin + path, {
        method,
        ...(body === undefined ? {} : { headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) }),
      });
      answers.push({ status: response.status, body: await response.json() });
    }
    return answers;
  } finally {
    child.kill();
  }
}
