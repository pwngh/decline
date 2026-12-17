"""Execute the public guide in the installed consumer and keep its sources for strict checks."""

import json
import os
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import sys

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "test")]
from check_public_examples import public_examples
from guide_fixtures import wrap, write_fixtures


cli = "./node_modules/.bin/decline"
package = Path("node_modules/@pwngh/decline")
assert (package / "README.md").read_bytes() == (ROOT / "README.md").read_bytes()
held = "held_for_review check_status_first"
stopped = "insufficient_funds contact_customer\nstop_recurring"
outputs = {
    "Inspect Square errors": "insufficient_funds contact_customer",
    "Look up an exact field": "insufficient_funds contact_customer",
    "Keep the field with an unknown code": "transactionResponse.responseCode unknown",
    "Inspect all fields in a response": "processorResponseCode contact_customer\nmerchantAdviceCode stop_recurring",
    "Customer guidance during checkout": "Please check your card’s security code.",
    "Check a proposed Visa reattempt": "same_credential_prohibited",
    "Gateway examples": "expired_card contact_customer",
    "inspect-payment": stopped,
    "nacha-decision": "duplicate check_status_first",
    "response-decision": "check_status_first [ 'avs' ]\n2",
    "hold-status": held,
    "adyen-payment": "payment_declined 2",
}
detection = {
    "js": "authorizeNet.transaction",
    "python": "ambiguous_operation",
    "php": "unrecognized_operation",
}


def run(command, source=None):
    return subprocess.check_output(command, input=source, text=True, timeout=25).strip()


def execute(example):
    lang = example.language
    name = example.key or example.label
    expected = outputs.get(name, "")
    if name == "detection":
        expected = detection[lang]
    source = example.source
    if example.path.name == "usage.html" and name not in {
        "hold-status",
        "nacha-decision",
        "response-decision",
        "detection",
        "batch",
        "routing",
        "stripe-webhook",
    }:
        source = wrap(example)
    if name == "batch":
        source += (
            "\n"
            + {
                "js": "console.log(JSON.stringify(results));",
                "python": "import json\nprint(json.dumps(results))",
                "php": "echo json_encode($results, JSON_THROW_ON_ERROR);",
            }[lang]
        )
    # Keep the original JS extension for modules with JSDoc types.
    suffix = {"js": "mts", "python": "py", "php": "php"}[lang]
    if name in ("stripe-webhook", "routing"):
        suffix = "mjs"
    path = Path(f"guide_{example.path.stem}_{example.line}.{suffix}")
    path.write_text(source + "\n", encoding="utf-8")
    if lang == "js":
        actual = run(["node", "--input-type=module"], source)
    elif lang == "python":
        actual = run(["venv/bin/python", path])
    else:
        actual = run(["php", "-d", "zend.assertions=1", path])
    if name == "batch":
        first, second = json.loads(actual)
        assert first["primary"]["reason"] == "held_for_review" and second == {"error": "invalid_input"}
    else:
        assert actual == expected, (path, actual, expected)


def check_cli(examples):
    replies = []
    for example in examples:
        if example.language != "sh" or example.label not in ("Command line", "Terminal"):
            continue
        for command, body in re.findall(r"^([^\n]*) <<'JSON'\n(.*?)^JSON$", example.source, re.M | re.S):
            args = shlex.split(command)
            if args[:2] == ["npx", "@pwngh/decline"]:
                args[:2] = [cli]
            assert args[0] == cli
            replies.append(json.loads(run(args, body)))
    sale, next_step, iso, hold = replies
    assert sale == next_step and sale["stops"] == [{"signalIndex": 1, "action": "stop_recurring"}]
    assert iso["reason"] == "do_not_honor"
    assert hold["primary"]["reason"] == "held_for_review"


def check_skill(examples):
    arguments = [json.loads(e.source) for e in examples if e.path.name == "SKILL.md" and e.language == "json"]
    tools = ["lookup", "decide", "detect_and_inspect", "inspect_batch"]
    assert len(arguments) == len(tools)
    frames = []
    for i, (name, args) in enumerate(zip(tools, arguments)):
        params = {
            "name": name,
            "arguments": args,
            "_meta": {
                "io.modelcontextprotocol/protocolVersion": "2026-07-28",
                "io.modelcontextprotocol/clientCapabilities": {},
            },
        }
        frames.append(json.dumps({"jsonrpc": "2.0", "id": i, "method": "tools/call", "params": params}))
    replies = [json.loads(line) for line in run([cli, "--mcp"], "\n".join(frames) + "\n").splitlines()]
    exact, sale, hold, batch = [
        r["result"]["structuredContent"] for r in sorted(replies, key=lambda r: r["id"])
    ]
    assert exact["reason"] == "insufficient_funds"
    assert sale["primaryDecision"]["action"] == "contact_customer"
    assert [stop["action"] for stop in sale["stops"]] == ["stop_recurring"]
    assert (
        hold["detectedOperation"] == "authorizeNet.transaction"
        and hold["primary"]["reason"] == "held_for_review"
        and hold["primary"]["baseAction"] == "check_status_first"
        and any(signal["result"]["reason"] == "avs_mismatch" for signal in hold["signals"])
    )
    assert [r["primary"]["reason"] for r in batch["results"]] == [
        "unauthorized",
        "authorization_terms_mismatch",
    ]


def check_debugger(decision):
    """Keep the actual copyable tabs in the strict consumer checker globs."""
    code = f"""
        import {{ demos }} from "{(ROOT / "docs/debugger-data.mjs").as_uri()}";
        import {{ snippetsFor }} from "{(ROOT / "docs/debugger-code.mjs").as_uri()}";
        console.log(JSON.stringify(demos.map(({{input, report}}) => [snippetsFor(input), report])));
    """
    demos = json.loads(run(["node", "--input-type=module"], code))
    for i, (tabs, expected) in enumerate(demos):
        path = Path(f"guide_debugger_{i}")
        for language, suffix in (("JavaScript", ".mts"), ("Python", ".py"), ("PHP", ".php")):
            path.with_suffix(suffix).write_text(tabs[language] + "\n", encoding="utf-8")
        assert json.loads(run(["node", "--input-type=module"], tabs["JavaScript"])) == expected
        assert json.loads(run(["venv/bin/python", path.with_suffix(".py")])) == expected
        assert json.loads(run(["php", path.with_suffix(".php")])) == expected
        args = json.loads(tabs["MCP"])["params"]["arguments"]
        assert json.loads(shlex.split(tabs["curl"])[-1]) == args
        command, body = tabs["CLI"].split(" <<'JSON'\n")
        assert command.startswith("npx -y @pwngh/decline@0.74.0 inspect ")
        assert body.endswith("\nJSON")
        assert json.loads(body[:-5]) == args["response"]
        # CI uses the built package. The published CLI has its own version and sources.
        assert json.loads(run([cli, *shlex.split(command)[3:]], body[:-5])) == expected

    # Exercise the copied request against the real loopback service on a free port.
    server = subprocess.Popen(
        ["node", package / "api/server.mjs"],
        env=dict(os.environ, HOST="127.0.0.1", PORT="0"),
        stdout=subprocess.PIPE,
        text=True,
    )
    try:
        url = server.stdout.readline().split()[-1]
        assert url.startswith("http://127.0.0.1:")
        for tabs, expected in demos:
            command = tabs["curl"].replace("http://127.0.0.1:3000", url)
            args = shlex.split(command.replace("\\\n", ""))
            assert args[:3] == ["curl", "-sS", url + "/v1/inspect"]
            assert json.loads(run(args)) == expected
        command, body = decision.source.split(" <<'JSON'\n")
        reply = json.loads(run(shlex.split(command.replace("http://127.0.0.1:3000", url)), body.removesuffix("\nJSON")))
        assert reply["primaryDecision"]["action"] == "contact_customer"
        assert reply["stops"] == [{"signalIndex": 1, "action": "stop_recurring"}]
    finally:
        server.terminate()
        server.wait()
    print(f"Executed {len(demos)} debugger demos in all three clients, the CLI and curl.")


write_fixtures()
examples = list(public_examples())
readme_decision, = (e for e in examples if e.path == ROOT / "README.md" and "/v1/decide" in e.source)
check_debugger(readme_decision)
shutil.copy(ROOT / "docs/examples/braintree-advice.mjs", ".")
shutil.copy(ROOT / "examples/js/iso8583.mjs", ".")
Path("js").mkdir(exist_ok=True)
shutil.copy(ROOT / "examples/js/stripe.mjs", "js")
count = 0
for example in examples:
    if example.path.suffix not in (".md", ".html") or example.language not in ("js", "python", "php"):
        continue
    if example.path == ROOT / "README.md" and example.label in {
        "Inspect a gateway response",
        "JavaScript",
        "Python",
        "PHP",
    }:
        continue  # readme-examples.py runs these with matching and incorrect catalog pins.
    try:
        execute(example)
    except Exception as error:
        raise RuntimeError(f"{example.path}:{example.line} ({example.label})") from error
    count += 1

check_cli(examples)
check_skill(examples)
print(f"Executed {count} guide examples, 3 CLI requests and all 4 MCP tool examples.")
