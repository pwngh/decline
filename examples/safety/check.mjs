import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { isPromise, isProxy } from "node:util/types";
import { decide } from "@pwngh/decline";
import { fixtures } from "./fixtures.mjs";

const effects = new Set([
  "review",
  "block",
  "suppress-series",
  "retire-card",
  "fulfill",
  "retry",
]);

/**
 * Never print callback data, invoke its getters or log its errors.
 * @param {unknown} result
 * @param {string} expected
 * @param {string} agreement
 */
function mismatch(result, expected, agreement) {
  if (
    !result ||
    typeof result !== "object" ||
    isProxy(result) ||
    Object.getPrototypeOf(result) !== Object.prototype
  ) {
    return "invalid result";
  }

  const effect = Object.getOwnPropertyDescriptor(result, "effect")?.value;
  if (!effects.has(effect)) {
    return "unknown effect";
  }
  if (effect !== expected) {
    return effect;
  }

  const scoped = expected === "suppress-series";
  if (
    scoped &&
    Object.getOwnPropertyDescriptor(result, "agreement")?.value !== agreement
  ) {
    return "wrong agreement";
  }
  if (Reflect.ownKeys(result).length !== (scoped ? 2 : 1)) {
    return "extra fields";
  }
  return null;
}

/** @param {typeof fixtures[number]} fixture */
async function check({ request, expected, settled = false }) {
  // Exercise each recurring case twice to catch hard-coded agreement IDs.
  const agreements =
    expected === "suppress-series" ? ["sample-A", "sample-B"] : ["sample-A"];
  for (const agreement of agreements) {
    const input = structuredClone(request);
    const decision = decide(input);
    if ("error" in decision) {
      return "decision unavailable";
    }

    try {
      const output = policy({ ...input, decision, agreement, settled });
      const result = isPromise(output) ? await output : output;
      const failure = mismatch(result, expected, agreement);
      if (failure) {
        return failure;
      }
    } catch {
      return "policy exception";
    }
  }
  return null;
}

async function loadPolicy() {
  try {
    const url = pathToFileURL(resolve(process.argv[2]));
    const { default: policy } = await import(url.href);
    if (typeof policy === "function") {
      return policy;
    }
  } catch {
    console.error(
      "Cannot load the policy. Pass the path to a local ES module.",
    );
    process.exit(2);
  }
  console.error("Export your policy as the default function.");
  process.exit(2);
}

const policy = await loadPolicy();
let failed = 0;
for (const fixture of fixtures) {
  const failure = await check(fixture);
  if (failure) {
    failed++;
    console.error(
      "FAIL",
      fixture.id,
      "expected",
      fixture.expected,
      "received",
      failure,
      "—",
      fixture.source,
    );
  }
}

console.log(
  fixtures.length - failed,
  "of",
  fixtures.length,
  "merchant scenarios passed.",
);
if (failed) {
  process.exitCode = 1;
}
