// Every code sample on the docs page. The README, the MCP registration guide and docs/examples share
// theirs, so a sample is never written twice.
import registration from "../../../skills/decline/references/registration.md?raw";
import routePayment from "../../../docs/examples/route-payment.mjs?raw";
import stripeWebhook from "../../../docs/examples/stripe-webhook.mjs?raw";
import readme from "../../../README.md?raw";
import type { CodeBlock } from "../components/code.tsx";
import { highlight } from "../highlight.server.ts";
import { codeIn, section } from "../markdown.server.ts";
import { exampleValue } from "../returns/returns.server.ts";
import type { PREVIEWS } from "./previews.server.ts";
import { hold } from "./results.server.ts";

type Language = Parameters<typeof highlight>[1];

function sample(
  label: string,
  language: Language,
  code: string,
  /** Variables to explain, by the preview that does. */
  explained: Record<string, keyof typeof PREVIEWS> = {},
  /** What the command does, in one line under it. `Backticks` mark code. */
  line?: string,
): CodeBlock {
  return { label, html: highlight(code, language, explained), ...(line ? { line } : {}) };
}

/** The README's own account of the status codes a lookup returns. */
export const STATUS_CODES = section(readme, "Local HTTP API").split("\n").at(-1)!;

/** What the detect samples print: for each response `detectCurl` sends, its error or detected operation. */
const printed = (["detected", "ambiguous", "unrecognized"] as const).map((id) => {
  const value = exampleValue(`detectAndInspect/${id}`) as { error?: string; detectedOperation?: string };
  return `\`${value.error ?? value.detectedOperation}\``;
});
export const DETECT_PRINTS = `Prints ${printed.slice(0, -1).join(", ")} and ${printed.at(-1)}.`;

export const CODE = {
  startServer: sample(
    "Shell",
    "shellscript",
    `git clone --depth 1 https://github.com/pwngh/decline.git && npm --prefix decline start`,
    {},
    "Clones the repository and starts the API at `http://127.0.0.1:3000`.",
  ),
  restRequest: sample("HTTP", "http", `GET /v1/{processor}/{api}/{field}/{code}`),
  holdLookup: sample(
    "curl",
    "shellscript",
    codeIn(readme, "Local HTTP API", 1),
    {},
    "Looks up Authorize.net response code `4` by its exact field.",
  ),
  discovery: sample("curl", "shellscript", `curl http://127.0.0.1:3000/v1/braintree/codes
curl http://127.0.0.1:3000/v1/vocabulary`, {}, "Lists Braintree’s codes by field, then the vocabulary."),
  nachaDecision: sample(
    "Nacha return",
    "shellscript",
    `curl 'http://127.0.0.1:3000/v1/decide?processor=nacha&code=R24'`,
    {},
    "Gets the next step for Nacha return `R24`.",
  ),
  decideJs: sample("JavaScript", "javascript", `import { decide } from "@pwngh/decline";

const result = decide({ processor: "nacha", code: "R24" });

if ("action" in result) {
  console.log(result.reason, result.action);
}`, { result: "field-decision" }),
  decidePython: sample("Python", "python", `from decline import decide

result = decide({"processor": "nacha", "code": "R24"})

if "action" in result:
    print(result["reason"], result["action"])`, { result: "field-decision" }),
  decidePhp: sample("PHP", "php", String.raw`<?php

use function Decline\decide;

require_once __DIR__ . '/vendor/autoload.php';

$result = decide(['processor' => 'nacha', 'code' => 'R24']);

if (isset($result['action'])) {
    echo "{$result['reason']} {$result['action']}\n";
}`, { $result: "field-decision" }),
  avsDecision: sample("Held transaction with AVS", "shellscript", String.raw`curl --get 'http://127.0.0.1:3000/v1/decide' \
  --data-urlencode 'processor=authorize.net' \
  --data-urlencode 'api=json' \
  --data-urlencode 'field=transactionResponse.responseCode' \
  --data-urlencode 'code=4' \
  --data-urlencode 'avs=A'`, {}, "Decides Authorize.net response code `4` with AVS result `A`."),
  responseJs: sample("JavaScript", "javascript", `import { decide } from "@pwngh/decline";

const result = decide({
  processor: "authorize.net",
  operation: "transaction",
  response: {
    transactionResponse: { responseCode: "4", avsResultCode: "N" },
  },
});

if ("error" in result) {
  console.error("Decision failed", result.error);
} else {
  const { primaryDecision, stops, report } = result;

  if (primaryDecision && "action" in primaryDecision) {
    console.log(primaryDecision.action, primaryDecision.usedContext);
  }

  for (const stop of stops) {
    console.log(stop.action);
  }

  console.log(report.signals.length);
}`, { primaryDecision: "primary-decision", report: "decision-report" }),
  responsePython: sample("Python", "python", `import sys

from decline import decide

result = decide({
    "processor": "authorize.net",
    "operation": "transaction",
    "response": {
        "transactionResponse": {"responseCode": "4", "avsResultCode": "N"},
    },
})

if "error" in result:
    print("Decision failed", result["error"], file=sys.stderr)
else:
    primary_decision = result["primaryDecision"]
    report = result["report"]

    if primary_decision and "action" in primary_decision:
        print(primary_decision["action"], primary_decision["usedContext"])

    for stop in result["stops"]:
        print(stop["action"])

    print(len(report["signals"]))`, { primary_decision: "primary-decision", report: "decision-report" }),
  responsePhp: sample("PHP", "php", String.raw`<?php

use function Decline\decide;

require_once __DIR__ . '/vendor/autoload.php';

$result = decide([
    'processor' => 'authorize.net',
    'operation' => 'transaction',
    'response' => [
        'transactionResponse' => ['responseCode' => '4', 'avsResultCode' => 'N'],
    ],
]);

if (isset($result['error'])) {
    fwrite(STDERR, "Decision failed {$result['error']}\n");
} else {
    $primaryDecision = $result['primaryDecision'];
    $report = $result['report'];

    if (isset($primaryDecision['action'])) {
        echo $primaryDecision['action'], ' ', implode(' ', $primaryDecision['usedContext']), "\n";
    }

    foreach ($result['stops'] as $stop) {
        echo "{$stop['action']}\n";
    }

    echo count($report['signals']), "\n";
}`, { $primaryDecision: "primary-decision", $report: "decision-report" }),
  responseCurl: sample("curl", "shellscript", `curl --json @- http://127.0.0.1:3000/v1/decide <<'JSON'
{
  "processor": "authorize.net",
  "operation": "transaction",
  "response": {
    "transactionResponse": {
      "responseCode": "4",
      "avsResultCode": "N"
    }
  }
}
JSON`, {}, "Sends the same response to `POST /v1/decide`."),
  reportingError: sample("curl", "shellscript", `curl --json @- http://127.0.0.1:3000/v1/inspect <<'JSON'
{
  "processor": "authorize.net",
  "operation": "getTransactionDetails",
  "response": {
    "messages": {
      "resultCode": "Error",
      "message": {
        "code": "E00007"
      }
    }
  }
}
JSON`),
  batchJs: sample("JavaScript", "javascript", `import { inspectBatch } from "@pwngh/decline";

const request = {
  processor: "authorize.net",
  operation: "transaction",
  response: { transactionResponse: { responseCode: "4" } },
};

const results = inspectBatch([request, null]);`, { results: "batch" }),
  batchPython: sample("Python", "python", `from decline import inspect_many

request = {
    "processor": "authorize.net",
    "operation": "transaction",
    "response": {"transactionResponse": {"responseCode": "4"}},
}

results = inspect_many([request, None])`, { results: "batch" }),
  batchPhp: sample("PHP", "php", String.raw`<?php

use function Decline\inspectBatch;

require_once __DIR__ . '/vendor/autoload.php';

$request = [
    'processor' => 'authorize.net',
    'operation' => 'transaction',
    'response' => ['transactionResponse' => ['responseCode' => '4']],
];

$results = inspectBatch([$request, null]);`, { $results: "batch" }),
  batchCurl: sample("curl", "shellscript", `curl --json @- http://127.0.0.1:3000/v1/inspect/batch <<'JSON'
[
  {
    "processor": "authorize.net",
    "operation": "transaction",
    "response": {
      "transactionResponse": {
        "responseCode": "4"
      }
    }
  },
  null
]
JSON`, {}, "Inspects a held transaction and a `null` item in one request."),
  detectJs: sample("JavaScript", "javascript", `import { detectAndInspect } from "@pwngh/decline";

const responses = [
  { transactionResponse: { responseCode: "4" } },
  {
    transactionResponse: { responseCode: "4" },
    error: { decline_code: "insufficient_funds" },
  },
  { status: "declined" },
];

for (const response of responses) {
  const detected = detectAndInspect(response);
  console.log("error" in detected ? detected.error : detected.detectedOperation);
}`, { detected: "detection" }),
  detectPython: sample("Python", "python", `from decline import detect_and_inspect

responses = [
    {"transactionResponse": {"responseCode": "4"}},
    {
        "transactionResponse": {"responseCode": "4"},
        "error": {"decline_code": "insufficient_funds"},
    },
    {"status": "declined"},
]

for response in responses:
    detected = detect_and_inspect(response)
    print(detected.get("error") or detected["detectedOperation"])`, { detected: "detection" }),
  detectPhp: sample("PHP", "php", String.raw`<?php

use function Decline\detectAndInspect;

require_once __DIR__ . '/vendor/autoload.php';

$responses = [
    ['transactionResponse' => ['responseCode' => '4']],
    [
        'transactionResponse' => ['responseCode' => '4'],
        'error' => ['decline_code' => 'insufficient_funds'],
    ],
    ['status' => 'declined'],
];

foreach ($responses as $response) {
    $detected = detectAndInspect($response);
    echo $detected['error'] ?? $detected['detectedOperation'], "\n";
}`, { $detected: "detection" }),
  detectCurl: sample("curl", "shellscript", `curl --json @- http://127.0.0.1:3000/v1/inspect/detect <<'JSON'
{
  "transactionResponse": {
    "responseCode": "4"
  }
}
JSON

curl --json @- http://127.0.0.1:3000/v1/inspect/detect <<'JSON'
{
  "transactionResponse": {
    "responseCode": "4"
  },
  "error": {
    "decline_code": "insufficient_funds"
  }
}
JSON

curl --json @- http://127.0.0.1:3000/v1/inspect/detect <<'JSON'
{
  "status": "declined"
}
JSON`, {}, "Sends a response with one matching operation, one with two, and one with none."),
  holdJs: sample("JavaScript", "javascript", codeIn(readme, "JavaScript"), { payment: "hold-payment" }),
  holdPython: sample("Python", "python", codeIn(readme, "Python"), { payment: "hold-payment" }),
  holdPhp: sample("PHP", "php", codeIn(readme, "PHP"), { $payment: "hold-payment" }),
  codex: sample("Codex", "shellscript", codeIn(registration, "Codex"), {}, "Adds the server to Codex, then shows its entry."),
  claudeCode: sample(
    "Claude Code",
    "shellscript",
    codeIn(registration, "Claude Code"),
    {},
    "Adds the server to Claude Code at user scope, then shows its entry.",
  ),
  mcpConfig: sample(
    "Cursor and Claude Desktop",
    "json",
    codeIn(registration, "Cursor and Claude Desktop"),
    {},
    "Merge this entry into `mcpServers` in Cursor’s MCP settings or Claude Desktop’s advanced configuration.",
  ),
  stripeWebhook: sample("Stripe · JavaScript", "javascript", stripeWebhook.trimEnd()),
  stripeErrorJs: sample("JavaScript", "javascript", `// Inside catch (err)
if (!(err instanceof Stripe.errors.StripeError)) {
  throw err;
}
if (err instanceof Stripe.errors.StripeConnectionError || !err.raw?.type) {
  throw err;
}

const payment = decline.stripe.error({ error: err.raw });`, { payment: "lookup" }),
  stripeErrorPython: sample("Python", "python", `# Inside except stripe.StripeError as err:
if isinstance(err, stripe.APIConnectionError) or err.error is None:
    raise

payment = decline.stripe.error(err.json_body)`, { payment: "lookup" }),
  stripeErrorPhp: sample("PHP", "php", String.raw`// Inside catch (\Stripe\Exception\ApiErrorException $err)
if ($err instanceof \Stripe\Exception\ApiConnectionException || $err->getError() === null) {
    throw $err;
}

$payment = \Decline\decline()->stripe->error($err->getJsonBody());`, { $payment: "lookup" }),
  braintreeJs: sample("Braintree Node SDK 3.41.1", "javascript", `import { decline } from "@pwngh/decline";

let report = null;

if (result.success === false && result.transaction) {
  report = decline.inspect({
    processor: "braintree",
    operation: "transaction",
    response: result,
  });
}`, { report: "optional-inspection" }),
  braintreePhp: sample("Braintree PHP SDK 6.40.1", "php", String.raw`$report = null;

if ($result->success === false && isset($result->transaction)) {
    $report = \Decline\inspect([
        'processor' => 'braintree',
        'response' => $result,
    ]);
}`, { $report: "optional-inspection" }),
  braintreeAdvice: sample("JavaScript", "javascript", `import { readMerchantAdvice } from "./braintree-advice.mjs";

const { report, advice, appliesTo } = readMerchantAdvice(
  result,
  recurringDebit,
);`, { report: "inspection", advice: "merchant-advice", appliesTo: "advice-target" }),
  squareJs: sample("Square · JavaScript", "javascript", `import { decline } from "@pwngh/decline";

const reply = await client.payments.get({ paymentId });
const payment = reply.payment;
const card = payment?.sourceType === "CARD" ? payment.cardDetails : null;

const requestReport = decline.inspect({ processor: "square", response: reply });
const cardReport = card
  ? decline.inspect({ processor: "square", response: card })
  : null;`, { requestReport: "inspection", cardReport: "optional-inspection" }),
  squareFailure: sample("Square · request failure", "javascript", `if (!(err instanceof SquareError) || !Array.isArray(err.body?.errors)) {
  throw err;
}

const requestReport = decline.inspect({
  processor: "square",
  response: err.body,
});

if (
  "error" in requestReport ||
  !requestReport.signals.some(({ result }) => "reason" in result)
) {
  throw err;
}`, { requestReport: "inspection", result: "lookup" }),
  affinipay: sample(
    "AffiniPay · JavaScript",
    "javascript",
    `const report = decline.inspect({ processor: "affinipay", response: event });`,
    { report: "inspection" },
  ),
  plaidJs: sample("Plaid · JavaScript", "javascript", `if (!(err instanceof PlaidError)) {
  throw err;
}

const body = err.body;
if (typeof body?.error_type !== "string" || !body.error_type.trim()) {
  throw err;
}

const failure = decline.plaid.authError({ error_code: body.error_code });
if ("error" in failure) {
  throw err;
}`, { failure: "lookup" }),
  plaidPython: sample("Plaid · Python", "python", `from decline import decline
from plaid.core.api_error import ApiError

try:
    response = client.auth.get(access_token=access_token)
except ApiError as error:
    failure = decline.plaid.auth_error(error)
    if "error" in failure:
        raise`, { failure: "lookup" }),
  dwolla: sample("Dwolla · Python", "python", `from decline import decline

transfer = app_token.get(transfer_url).body
state = decline.dwolla.transfer(transfer)
failure = None

if transfer["status"] == "failed":
    failure_url = transfer.get("_links", {}).get("failure", {}).get("href")
    if failure_url:
        failure = decline.dwolla.failure(app_token.get(failure_url).body)`, { state: "lookup", failure: "optional-provider" }),
  adyen: sample("JavaScript", "javascript", `const report = decline.inspect({
  processor: "adyen",
  operation: "payment",
  response: paymentResponse,
});

if ("error" in report) {
  console.error("Inspection failed", report.error);
} else {
  const { primary, signals } = report;
  console.log(primary?.reason, signals.length);
}`, { primary: "primary", signals: "signals" }),
  lookupResult: sample("JSON", "json", JSON.stringify(hold, null, 2)),
  routing: sample("JavaScript", "javascript", routePayment.trimEnd()),
  merchantVector: sample("JavaScript", "javascript", `import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { lookup } from "@pwngh/decline";

const file = readFileSync("merchant-test-vectors.json", "utf8");
const { cases, dataVersion } = JSON.parse(file);
assert.ok(Array.isArray(cases));

const hold = cases.find((test) => test.id === "authorize-net-hold");
assert.ok(hold);

const payment = lookup(hold.input);
assert.ok("baseAction" in payment);

assert.equal(payment.dataVersion, dataVersion);
assert.equal(payment.baseAction, hold.expected.baseAction);`, { hold: "hold", payment: "hold-payment" }),
};
