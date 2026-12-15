import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";
import { decide } from "@pwngh/decline";
import { fixtures } from "../examples/safety/fixtures.mjs";

const kit = new URL("../examples/safety/", import.meta.url);
const checker = fileURLToPath(new URL("check.mjs", kit));
const sample = new URL("merchant.mjs", kit);
const ids = fixtures.map(({ id }) => id);

test("merchant cases exercise the cited signals and distinct stop scopes", () => {
  const outcomes = fixtures.map(({ id, request, settled, expected, source }) => {
    const decision = decide(request);
    assert.ok(!("error" in decision), id);
    const { primaryDecision, report, stops } = decision;
    const results = report.signals.map(({ result }) => result);
    for (const result of results) {
      assert.ok(!("error" in result), id);
    }
    if (id === "unmapped") {
      assert.equal(source, "merchant policy");
    } else {
      assert.ok(
        results.some((result) => result.sources?.some((s) => s.url === source)),
        id,
      );
    }
    assert.equal(settled ?? false, id === "approval-settled", id);
    return [
      id,
      expected,
      primaryDecision?.reason ?? null,
      results.map((result) => result.reason),
      stops.map(({ signalIndex, action }) => [signalIndex, action]),
    ];
  });

  assert.deepEqual(outcomes, [
    ["hold-with-avs", "review", "held_for_review", ["held_for_review", "request_ok", "avs_mismatch"], []],
    [
      "hard-decline",
      "block",
      "payment_stopped",
      ["payment_declined", "payment_stopped", "payment_declined"],
      [
        [1, "stop"],
        [2, "stop"],
      ],
    ],
    [
      "primary-plus-stop",
      "block",
      "insufficient_funds",
      ["insufficient_funds", "not_permitted"],
      [[1, "stop"]],
    ],
    [
      "secondary-stop-recurring",
      "suppress-series",
      "insufficient_funds",
      ["insufficient_funds", "payment_stopped"],
      [[1, "stop_recurring"]],
    ],
    ["advice-only", "suppress-series", null, ["payment_stopped"], [[0, "stop_recurring"]]],
    ["unknown-plus-stop", "suppress-series", null, ["unknown", "payment_stopped"], [[1, "stop_recurring"]]],
    [
      "revoked-authority",
      "suppress-series",
      "payment_declined",
      ["payment_declined", "authorization_revoked"],
      [[1, "stop_recurring"]],
    ],
    ["retire-card-empty-stops", "retire-card", "lost_or_stolen", ["lost_or_stolen"], []],
    ["unmapped", "review", null, ["unknown"], []],
    ["approval-unsettled", "review", "approved", ["approved", "request_ok"], []],
    ["approval-settled", "fulfill", "approved", ["approved", "request_ok"], []],
  ]);
});

function run(t, code, env = {}) {
  const cwd = mkdtempSync(join(tmpdir(), "decline-policy-"));
  t.after(() => rmSync(cwd, { recursive: true, force: true }));
  const args = [checker];
  if (code) {
    writeFileSync(join(cwd, "my policy.mjs"), `import policy from "${sample.href}";\n${code}`);
    args.push("./my policy.mjs");
  } else {
    args.push(fileURLToPath(sample));
  }
  const child = spawnSync(process.execPath, args, { cwd, encoding: "utf8", env, timeout: 5000 });
  assert.ifError(child.error);
  assert.doesNotMatch(
    child.stdout + child.stderr,
    /private-marker|sample-[AB]|test_unknown|9999|merchantAdviceCode|processorResponseCode|my policy/,
  );
  return child;
}

function checkFailures(child, failures) {
  assert.equal(child.status, failures.length ? 1 : 0);
  assert.equal(child.stdout, `${ids.length - failures.length} of ${ids.length} merchant scenarios passed.\n`);
  assert.deepEqual(
    [...child.stderr.matchAll(/^FAIL (\S+)/gm)].map((m) => m[1]),
    failures,
  );
  assert.equal(child.stderr.split("\n").length, failures.length + 1);
}

test("the sample passes and every callback gets fresh synthetic data", (t) => {
  checkFailures(run(t), []);
  checkFailures(
    run(
      t,
      `
    export default async function check(input) {
      if (input.response.used) throw Error("private-marker");
      input.response.used = true;
      return policy(input);
    }`,
    ),
    [],
  );
});

test("primary-only dunning misses nine scenarios, including a hold and two mixed stops", (t) => {
  const child = run(
    t,
    `
    export default function unsafe({decision, response}) {
      if (response.messages?.resultCode === "Ok") return {effect: "fulfill"};
      if (decision.primaryDecision?.action === "stop") return {effect: "block"};
      return {effect: "retry"};
    }`,
  );
  checkFailures(
    child,
    ids.filter((id) => !["hard-decline", "approval-settled"].includes(id)),
  );
  assert.match(child.stderr, /^FAIL hold-with-avs expected review received fulfill — https:\/\//m);
});

test("retries on a soft primary still fail both advice cases", (t) => {
  const child = run(
    t,
    `
    export default function ignoreAdvice(input) {
      if (input.decision.primaryDecision?.reason === "insufficient_funds") {
        return { effect: "retry" };
      }
      return policy(input);
    }`,
  );
  checkFailures(child, ["primary-plus-stop", "secondary-stop-recurring"]);
});

test("retrying a hard decline fails even when other stops are honored", (t) => {
  const child = run(
    t,
    `
    export default function retryHard(input) {
      if (input.response.processorResponseType === "hard_declined") {
        return { effect: "retry" };
      }
      return policy(input);
    }`,
  );
  checkFailures(child, ["hard-decline"]);
});

test("a fixed agreement fails exactly the four recurring cases", (t) => {
  const child = run(
    t,
    `
    export default function wrongScope(input) {
      const proposal = policy(input);
      if (proposal.agreement) proposal.agreement = "sample-A";
      return proposal;
    }`,
  );
  checkFailures(child, ["secondary-stop-recurring", "advice-only", "unknown-plus-stop", "revoked-authority"]);
  assert.match(child.stderr, /received wrong agreement/);
});

test("reviewing every event fails the settled positive control", (t) => {
  const child = run(t, 'export default () => ({ effect: "review" });');
  checkFailures(
    child,
    ids.filter((id) => !["hold-with-avs", "unmapped", "approval-unsettled"].includes(id)),
  );
});

test("no raw inputs, accessors, extra effects or exceptions reach the output", (t) => {
  for (const code of [
    'export default async ({response}) => { throw Error("private-marker" + JSON.stringify(response)); };',
    "export default ({agreement}) => ({effect: agreement});",
    'export default (input) => ({...policy(input), [Symbol("private-marker")]: "retry"});',
    'export default () => ({get effect() { console.error("private-marker"); }});',
    'export default () => new Proxy({}, {get() { console.error("private-marker"); }});',
  ]) {
    checkFailures(run(t, code), ids);
  }
});

test("rejects bad pins and invalid modules without reporting private details", (t) => {
  const child = run(t, null, { DECLINE_CATALOG_SHA256: "0".repeat(64) });
  checkFailures(child, ids);
  assert.match(child.stderr, /decision unavailable/);
  for (const code of ['throw Error("private-marker");', 'export default "private-marker";']) {
    const result = run(t, code);
    assert.equal(result.status, 2);
    assert.equal(result.stdout, "");
  }
});
