// Runs the calls in examples.json through the JavaScript client, for the site's build and its node tests.
import * as client from "@pwngh/decline";
import { transportResult } from "../../../clients/javascript/transport-result.mjs";
import schema from "../../../contracts/decision.schema.json" with { type: "json" };

/** One call in examples.json: a Returns example or a shape. */
export interface Call {
  id: string;
  /** A client function, or a helper path such as `decline.square.error`. */
  call?: string;
  input?: unknown;
  options?: Record<string, unknown>;
  /** The input array is its one item this many times. */
  repeat?: number;
  /** A dotted path into the result, or the fields that pick one item of a result array. */
  select?: string | Record<string, unknown>;
  /** Applies what HTTP, the CLI and MCP do to a result. */
  transport?: boolean;
  /** For a result no call can return yet: the schema definition that allows exactly one value. */
  schema?: string;
}

type Callable = (...args: unknown[]) => unknown;

function callable(path: string): Callable {
  const found = path.split(".").reduce<unknown>((place, key) => (place as Record<string, unknown> | undefined)?.[key], client);
  if (typeof found !== "function") throw new Error(`examples.json names "${path}", which the client does not export`);
  return found as Callable;
}

/** The one value a schema definition allows: an object whose only property is a constant. */
function onlyInstance(reference: string) {
  const [file, pointer] = reference.split("#");
  if (file !== "contracts/decision.schema.json" || !pointer?.startsWith("/$defs/")) throw new Error(`Unknown schema ${reference}`);
  const definitions = schema.$defs as Record<string, { required?: string[]; additionalProperties?: boolean; properties?: Record<string, { const?: unknown }> }>;
  const definition = definitions[pointer.slice("/$defs/".length)];
  const [key, ...rest] = definition?.required ?? [];
  const value = key === undefined ? undefined : definition?.properties?.[key]?.const;
  if (!definition || key === undefined || rest.length || definition.additionalProperties !== false || value === undefined) {
    throw new Error(`${reference} allows more than one value`);
  }
  return { [key]: value };
}

function pick(value: unknown, select: Call["select"]) {
  if (select === undefined) return value;
  if (typeof select === "string") {
    return select.split(".").reduce<unknown>((place, key) => {
      const next = (place as Record<string, unknown> | undefined)?.[key];
      if (next === undefined) throw new Error(`The result has no ${select}`);
      return next;
    }, value);
  }
  const found = (value as Record<string, unknown>[]).filter((item) =>
    Object.entries(select).every(([key, wanted]) => item[key] === wanted));
  if (found.length !== 1) throw new Error(`${JSON.stringify(select)} picks ${found.length} items`);
  return found[0];
}

/** What the call returns, with its `repeat`, `select` and `transport` applied. */
export function run(entry: Call): unknown {
  if (entry.schema) return onlyInstance(entry.schema);
  if (!entry.call) throw new Error(`${entry.id} names no call`);
  const input = entry.repeat ? Array.from({ length: entry.repeat }, () => (entry.input as unknown[])[0]) : entry.input;
  const args = entry.call === "processors" ? [entry.options] : [input, entry.options];
  const result = callable(entry.call)(...(entry.options ? args : args.slice(0, entry.call === "processors" ? 0 : 1)));
  const shown = entry.transport ? transportResult(result as Parameters<typeof transportResult>[0]) : result;
  return pick(shown, entry.select);
}
