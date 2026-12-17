"""Render the two introductory pages using the README and the catalog entry schema."""

import json
from catalog_format import catalog_entries, exact_catalog_entry
import re
from html import escape
from pathlib import Path
from urllib.parse import unquote, urlsplit

from docs_compare import comparison_examples
from docs_highlight import highlight
from docs_result_fields import preview_templates


def readme_sections(readme):
    """Index our README's named sections, preserving code fences verbatim."""
    sections = {"": []}
    name = ""
    fenced = False
    for line in readme.splitlines():
        if line.startswith("```"):
            fenced = not fenced
        heading = None if fenced else re.fullmatch(r"#{2,3} (.+)", line)
        if heading:
            name = heading[1]
            sections[name] = []
        elif fenced or not line.startswith("# "):
            sections[name].append(line)
    return {name: "\n".join(lines).strip() for name, lines in sections.items()}


def inline(text):
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escape(text))
    return re.sub(r"`([^`]+)`", r"<code>\1</code>", text)


CLONE = "git clone --depth 1 https://github.com/pwngh/decline.git"


def server_start():
    command = f"{CLONE} && npm --prefix decline start"
    return (
        '<p>Leave the API running in your first terminal. Use Node 22.12+ and Git. '
        'Already in the checkout? Run <code>npm start</code> instead.</p>'
        + code_example(command, "shell", "Terminal 1 · Start the API")
    )


def code_example(source, language, label, *, heading=False, source_urls=(), variables=None, run=None, key=None):
    tag = "h3" if heading else "span"
    runnable = f' data-run="{escape(run, quote=True)}"' if run else ""
    identity = f' data-example="{escape(key, quote=True)}"' if key else ""
    rendered = highlight(source, language, source_urls=source_urls, variables=variables)
    hint = ""
    if language == "shell" and source.startswith("curl ") and "/v1@" not in source:
        hint = '<p class="curl-hint">Terminal 2 · <a href="#local-api">Start the local API first</a></p>'
    return (
        hint + f'<div class="code-block" data-language="{language}"{identity}{runnable}>'
        f'<div class="code-head"><{tag}>{escape(label)}</{tag}></div>'
        f'<pre><code>{rendered}</code></pre></div>'
    )


def fences(section):
    return re.findall(r"^```\w*\n(.*?)\n```$", section, re.MULTILINE | re.DOTALL)


def initial_receipt(catalog, actions):
    """Paint the first example immediately, including when scripting is disabled."""
    decline = exact_catalog_entry(catalog, ("braintree", "node", "processorResponseCode"), "2001")
    advice = exact_catalog_entry(catalog, ("braintree", "node", "merchantAdviceCode"), "21")
    url = escape(decline["sources"][0]["url"], quote=True)
    title = escape(decline["reason"].replace("_", " ").capitalize())
    return f"""<div class="ticket">
<strong><a href="{url}" target="_blank" rel="noopener noreferrer" aria-describedby="external">Braintree ↗</a></strong>
<span>Example</span>
</div>
<div class="outcome"><h2>{title}</h2><code class="short">2001</code></div>
<div class="alert"><b>{escape(advice["baseAction"].upper())} · 21</b><p>{escape(advice["processorText"])}</p></div>
<div class="next"><strong>Next step</strong><p>{escape(actions[decline["baseAction"]])}</p></div>
<noscript>Enable JavaScript to inspect another response.</noscript>"""


def overview(readme, catalog, paths, actions):
    count = sum(sum(profile["fields"].values()) for profile in catalog["processors"])
    processors = len({profile["processor"] for profile in catalog["processors"]})
    parts = readme_sections(readme)
    install = []
    for line in parts["Install"].splitlines():
        if line.startswith("|") and "`" in line:
            _, client, commands, _ = line.split("|")
            source = "\n".join(re.findall(r"`([^`]+)`", commands))
            install.append(code_example(source, "shell", client.strip(), heading=True))

    intro, sample, interpretation = re.split(r"^```(?:js)?\n?", parts["Inspect a gateway response"], flags=re.MULTILINE)
    offline = parts["Install from a local checkout"]
    service = parts["Local HTTP API"]
    setup, request = fences(service)
    offline_commands, = fences(offline)
    return "\n".join([
        f"""<div class="hero">
<h1 id="page-heading">Tell a hold from a <em>decline.</em></h1>
<p>{count:,} payment codes. Cited next steps. Runs locally.</p>
</div>
<div class="workbench">
<div class="tools interactive">
<div class="finder">
<label for="f"><svg width="20" height="20" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.7" aria-hidden="true"><circle cx="8" cy="8" r="6"/><path d="m13 13 5 5"/></svg></label>
<input id="f" type="search" autocomplete="off" autocapitalize="off" spellcheck="false" placeholder="Find a code" aria-label="Find an exact code" aria-controls="hits">
<button class="search-trigger" aria-label="Search codes" title="Search codes and meanings" hidden>/</button>
<div id="hits" aria-live="polite" hidden></div></div>
<button id="compose" aria-expanded="false" aria-controls="editor"><svg width="17" height="17" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.6" aria-hidden="true"><path d="M6 4H4q-1 0-1 1v12q0 1 1 1h12q1 0 1-1V5q0-1-1-1h-2"/><rect x="7" y="2" width="6" height="4" rx="1"/><path d="M7 10h6m-6 4h4"/></svg>Paste response</button>
</div>
<section id="editor" aria-label="Inspect a payment response" hidden>
<div class="top"><label for="raw">Payment response</label><button id="close-editor" aria-label="Close editor">×</button></div>
<select id="op" aria-label="Provider and operation"><option value="">Auto-detect provider</option></select>
<textarea id="raw" aria-describedby="input-error" aria-label="Redacted payment response" placeholder="Paste redacted JSON or choose a provider for other formats" autocomplete="off" autocapitalize="off" spellcheck="false"></textarea>
<p id="input-error" role="alert"></p>
<div class="foot"><span><svg width="15" height="15" viewBox="0 0 16 16" fill="none" stroke="currentColor" stroke-width="1.5" aria-hidden="true"><rect x="2.5" y="7" width="11" height="8" rx="2"/><path d="M5 7V5a3 3 0 0 1 6 0v2"/></svg> Stays in this tab</span><button id="clear">Clear</button><button id="go">Inspect →</button></div>
</section>
<div class="examples interactive" role="group" aria-label="Example responses">
<span>Examples</span>
<button data-demo="0" aria-pressed="true">Braintree</button>
<button data-demo="1" aria-pressed="false">Authorize.net</button>
<button data-demo="2" aria-pressed="false">Stripe</button>
<button data-demo="3" aria-pressed="false">Nacha</button>
</div>
<section id="slip" tabindex="-1" aria-label="Payment result" aria-live="polite">
{initial_receipt(catalog, actions)}
</section>
<details id="codebox" hidden>
<summary>Integration code</summary>
<div id="lang" role="group" aria-label="Integration language"></div>
<div id="cli-start" hidden>
<p>This field needs the 0.74.0 checkout. New to the project? Run this once in a fresh folder.</p>
{code_example(CLONE + " && cd decline", "shell", "Get the source")}
</div>
<div id="server-start" hidden>
<p>This page inspects in your browser. The curl command needs a server on your computer.</p>
{server_start()}
</div>
<div class="tabs"><span id="how"></span><button id="copy">Copy code</button></div>
<code id="out"></code>
</details>
</div>""",
        '<button id="offline" class="interactive">Load the catalog for offline use in this tab</button>',
        comparison_examples(catalog, paths),
        '<section id="install"><h2>Run it offline.</h2>',
        f'<p>{count:,} field-specific codes · {processors} processors and standards · '
        '<a href="reference.html">API reference</a></p>',
        '<div class="example-grid install-grid">', *install, '</div>',
        '<p class="registries">Published packages · '
        '<a href="https://www.npmjs.com/package/@pwngh/decline">npm</a> · '
        '<a href="https://pypi.org/project/decline/">PyPI</a> · '
        '<a href="https://packagist.org/packages/pwngh/decline">Packagist</a></p>',
        '<a href="usage.html#mcp">Connect an agent using MCP →</a></section>',
        '<details><summary>Make a decision in JavaScript</summary>',
        '<section><h2>Inspect a gateway response</h2>',
        f'<p>{inline(intro.strip())}</p>',
        code_example(sample.rstrip(), "javascript", "JavaScript", key="inspect-payment"),
        f'<p>{inline(interpretation.strip())}</p>',
        '<p><a href="usage.html#braintree-sale">Inspect a Braintree SDK result</a> · '
        '<a href="usage.html#response-decision">Use decide() for the primary next step</a></p></section>',
        '</details>',
        '<details><summary>Local checkout and self-hosted API</summary>',
        '<section><h2>Install offline</h2>',
        f'<p>{inline(offline.splitlines()[0])}</p>',
        code_example(offline_commands, "shell", "Shell"), '</section>',
        '<section id="local-api"><h2>Run the HTTP API</h2>',
        f'<p>{inline(service.splitlines()[0])}</p>', code_example(setup, "shell", "Shell"),
        '<p>In another terminal, look up a code by its exact field.</p>',
        code_example(request, "shell", "curl"),
        '<p><a href="usage.html">See the lookup parameters, client calls and response fields.</a></p>',
        '</section></details>',
    ])


def example_result(command, catalog):
    """Resolve the documented four-part curl path against the current catalog."""
    path = urlsplit(command.removeprefix("curl ")).path
    parts = tuple(unquote(part) for part in path.split("/")[2:])
    if len(parts) == 4:
        entry = exact_catalog_entry(catalog, parts[:3], parts[3])
        if entry is not None:
            return {**entry, "dataVersion": catalog["dataVersion"]}
    raise ValueError(f"README example {path!r} has no exact catalog entry")


def stripe_catch_examples():
    """These fragments go inside the application's existing Stripe v1 exception handler."""
    examples = [
        ("JavaScript", """// Inside catch (err)
if (!(err instanceof Stripe.errors.StripeError)) {
  throw err;
}
if (err instanceof Stripe.errors.StripeConnectionError || !err.raw?.type) {
  throw err;
}

const payment = decline.stripe.error({ error: err.raw });"""),
        ("Python", """# Inside except stripe.StripeError as err:
if isinstance(err, stripe.APIConnectionError) or err.error is None:
    raise

payment = decline.stripe.error(err.json_body)"""),
        ("PHP", r"""// Inside catch (\Stripe\Exception\ApiErrorException $err)
if ($err instanceof \Stripe\Exception\ApiConnectionException || $err->getError() === null) {
    throw $err;
}

$payment = \Decline\decline()->stripe->error($err->getJsonBody());"""),
    ]
    return [code_example(source, label.lower(), label, run="stripe-error",
                         variables={"$payment" if label == "PHP" else "payment": "lookup"})
            for label, source in examples]


def merchant_vectors(catalog, schema, decision_schema, example_entry):
    root = Path(__file__).resolve().parents[1]
    suite = json.loads((root / "data/merchant-test-vectors.json").read_bytes())
    if suite["dataVersion"] != catalog["dataVersion"]:
        raise ValueError("Review merchant test vectors against the current catalog and update dataVersion.")

    hold = next(case for case in suite["cases"] if case["id"] == "authorize-net-hold")
    if any(example_entry[key] != value for key, value in hold["input"].items()):
        raise ValueError("The hold fixture and the documented lookup must identify the same entry.")
    decisions = []
    for case in suite["cases"]:
        expected = case["expected"]
        if case["method"] == "lookup":
            decisions.append(expected)
        else:
            if expected.get("primary"):
                decisions.append(expected["primary"])
            decisions.extend(signal["result"] for signal in expected.get("signals", []))

    coverage = []
    remaining = []
    for field, label in (("reason", "reasons"), ("baseAction", "actions")):
        values = {row[field] for row in catalog_entries(catalog)}
        covered = values.intersection(result.get(field) for result in decisions)
        coverage.append(f"{len(covered)} of {len(values)} {label}")
        names = ", ".join(f"<code>{escape(value)}</code>" for value in sorted(values - covered))
        if names:
            remaining.append(f"<p>Other {label}: {names}.</p>")

    return "\n".join([
        '<h3 id="merchant-test-vectors">Test payment handling in your app</h3>',
        '<p>Download the <a href="merchant-test-vectors.json" download>merchant test vectors (JSON)</a>. '
        'Pin the fixture file and the client to the same Git commit in CI. Each case gives the method, '
        'input, expected fields and origin. Compare error objects and unknown-code results in full. '
        'For HTTP, CLI and MCP, remove <code>code</code> from expected unmapped results, including those in signals. '
        'For other objects, match the listed fields recursively. Arrays must match in order and length. '
        'For lookups, <code>codeRange</code> appears only on range matches. Cases with <code>httpStatus</code> '
        'also run through GET lookup. Inspection cases run through POST on the self-hosted API.</p>',
        '<p>The ACH pairs show how to keep sources attached to the right response. Dwolla and Nacha '
        'each explain <code>R01</code>. In these fixtures, Dwolla returns unknown for <code>R24</code>. '
        'The separate Nacha return record identifies a duplicate entry.</p>',
        code_example('''import assert from "node:assert/strict";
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
assert.equal(payment.baseAction, hold.expected.baseAction);''', "javascript", "JavaScript", variables={"hold": "hold", "payment": "hold-payment"}, run="merchant-vector"),
        f'<p>These {len(suite["cases"])} cases exercise {" and ".join(coverage)} in the catalog.</p>',
        '<details><summary>Catalog outcomes outside this sample</summary>', *remaining, '</details>',
        '<aside id="result-fields" aria-label="Result fields" hidden></aside>',
        preview_templates(schema, hold, example_entry, decision_schema["$defs"]["Decision"]),
    ])


def post_example(route, payload):
    return f"curl --json @- http://127.0.0.1:3000/v1/{route} <<'JSON'\n{json.dumps(payload, indent=2)}\nJSON"


def batch_and_detection():
    body = {"transactionResponse": {"responseCode": "4"}}
    request = {"processor": "authorize.net", "operation": "transaction", "response": body}
    overlap = {**body, "error": {"decline_code": "insufficient_funds"}}
    unknown = {"status": "declined"}

    return "\n".join([
        '<section id="inspect-batch"><h2>Inspect a batch</h2>',
        '<p>Pass an array of inspection requests. Each response stays at its input position, '
        'including <code>{error: "invalid_input"}</code> for an invalid item. '
        'Submit at most 1,000 items. A larger batch returns <code>{error: "invalid_input"}</code> '
        'for the whole batch and HTTP returns status 413. Send the array directly as the JSON body.</p>',
        '<div class="example-grid">',
        code_example("""import { inspectBatch } from "@pwngh/decline";

const request = {
  processor: "authorize.net",
  operation: "transaction",
  response: { transactionResponse: { responseCode: "4" } },
};

const results = inspectBatch([request, null]);""",
                     "javascript", "JavaScript", variables={"results": "batch"}, key="batch"),
        code_example("""from decline import inspect_many

request = {
    "processor": "authorize.net",
    "operation": "transaction",
    "response": {"transactionResponse": {"responseCode": "4"}},
}

results = inspect_many([request, None])""",
                     "python", "Python", variables={"results": "batch"}, key="batch"),
        code_example(r"""<?php

use function Decline\inspectBatch;

require_once __DIR__ . '/vendor/autoload.php';

$request = [
    'processor' => 'authorize.net',
    'operation' => 'transaction',
    'response' => ['transactionResponse' => ['responseCode' => '4']],
];

$results = inspectBatch([$request, null]);""",
                     "php", "PHP", variables={"$results": "batch"}, key="batch"),
        '</div>',
        code_example(post_example("inspect/batch", [request, None]), "shell", "curl"),
        '</section>',
        '<section id="inspect-detect"><h2>Detect the operation and inspect</h2>',
        '<p>Pass a parsed response object. One matching operation adds <code>detectedOperation</code> '
        'to the inspection. Several matches return <code>ambiguous_operation</code> with '
        '<code>candidates</code>. With no match, the result is <code>unrecognized_operation</code>. '
        'If you know the operation, call <code>inspect</code> with it explicitly. '
        'The HTTP endpoint accepts the response object as its JSON body and returns 400 '
        'for either detection error.</p>',
        '<div class="example-grid">',
        code_example("""import { detectAndInspect } from "@pwngh/decline";

const detected = detectAndInspect({
  transactionResponse: { responseCode: "4" },
});

if ("detectedOperation" in detected) {
  console.log(detected.detectedOperation);
}""", "javascript", "JavaScript", variables={"detected": "detection"}, key="detection"),
        code_example("""from decline import detect_and_inspect

response = {
    "transactionResponse": {"responseCode": "4"},
    "error": {"decline_code": "insufficient_funds"},
}
detected = detect_and_inspect(response)

error = detected.get("error")
if error:
    print(error)""",
                     "python", "Python", variables={"detected": "detection"}, key="detection"),
        code_example(r"""<?php

use function Decline\detectAndInspect;

require_once __DIR__ . '/vendor/autoload.php';

$detected = detectAndInspect(['status' => 'declined']);

if (isset($detected['error'])) {
    echo "{$detected['error']}\n";
}""", "php", "PHP", variables={"$detected": "detection"}, key="detection"),
        '</div>',
        code_example("\n\n".join(post_example("inspect/detect", payload) for payload in (body, overlap, unknown)),
                     "shell", "curl"),
        '</section>',
    ])


def usage(readme, schema, decision_schema, catalog, responses):
    parts = readme_sections(readme)
    service = parts["Local HTTP API"]
    _, command = fences(service)
    entry = example_result(command, catalog)
    root = Path(__file__).resolve().parents[1]
    examples = root / "docs/examples"
    handler = (examples / "route-payment.mjs").read_text(encoding="utf-8").rstrip("\n")
    webhook = (examples / "stripe-webhook.mjs").read_text(encoding="utf-8").rstrip("\n")
    registration = root / "skills/decline/references/registration.md"
    published = registration.read_text(encoding="utf-8").split("## Use a local installation")[0]
    setup = readme_sections(published)
    codex, = fences(setup["Codex"])
    claude, = fences(setup["Claude Code"])
    mcp_config, = fences(setup["Cursor and Claude Desktop"])
    launch, = fences(parts["MCP"])
    server = json.loads(mcp_config)["mcpServers"]["decline"]
    if launch != " ".join([server["command"], *server["args"]]) or not all(
        command.splitlines()[0].endswith(" -- " + launch) for command in (codex, claude)
    ):
        raise ValueError("MCP registrations must launch the server pinned in README.md")
    path = urlsplit(command.removeprefix("curl ")).path.lstrip("/") + "/index.json"
    published = (f'<p><a href="{escape(path)}">Open this response as JSON</a></p>'
                 if path in responses else "")
    clients = [
        code_example(fences(parts[language])[0], language.lower(), language, heading=True,
                     variables={"$payment" if language == "PHP" else "payment": "hold-payment"}, run="hold-status")
        for language in ("JavaScript", "Python", "PHP")
    ]
    return "\n".join([
        '<p class="lead">Look up the code in the field that produced it. '
        'The local HTTP API and offline clients return the same match.</p>',
        '<section id="local-api"><h2>Start the local API</h2>',
        '<p><strong>Run</strong> uses example data in this tab. To use curl, start the server on your computer. '
        'GitHub Pages serves the debugger and static files only.</p>',
        server_start(), '</section>',
        '<section><h2>REST request</h2>',
        code_example('GET /v1/{processor}/{api}/{field}/{code}', "http", "HTTP"),
        '<p>Supply the exact processor, response field and code as strings. '
        'Preserve case, spaces and leading zeros. Percent-encode each path segment. '
        'You can omit the API segment when the field identifies one profile for that processor. '
        '<code>GET /v1/processors</code> lists the profiles and their fields.</p>',
        code_example(command, "shell", "curl", run="hold-lookup"), f'<p>{inline(service.splitlines()[-1])}</p>', '</section>',
        '<section id="catalog-discovery"><h2>Discover codes and vocabulary</h2>',
        '<p>On the self-hosted API, <code>GET /v1/{processor}/codes</code> returns <code>processor</code>, '
        '<code>dataVersion</code> and <code>profiles</code>. Each profile names its <code>api</code> and maps '
        'each exact field to a sorted list of code strings, including every value in a documented range. '
        'An unknown processor returns <code>404</code>.</p>',
        code_example("curl http://127.0.0.1:3000/v1/braintree/codes\ncurl http://127.0.0.1:3000/v1/vocabulary",
                     "shell", "curl"),
        '<p><code>GET /v1/vocabulary</code> returns <code>dataVersion</code> and the entry schema’s '
        '<code>vocabulary</code>. For example, <code>vocabulary.baseAction</code> lists the values a lookup '
        'can return for the next step.</p>',
        '<p>To see what changed in the installed catalog, request <code>GET /v1/version</code>. '
        'Resolve its <code>changelog</code> link relative to the response URL. The report identifies '
        'both snapshots by data version and SHA-256 and lists the added, removed and changed codes '
        'and fields.</p></section>',
        '<section id="http-decide"><h2>Get the next step for a code</h2>',
        '<p>Call <code>GET /v1/decide</code> on the self-hosted API. Supply the exact field when the processor '
        'has several. Add <code>api</code> when two profiles use the same field. A Nacha return needs only '
        'its processor and code. Send only code fields and supported result letters. Configure reverse proxies '
        'and access logs to omit query strings.</p>',
        code_example("curl 'http://127.0.0.1:3000/v1/decide?processor=nacha&code=R24'", "shell", "Nacha return", run="nacha-decision"),
        '<p>For <code>R24</code>, <code>reason</code> is <code>duplicate</code> and <code>action</code> is '
        '<code>check_status_first</code>. <code>staffText</code> explains why, and <code>sources</code> '
        'provides the dated evidence. An unmapped code returns <code>404</code> with '
        '<code>reason: "unknown"</code> and the catalog version.</p>',
        '<h3 id="offline-decide">Make the same decision offline</h3>',
        '<div class="example-grid">',
        code_example("""import { decide } from "@pwngh/decline";

const result = decide({ processor: "nacha", code: "R24" });

if ("action" in result) {
  console.log(result.reason, result.action);
}""", "javascript", "JavaScript", variables={"result": "field-decision"}, run="nacha-decision"),
        code_example("""from decline import decide

result = decide({"processor": "nacha", "code": "R24"})

if "action" in result:
    print(result["reason"], result["action"])""",
                     "python", "Python", variables={"result": "field-decision"}, run="nacha-decision"),
        code_example(r"""<?php

use function Decline\decide;

require_once __DIR__ . '/vendor/autoload.php';

$result = decide(['processor' => 'nacha', 'code' => 'R24']);

if (isset($result['action'])) {
    echo "{$result['reason']} {$result['action']}\n";
}""", "php", "PHP", variables={"$result": "field-decision"}, run="nacha-decision"),
        '</div>',
        code_example(" \\\n  ".join([
            "curl --get 'http://127.0.0.1:3000/v1/decide'",
            "--data-urlencode 'processor=authorize.net'",
            "--data-urlencode 'api=json'",
            "--data-urlencode 'field=transactionResponse.responseCode'",
            "--data-urlencode 'code=4'",
            "--data-urlencode 'avs=A'",
        ]), "shell", "Held transaction with AVS", run="hold-avs"),
        '<p>The transaction stays <code>held_for_review</code>. AVS result <code>A</code> adds a cited observation '
        'that the street address matched and the ZIP differed. Supply the result letter from the same transaction. '
        'The JSON profile accepts AVS for response codes 2, 3 and 4 and for '
        '<code>transactionResponse.errors[].errorCode</code> 27.</p>',
        '<p><code>usedContext</code> lists the inputs that contributed to the answer. '
        '<code>wouldChangeWith</code> names the fields that additional context could refine. '
        'The current catalog supplies base actions. Retry schedules require an applicable rule. '
        'The decision includes <code>processorDeclineType</code> and <code>networkDeclineCategory</code> '
        'when the matched field supplies them. Use the separate <code>customerText</code> helper for checkout wording.</p>',
        '<h3 id="response-decision">Get the primary decision from a response</h3>',
        '<p>Pass the response and the same processor and operation you use for <code>inspect</code>. '
        'A held transaction with an address mismatch still needs a status check.</p>',
        code_example('''import { decide } from "@pwngh/decline";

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
}''', "javascript", "JavaScript", key="response-decision",
                     variables={"report": "decision-report", "primaryDecision": "primary-decision"}),
        code_example(post_example("decide", {
            "processor": "authorize.net",
            "operation": "transaction",
            "response": {"transactionResponse": {"responseCode": "4", "avsResultCode": "N"}},
        }), "shell", "curl"),
        '<p>On the command line, pipe the bare response to <code>decline decide --processor ID</code>. '
        'An <a href="#mcp">MCP client</a> calls the <code>decide</code> tool with the same three fields. '
        'All three need version 0.74.0 or later.</p>',
        '<p><code>report</code> contains the complete inspection, including unmapped codes and separate advice. '
        '<code>primaryDecision</code> describes the selected field and is <code>null</code> for an unresolved '
        'primary. Check for an <code>error</code> on the outer result when processing arbitrary input. '
        'A decision that requires an unsupported rule has <code>error: "decision_unavailable"</code>.</p>',
        '<p>Check <code>stops</code> even if the primary decision is null. Each <code>stop</code> or '
        '<code>stop_recurring</code> action points to its evidence at <code>report.signals[stop.signalIndex]</code>. '
        'For example, Braintree processor response 2001 says to contact the customer, while merchant advice 21 '
        'says to stop recurring payments. An empty list gives no permission to retry.</p>',
        '<p>Only those two actions appear in <code>stops</code>. Check each signal’s result separately for '
        '<code>baseAction: "pause_customer_transfers"</code> and <code>cardStatus: "retire"</code>. '
        'For example, Stripe’s <code>lost_card</code> calls for a new card and retirement of the old one '
        'even when the stop list is empty.</p>',
        '<p>A decision describes the selected field. For example, Authorize.net response code 1 reports an '
        'approval, but an outer <code>messages.resultCode</code> of <code>Error</code> can make the operation '
        'a request error. Send the complete response to <code>POST /v1/decide</code> '
        'to read its outcome and accompanying signals. The self-hosted <code>/openapi.json</code> describes both routes.</p></section>',
        '<section><h2 id="http-inspect">Inspect a response over HTTP</h2>',
        '<p>On your own server, POST the same processor, operation and response you pass to '
        '<code>inspect</code>. Send at most 64 KiB of UTF-8 JSON. This example inspects a '
        'reporting error returned by Authorize.net.</p>',
        code_example(post_example("inspect", {
            "processor": "authorize.net",
            "operation": "getTransactionDetails",
            "response": {"messages": {"resultCode": "Error", "message": {"code": "E00007"}}},
        }), "shell", "curl", run="reporting-error"),
        '<p>A complete inspection returns <code>200</code>, including when a field is unmapped. '
        'An invalid request or missing required operation returns <code>400</code>. The server returns '
        '<code>413</code> for an oversized body and <code>415</code> for an unsupported media type or encoding.</p>',
        '</section>',
        batch_and_detection(),
        '<section id="container"><h2>Run the API in Docker</h2>',
        '<p>From the repository root, build the image and publish port 3000 on loopback.</p>',
        code_example("docker build -t decline-api .\ndocker run --rm -p 127.0.0.1:3000:3000 decline-api",
                     "shell", "Shell"),
        '<p><code>GET /healthz</code> returns the catalog version. <code>GET /openapi.json</code> describes '
        'the routes. Send a lookup’s <code>ETag</code> in <code>If-None-Match</code> to revalidate it.</p></section>',
        '<section id="http-pins"><h2>Keep a versioned API URL working</h2>',
        '<p>On a self-hosted Docker deployment, <code>/v1/</code> uses the live image. '
        '<code>/v1@{dataVersion}/</code> serves the routes, status codes and response bodies from the '
        'image you registered for that version. From a source checkout with Python 3.9+ and Docker Compose v2 '
        'or later, run:</p>',
        code_example("""pin_dir="$HOME/.local/share/decline-http"
mkdir -p "$pin_dir"
docker build -t decline-api .
image_id=$(docker image inspect --format '{{.Id}}' decline-api)
python3 scripts/http_pins.py add "$pin_dir/pins" "$image_id"
python3 scripts/http_pins.py compose "$pin_dir/pins" "$image_id" > "$pin_dir/compose.new" &&
  mv "$pin_dir/compose.new" "$pin_dir/compose.json" &&
  docker compose -p decline-http -f "$pin_dir/compose.json" up -d --remove-orphans""", "shell", "Shell"),
        code_example(f"curl http://127.0.0.1:3000/v1@{catalog['dataVersion']}/authorize.net/json/transactionResponse.responseCode/4",
                     "shell", "Pinned lookup", run="hold-lookup"),
        '<p>To upgrade, rebuild the image and regenerate the Compose file with the new image ID. '
        'Run <code>add</code> for each new version you want to retain. The first registration owns that '
        'version even if a later build contains identical catalog data. Compose runs one service and '
        'creates one network per distinct retained or live image. Back up the pin directory and '
        'retained images with <code>docker image save</code> and restore images with '
        '<code>docker image load</code>. An unregistered version returns <code>404</code>. An unavailable '
        'registered service returns a gateway error.</p></section>',
        '<section><h2>Read the same code offline</h2>',
        '<div class="example-grid">', *clients, '</div>',
        '<p>The installed packages include TypeScript declarations, Python type hints and PHPStan signatures. '
        'See the <a href="https://github.com/pwngh/decline/blob/main/docs/javascript.md#type-checking" '
        'target="_blank" rel="noopener noreferrer" aria-describedby="external">type-checking guide</a> '
        'for narrowing matched, unknown and invalid results.</p></section>',
        '<section id="mcp"><h2>Use Decline with an MCP client</h2>',
        '<p>Use Node 22.12 or later. Choose one client. The first <code>npx</code> run may download the package. '
        'The server handles requests locally over stdio. Send only the response fields needed for diagnosis.</p>',
        code_example(codex, "shell", "Codex"),
        code_example(claude, "shell", "Claude Code"),
        '<p>For Cursor or Claude Desktop, merge this entry into your existing <code>mcpServers</code> '
        'configuration. Keep other servers in place.</p>',
        code_example(mcp_config, "json", "Cursor and Claude Desktop"),
        '<p>For a local install or the optional agent skill, follow the '
        '<a href="https://github.com/pwngh/decline/blob/main/skills/decline/references/registration.md" '
        'target="_blank" rel="noopener noreferrer" aria-describedby="external">registration guide</a>.</p>',
        '<h3>Try two questions</h3>',
        '<ol><li>“What does Braintree processor response code <code>2001</code> mean?”</li>'
        '<li>“The same transaction has merchant advice <code>21</code>. Inspect both fields and cite both sources.”</li></ol>',
        '<p>Expect insufficient funds and advice to contact the customer. The second answer must also say to '
        '<strong>stop the affected recurring payment</strong>. Check <code>dataVersion</code> against your pin.</p>',
        '<h3>Read all the signals</h3>',
        '<p>Check the server’s catalog version. The published 0.73.0 pin does not include '
        '<code>decide</code> or the 0.74.0 advice fields.</p>',
        '<p><code>lookup</code> takes an exact field and string code. <code>decide</code> and '
        '<code>inspect</code> take a processor, its response, and an operation when required. '
        '<code>decide</code> returns the suggested next step and every stop ahead of the inspection. '
        '<code>inspect_batch</code> takes <code>{items}</code> '
        'and returns <code>{results}</code> in the same order. <code>detect_and_inspect</code> takes <code>{response}</code> '
        'and reports an explicit diagnostic when the parsed response does not identify a single operation. '
        'The tools read the installed catalog and reply over stdio. '
        'Unmapped results omit the code in both text and structured content. '
        'On a field error, use the returned <code>choices</code> to select a field and API for that processor.</p>',
        '<p>Check every signal’s <code>result.baseAction</code>, even when <code>primary</code> is null. '
        'Report each <code>stop</code> and <code>stop_recurring</code> with its scope and source. '
        'Neither a missing stop nor a soft decline authorizes a retry. Check <code>cardStatus</code> and '
        '<code>pause_customer_transfers</code> separately.</p>',
        '<p>Send at most 1,000 items per batch. Each complete JSON-RPC request fits on one line of up to '
        '65,536 UTF-8 bytes. The limit excludes the terminating LF and counts any preceding CR. '
        'For larger requests, the server returns <code>-32600</code> '
        'with the request ID when it can read the outer envelope. Malformed or excessively large envelopes '
        'may prevent identification. Split large batches and omit unrelated data.</p></section>',
        '<section id="official-sdks"><h2>Using with official provider SDKs</h2>',
        '<h3 id="sdk-replies">Choose the right Node SDK input</h3>',
        '<p>Save <a href="examples/sdk-replies.mjs" download>sdk-replies.mjs</a> beside your handler. '
        'With <code>@pwngh/decline</code> installed, use <code>import * as sdk from "./sdk-replies.mjs";</code> '
        'and call the recipe for the request you made. CI runs each official SDK against offline replies.</p>',
        '<div class="table-scroll decision-fields sdk-inputs"><table><thead><tr><th scope="col">SDK and version</th>'
        '<th scope="col">Call in your handler</th></tr></thead><tbody>',
        '<tr><th scope="row">Stripe 23.3.0</th><td><code>sdk.stripeCard(err, Stripe)</code><br>'
        'Pass your Stripe import with the caught card error. The recipe reads <code>err.raw</code>. '
        'The exception alone produces no signals. Mapping <code>error.advice_code</code> requires 0.74.0. '
        'With 0.73.0 the recipe marks advice incomplete. Check every stop and review raw network codes separately.</td></tr>',
        '<tr><th scope="row">Braintree 3.41.1</th><td><code>sdk.braintreeSale(sale)</code><br>'
        'Pass the failed sale result. For local batch inspection or detection use <code>sdk.braintreeFields(sale)</code>. '
        'A spread can carry a reference to the gateway.</td></tr>',
        '<tr><th scope="row">Adyen 32.3.0</th><td><code>sdk.adyenPayment(payment)</code><br>'
        'Pass the Checkout <code>PaymentResponse</code>. A refusal reason can stop a recurring payment. '
        'Review <code>additionalData.merchantAdviceCode</code> separately when present.</td></tr>',
        '<tr><th scope="row">Square 47.0.0</th><td><code>sdk.squareError(err)</code><br>'
        'Pass the caught <code>SquareError</code>. The recipe reads its <code>body</code>.</td></tr>',
        '<tr><th scope="row">PayPal 2.5.0</th><td><code>sdk.paypalOrder(reply)</code> or '
        '<code>sdk.paypalCaptureError(err)</code><br>Keep the original <code>getOrder()</code> reply or '
        'caught capture error. The typed <code>result</code> renames fields and can hide payment advice '
        '<code>21</code> even on a completed order.</td></tr>',
        '<tr><th scope="row">Authorize.net 1.0.10</th><td><code>sdk.authorizeTransaction(reply)</code><br>'
        'Pass the <code>CreateTransactionResponse</code>. Transaction status <code>4</code> is a hold, '
        'even with an AVS mismatch.</td></tr></tbody></table></div>',
        '<p>The summaries omit raw codes. Keep SDK objects, projected fields and offline unknowns out of logs and prompts. '
        'If <code>incomplete</code> is true, review the original locally. Always check <code>signals</code> and '
        '<code>stops</code>, even with no primary result. An empty list never authorizes retry.</p>',
        '<h3 id="stripe-snapshot">Inspect a Stripe snapshot event</h3>',
        '<p>After your Stripe SDK verifies a '
        '<a href="https://docs.stripe.com/api/events/types#event_types-payment_intent.payment_failed" '
        'target="_blank" rel="noopener noreferrer" aria-describedby="external">snapshot event</a>, '
        'pass it to this function. It reads the PaymentIntent’s '
        '<a href="https://docs.stripe.com/api/payment_intents/object#payment_intent_object-last_payment_error" '
        'target="_blank" rel="noopener noreferrer" aria-describedby="external"><code>last_payment_error</code></a> '
        'and looks up the decline code, falling back to the error code or type.</p>',
        code_example(webhook, "javascript", "Stripe · JavaScript", run="stripe-webhook"),
        '<p>A matched result includes <code>reason</code>, <code>baseAction</code> and <code>cardStatus</code>. '
        'Other events, unexpected objects and missing errors return <code>null</code>.</p>',
        '<p>To include <code>error.advice_code</code>, call <code>decline.inspect({ processor: "stripe", response: event })</code> '
        'with the decoded, verified full snapshot or pass the decoded PaymentIntent as <code>response</code>. '
        'Use a dictionary in Python or a decoded associative array or <code>stdClass</code> in PHP. '
        '<code>last_payment_error</code> describes the previous confirmation. Read the PaymentIntent’s '
        '<code>status</code> for its current state.</p>',
        '<h3 id="stripe-exceptions">Catch a Stripe API error</h3>',
        '<p>Inside your existing Stripe v1 request handler, use the Decline imports above. '
        'In JavaScript, also <code>import Stripe from "stripe"</code>. In Python, <code>import stripe</code>. '
        'Each snippet rethrows connection failures. The Node SDK exposes the inner error as <code>err.raw</code>. '
        'Python’s <code>err.json_body</code> already includes the outer <code>error</code> key. '
        'Pass that dictionary as one argument.</p>',
        '<div class="example-grid">', *stripe_catch_examples(), '</div>',
        '<p>The webhook and exception examples each return one lookup. Before a retry, get a '
        '<a href="#response-decision">response decision</a> for the original Stripe reply and read <code>stops</code>. '
        'A separate <code>error.advice_code</code> can prohibit another attempt on this payment.</p>',
        '<p>Tested with '
        '<a href="https://github.com/stripe/stripe-node/blob/v23.2.0/src/Error.ts" target="_blank" '
        'rel="noopener noreferrer" aria-describedby="external">stripe-node 23.2.0</a>, '
        '<a href="https://github.com/stripe/stripe-python/blob/v17.1.0/stripe/_error.py" target="_blank" '
        'rel="noopener noreferrer" aria-describedby="external">stripe-python 17.1.0</a> and '
        '<a href="https://github.com/stripe/stripe-php/blob/v23.1.0/lib/Exception/ApiErrorException.php" '
        'target="_blank" rel="noopener noreferrer" aria-describedby="external">stripe-php 23.1.0</a>.</p>',
        '<h3 id="braintree-sale">Inspect a failed Braintree sale</h3>',
        '<p>Pass the <a href="https://developer.paypal.com/braintree/docs/reference/general/result-objects/node" '
        'target="_blank" rel="noopener noreferrer" aria-describedby="external">result</a> from your existing '
        '<code>gateway.transaction.sale()</code> call. If validation fails without a transaction, '
        'read <code>result.errors</code> in your handler.</p>',
        code_example("""import { decline } from "@pwngh/decline";

let report = null;

if (result.success === false && result.transaction) {
  report = decline.inspect({
    processor: "braintree",
    operation: "transaction",
    response: result,
  });
}""", "javascript", "Braintree Node SDK 3.41.1", variables={"report": "optional-inspection"}, run="braintree-sale"),
        code_example(r"""$report = null;

if ($result->success === false && isset($result->transaction)) {
    $report = \Decline\inspect([
        'processor' => 'braintree',
        'response' => $result,
    ]);
}""", "php", "Braintree PHP SDK 6.40.1", variables={"$report": "optional-inspection"}, run="braintree-sale"),
        '<p>In PHP, pass the SDK transaction directly or its successful or failed result. '
        'Decline reads its populated transaction properties using the existing <code>braintree / node</code> catalog profile. '
        'The SDK treats null properties as absent. A result without a transaction returns <code>invalid_input</code>. '
        'For validation failures, read <code>$result-&gt;errors</code>. '
        '<a href="https://developer.paypal.com/braintree/docs/reference/response/transaction/php/" '
        'target="_blank" rel="noopener noreferrer" aria-describedby="external">PHP transaction reference</a> · '
        '<a href="https://github.com/braintree/braintree_php/blob/5b201c452ece50dc96c2125f76843a5a76ef6022/lib/Braintree/TransactionGateway.php#L1017-L1039" '
        'target="_blank" rel="noopener noreferrer" aria-describedby="external">SDK result types</a></p>',
        '<p>When a report is available, read <code>report.primary</code> for the detail that explains the failed authorization, gateway check or settlement. '
        'If the detail is missing or conflicts with the status, the status stays primary. '
        'Processor code <code>2001</code> means insufficient funds. Read <code>report.signals</code> for the separate <a href="https://developer.paypal.com/braintree/docs/reference/general/merchant-responses/merchant-advice-codes" '
        'target="_blank" rel="noopener noreferrer" aria-describedby="external">merchant advice</a> '
        '<code>03</code> says to stop attempts on this payment. Advice <code>21</code> says to stop the '
        'recurring payment it applies to.</p>',
        '<h4 id="braintree-advice">Identify the payment covered by merchant advice</h4>',
        '<p>Save the <a href="examples/braintree-advice.mjs" download>JavaScript example</a> beside '
        'your handler. Pass the sale result and the recurring debit your app recorded. Match its '
        '<code>merchantAccountId</code> and <code>transactionId</code> to the Braintree transaction. '
        'Its <code>agreementId</code> identifies the agreement charged by that attempt. '
        'Omit the debit if you cannot establish the link.</p>',
        code_example('import { readMerchantAdvice } from "./braintree-advice.mjs";\n\n'
                     'const { report, advice, appliesTo } = readMerchantAdvice(\n  result,\n  recurringDebit,\n);',
                     "javascript", "JavaScript", key="braintree-advice", variables={"report": "inspection", "advice": "merchant-advice",
                                                          "appliesTo": "advice-target"}),
        '<p><code>report.primary</code> describes the transaction. <code>advice</code> carries the separate '
        'lookup, including citations for a match. <code>appliesTo</code> identifies the declined transaction for <code>03</code> '
        'or the matched agreement for <code>21</code>. A null target means the example identified no payment '
        'or agreement to act on.</p>',
        '<h3 id="square-payment-errors">Inspect Square payment errors</h3>',
        '<p>With an initialized Square Node 46.1.0 client, '
        'read request errors from the reply and card errors from the returned payment. '
        'The SDK decodes <code>card_details</code> as '
        '<a href="https://github.com/square/square-nodejs-sdk/blob/196754a1a80b441f5ab80728076dba82d0e8a79e/src/serialization/types/Payment.ts#L42-L43" '
        'target="_blank" rel="noopener noreferrer" aria-describedby="external"><code>cardDetails</code></a>.</p>',
        code_example("""import { decline } from "@pwngh/decline";

const reply = await client.payments.get({ paymentId });
const payment = reply.payment;
const card = payment?.sourceType === "CARD" ? payment.cardDetails : null;

const requestReport = decline.inspect({ processor: "square", response: reply });
const cardReport = card
  ? decline.inspect({ processor: "square", response: card })
  : null;""",
                     "javascript", "Square · JavaScript",
                     variables={"requestReport": "inspection", "cardReport": "optional-inspection"}, run="square-payment"),
        '<p>Read <code>payment?.status</code> for the payment state. Each entry in <code>signals</code> '
        'identifies the field and zero-based error index. A valid unmapped code keeps its value and returns '
        '<code>reason: "unknown"</code>. An empty error list yields zero signals.</p>',
        '<p>In the request’s <code>catch (err)</code> block, use the original body from '
        '<a href="https://github.com/square/square-nodejs-sdk/blob/196754a1a80b441f5ab80728076dba82d0e8a79e/src/errors/SquareError.ts#L38-L65" '
        'target="_blank" rel="noopener noreferrer" aria-describedby="external"><code>SquareError</code></a>. '
        'Import it from <code>"square"</code>. The SDK can synthesize a fallback error when the response has no v2 error list.</p>',
        code_example("""if (!(err instanceof SquareError) || !Array.isArray(err.body?.errors)) {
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
}""",
                     "javascript", "Square · request failure",
                     variables={"requestReport": "inspection", "result": "lookup"}, run="square-error"),
        '<h3 id="affinipay-failed-charge">Read a failed AffiniPay charge event</h3>',
        '<p>After your application verifies a '
        '<a href="https://developers.8am.com/reference/api.html#transactionfailed" target="_blank" '
        'rel="noopener noreferrer" aria-describedby="external"><code>transaction.failed</code> webhook</a>, '
        'pass the event with its <code>data</code> object intact. Inspect the failed charge’s '
        '<code>failure_code</code> for the cause.</p>',
        code_example('const report = decline.inspect({ processor: "affinipay", response: event });',
                     "javascript", "AffiniPay · JavaScript", variables={"report": "inspection"}, run="affinipay-event"),
        '<p>For <code>settlement_failed</code>, the primary reason is <code>settlement_failure</code> '
        'and the next step is <code>check_status_first</code>.</p>',
        '<h3 id="plaid-auth-error">Catch a Plaid Auth Get error</h3>',
        '<p>Inside <code>catch (err)</code> for <code>await client.auth.get(request)</code> on API version <code>2020-09-14</code>, check for the '
        '<a href="https://github.com/plaid/plaid-node/blob/54c0b38e797d1c6c3b9d804d8b547fc53d9b5b58/src/errors/PlaidError.ts" '
        'target="_blank" rel="noopener noreferrer" aria-describedby="external">plaid-node 52.0.0 error</a>. '
        'Import <code>{ PlaidError }</code> from <code>"plaid"</code> alongside your SDK client.</p>',
        code_example("""if (!(err instanceof PlaidError)) {
  throw err;
}

const body = err.body;
if (typeof body?.error_type !== "string" || !body.error_type.trim()) {
  throw err;
}

const failure = decline.plaid.authError({ error_code: body.error_code });
if ("error" in failure) {
  throw err;
}""", "javascript", "Plaid · JavaScript", variables={"failure": "lookup"}, run="plaid-error"),
        '<p>With <a href="https://github.com/plaid/plaid-python/blob/00e9611950656a60d72bc2b46f113ca2670321c3/MIGRATION.md#update-error-handling" '
        'target="_blank" rel="noopener noreferrer" aria-describedby="external">plaid-python 48.0.0</a>, '
        'pass the exception from <code>client.auth.get</code> or its parsed <code>PlaidError</code> body '
        'to <code>decline.plaid.auth_error</code>. The helper reads the published error code locally.</p>',
        code_example("""from decline import decline
from plaid.core.api_error import ApiError

try:
    response = client.auth.get(access_token=access_token)
except ApiError as error:
    failure = decline.plaid.auth_error(error)
    if "error" in failure:
        raise""", "python", "Plaid · Python", variables={"failure": "lookup"}, run="plaid-error"),
        '<p>For <code>ITEM_LOGIN_REQUIRED</code>, the result has <code>reason = authentication_required</code> '
        'and <code>baseAction = reconnect_bank</code>. A valid, unmapped code keeps its original value '
        'and returns <code>reason = unknown</code>.</p>',
        '<h3 id="dwolla-transfer-failure">Read the reason for a failed Dwolla bank transfer</h3>',
        '<p>Use your <a href="https://developers.dwolla.com/docs/sdks-tools/python#tokens" target="_blank" '
        'rel="noopener noreferrer" aria-describedby="external">dwollav2 2.3.0 application token</a> and the '
        'transfer URL from your payment record. For a verified <code>customer_transfer_failed</code> webhook, '
        'use <code>event["_links"]["resource"]["href"]</code> as the transfer URL. The event topic tells you '
        'that the transfer failed. The <a href="https://developers.dwolla.com/docs/transfer-failures" '
        'target="_blank" rel="noopener noreferrer" aria-describedby="external">failure resource</a> '
        'contains the bank’s return code.</p>',
        code_example("""from decline import decline

transfer = app_token.get(transfer_url).body
state = decline.dwolla.transfer(transfer)
failure = None

if transfer["status"] == "failed":
    failure_url = transfer.get("_links", {}).get("failure", {}).get("href")
    if failure_url:
        failure = decline.dwolla.failure(app_token.get(failure_url).body)""", "python", "Dwolla · Python",
                     variables={"state": "lookup", "failure": "optional-provider"}, run="dwolla-failure"),
        '<p><code>state</code> describes the transfer. Without a failure link, <code>failure</code> stays '
        '<code>None</code>. For <code>R01</code>, <code>failure["reason"]</code> is '
        '<code>insufficient_funds</code>. An unmapped return code keeps its value and gives '
        '<code>reason = unknown</code>. A <a href="https://developers.dwolla.com/docs/api-reference/transfers/retrieve-a-transfer-failure-reason" '
        'target="_blank" rel="noopener noreferrer" aria-describedby="external">403 or 404 response</a> '
        'raises <code>dwollav2.Error</code> in your request handler.</p>',
        '<h3 id="adyen-checkout">Read an Adyen Checkout payment response</h3>',
        '<p>Pass the <code>paymentResponse</code> returned by <code>PaymentsApi.payments()</code> or '
        '<code>PaymentsApi.paymentsDetails()</code> in <a href="https://github.com/Adyen/adyen-node-api-library/blob/'
        '71f66e15a6aa41e7aee7b7ec4e11d58d0a0566c6/src/services/checkout/paymentsApi.ts" '
        'target="_blank" rel="noopener noreferrer" aria-describedby="external">Adyen Node 32.3.0 (Checkout v72)</a>.</p>',
        code_example("""const report = decline.inspect({
  processor: "adyen",
  operation: "payment",
  response: paymentResponse,
});

if ("error" in report) {
  console.error("Inspection failed", report.error);
} else {
  const { primary, signals } = report;
  console.log(primary?.reason, signals.length);
}""", "javascript", "JavaScript", variables={"primary": "primary", "signals": "signals"}, run="adyen-payment"),
        '<p>For <code>resultCode="Refused"</code>, <code>primary.reason</code> is <code>payment_declined</code>. '
        'A <code>refusalReasonCode</code> of <code>"12"</code> adds an <code>insufficient_funds</code> signal. '
        'Handle the authorization outcome in your verified '
        '<a href="https://docs.adyen.com/development-resources/webhooks/webhook-types" target="_blank" '
        'rel="noopener noreferrer" aria-describedby="external">Standard webhook</a> using the '
        '<code>AUTHORISATION</code> event’s <code>success</code> field.</p></section>',
        '<section id="response-contract"><h2>Response contract &amp; integration patterns</h2>',
        '<p>See the <a href="reference.html#outputs">API Reference for output fields, enums and errors</a>.</p>',
        '<h3 id="lookup-result">Result for the request above</h3>',
        code_example(json.dumps(entry, ensure_ascii=False, indent=2), "json", "JSON",
                     source_urls=[source["url"] for source in entry["sources"]]),
        '<p><strong>Lookup key.</strong> Read <code>processor</code>, <code>api</code>, '
        '<code>field</code> and <code>code</code> together. Here, <code>"4"</code> belongs '
        'to the Authorize.net JSON transaction status field.</p>',
        '<p><strong>Decision.</strong> <code>held_for_review</code> is a gateway state. '
        'Check the transaction status before another attempt. Leave the saved card unchanged.</p>',
        published,
        '<h3>Route a lookup result</h3>',
        '<p>Pass the lookup result and your app’s handlers for the current transaction. '
        'If a response helper finds several matches, select the relevant one. '
        'For a matched code, apply any saved-card instruction, then route the payment action.</p>',
        code_example(handler, "javascript", "JavaScript", key="routing"),
        merchant_vectors(catalog, schema, decision_schema, entry),
        '<h3>Validate a catalog entry</h3>',
        '<p>Validate entries from the '
        '<a href="https://github.com/pwngh/decline/blob/main/data/catalog.json" target="_blank" '
        'rel="noopener noreferrer" aria-describedby="external">catalog</a> against the '
        '<a href="https://github.com/pwngh/decline/blob/main/contracts/entry.schema.json" target="_blank" '
        'rel="noopener noreferrer" aria-describedby="external">entry schema</a>. '
        'In the catalog, use the <code>processor|api|field</code> key in <code>entriesByScope</code> '
        'and select the code in <code>exact</code> or the stored entry in <code>ranges</code>. '
        'Replace <code>sourceIds</code> with <code>sources</code> by resolving each zero-based index '
        'against the top-level <code>sources</code> array in order.</p>',
        '<p>For a matched lookup response, validate the hydrated entry after removing <code>dataVersion</code>.</p>',
        '<p>See <a href="reference.html#calls">catalog pin parameters</a> in the API Reference.</p>',
        '</section>',
    ])
