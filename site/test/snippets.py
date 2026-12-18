"""Every call on the built pages runs and prints the result shown under it, in each language it has, and every
program the docs page offers in JavaScript, Python and PHP prints what the library returns."""

from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import shlex
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent)]
from browser import BASE, launch, Pages  # noqa: E402

CLI = ROOT / "bin/decline.mjs"
ORIGIN = "http://127.0.0.1:3000"
sys.path.insert(0, str(ROOT / "clients/python"))
import decline  # noqa: E402  The library's Python client reads the same catalog.


def execute(command, folder=ROOT, stdin=None):
    env = {**os.environ, "PYTHONPATH": str(ROOT / "clients/python")}
    return subprocess.run(command, cwd=folder, env=env, input=stdin, capture_output=True, text=True, timeout=60)


def run(command, folder=ROOT, stdin=None):
    return execute(command, folder, stdin).stdout


def run_snippet(language, code, finished=False):
    """What a JavaScript, Python or PHP sample prints, run against the library in this checkout. With finished,
    the finished process, with its exit status and errors."""
    with TemporaryDirectory() as scratch:
        if language == "JavaScript":
            done = execute(["node", "--input-type=module", "-e", code])
        elif language == "Python":
            done = execute([sys.executable, "-B", "-c", code])
        else:
            # A Composer autoloader that loads the library from this checkout.
            Path(scratch, "vendor").mkdir()
            Path(scratch, "vendor/autoload.php").write_text(
                f"<?php require_once {json.dumps(str(ROOT / 'clients/php/decline.php'))};\n")
            Path(scratch, "snippet.php").write_text(code)
            done = execute(["php", "snippet.php"], scratch)
        return done if finished else done.stdout


def compiles(language, code):
    """Whether a part of a program parses: a sample that runs inside a provider's error handler."""
    if language == "Python":
        compile(code, "sample", "exec")
        return True
    with TemporaryDirectory() as scratch:
        if language == "JavaScript":
            Path(scratch, "sample.mjs").write_text(code)
            return execute(["node", "--check", "sample.mjs"], scratch).returncode == 0
        # PHP passes any text without an opening tag, so the part gets one.
        Path(scratch, "sample.php").write_text("<?php\n" + code)
        return execute(["php", "-l", "sample.php"], scratch).returncode == 0


def run_mcp(name, arguments):
    """The structured result of one tool call to the MCP server in this checkout."""
    messages = [
        {"jsonrpc": "2.0", "id": 0, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "snippets", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": name, "arguments": arguments}},
    ]
    output = run(["node", str(CLI), "--mcp"], stdin="".join(json.dumps(message) + "\n" for message in messages))
    reply = next(json.loads(line) for line in output.splitlines() if json.loads(line).get("id") == 1)
    return reply["result"]["structuredContent"]


class Api:
    """The HTTP API from this checkout, on a free port, for the curl samples."""

    def __enter__(self):
        self.server = subprocess.Popen(["node", str(ROOT / "api/server.mjs")], cwd=ROOT, stdout=subprocess.PIPE,
                                       text=True, env={**os.environ, "HOST": "127.0.0.1", "PORT": "0"})
        line = self.server.stdout.readline()
        self.origin = re.search(r"http://127\.0\.0\.1:\d+", line)[0]
        return self

    def __exit__(self, *_):
        self.server.terminate()
        self.server.wait()

    def curl(self, code):
        """The status and body the sample's request gets."""
        command = code.replace(ORIGIN, self.origin).replace("curl ", "curl -s -w '\\n%{http_code}' ", 1)
        body, _, status = run(["sh", "-c", command]).rpartition("\n")
        return int(status), json.loads(body)


def shown(view):
    """A result's JSON as its Copy button takes it: every line, folded ones included."""
    return view.evaluate("""view => [...view.querySelectorAll(".json-body :is(pre > code, summary > code)")]
        .map((part) => part.textContent).join("\\n")""")


def examples(page):
    """Each example on the page: its calls by language, and the result each language prints."""
    return page.locator(".example").evaluate_all("""examples => examples.map((example) => {
        const tabs = example.querySelector(":scope > .language-tabs");
        const calls = [...tabs.querySelectorAll(":scope > input")].map((input) => {
            const panel = document.getElementById(input.getAttribute("aria-controls"));
            const code = panel.querySelector(":scope > .code-block.numbered pre code");
            const status = panel.querySelector(".status-tabs > label");
            return {language: input.value, code: code.textContent, label: code.closest(".code-block").querySelector(".code-head span").textContent,
                    status: status && status.textContent};
        });
        const results = [...example.querySelectorAll(":scope > .example-result")].map((result) => ({
            for: result.dataset.for.split(" "),
            json: [...result.querySelectorAll(".json-body :is(pre > code, summary > code)")].map((part) => part.textContent).join("\\n"),
        }));
        return {about: example.querySelector(".example-about").textContent, calls, results};
    })""")


def check_calls_print_their_results(browser, site):
    """Each call on the API Reference and the docs page prints its result: the client libraries, the CLI, MCP and
    the HTTP API."""
    found = []
    for path, count in (("reference/", 18), ("docs/", 5)):
        page = browser.new_page()
        page.goto(site + path)
        shown_here = examples(page)
        page.close()
        assert len(shown_here) == count, (path, len(shown_here))
        found.extend(shown_here)
    with Api() as api:
        for example in found:
            for call in example["calls"]:
                language, code = call["language"], call["code"]
                result, = [result["json"] for result in example["results"] if language in result["for"]]
                where = (example["about"], language)
                if language in ("JavaScript", "Python", "PHP"):
                    printed = run_snippet(language, code)
                    assert json.loads(printed) == json.loads(result), where
                    if language == "JavaScript":
                        assert printed.rstrip("\n") == result, where
                elif language == "CLI":
                    local = code.replace("npx @pwngh/decline", "node " + shlex.quote(str(CLI)), 1)
                    assert json.loads(run(["sh", "-c", local])) == json.loads(result), where
                elif language == "MCP":
                    name = call["label"].removesuffix(" tool arguments")
                    assert run_mcp(name, json.loads(code)) == json.loads(result), where
                else:
                    status, body = api.curl(code)
                    assert body == json.loads(result), where
                    assert call["status"].startswith(f"{status} "), (where, status, call["status"])


def node_list(values):
    """A list of strings as console.log prints it."""
    return "[ " + ", ".join(f"'{value}'" for value in values) + " ]" if values else "[]"


def printed(name):
    """What each language's program in a docs set prints, as the Python client's own results tell it."""
    if name == "hold":
        payment = decline.decline.authorize_net.status({"code": "4"})
        return dict.fromkeys(("JavaScript", "Python", "PHP"), f"{payment['reason']} {payment['baseAction']}\n")
    if name == "offline-decide":
        result = decline.decide({"processor": "nacha", "code": "R24"})
        return dict.fromkeys(("JavaScript", "Python", "PHP"), f"{result['reason']} {result['action']}\n")
    if name == "response-decision":
        result = decline.decide({"processor": "authorize.net", "operation": "transaction",
                                 "response": {"transactionResponse": {"responseCode": "4", "avsResultCode": "N"}}})
        primary, used = result["primaryDecision"], result["primaryDecision"]["usedContext"]
        rest = "".join(f"{stop['action']}\n" for stop in result["stops"]) + f"{len(result['report']['signals'])}\n"
        return {"JavaScript": f"{primary['action']} {node_list(used)}\n{rest}",
                "Python": f"{primary['action']} {used!r}\n{rest}",
                "PHP": f"{primary['action']} {' '.join(used)}\n{rest}"}
    if name == "inspect-detect":
        entries = json.loads((ROOT / "site/app/returns/examples.json").read_text(encoding="utf-8"))
        results = [decline.detect_and_inspect(entry["input"]) for entry in entries["returns"]["detectAndInspect"]]
        return dict.fromkeys(("JavaScript", "Python", "PHP"),
                             "".join(f"{result.get('error') or result['detectedOperation']}\n" for result in results))
    if name == "inspect-batch":
        return dict.fromkeys(("JavaScript", "Python", "PHP"), "")
    return None


def check_docs_programs_print_what_the_library_returns(browser, site):
    """Each set of programs on the docs page runs in JavaScript, Python and PHP and prints what the Python client
    returns for the same input. The detect programs print what the line under them says. The Stripe samples run
    inside Stripe's error handlers, so they are only parsed."""
    page = browser.new_page()
    page.goto(site + "docs/")
    sets = page.locator(".language-tabs:has(> input[name$='-language'])").evaluate_all("""sets => sets.map((set) => ({
        name: set.querySelector(":scope > input").name.replace(/-language$/, ""),
        programs: [...set.querySelectorAll(":scope > input")].map((input) => [input.value,
            document.getElementById(input.getAttribute("aria-controls")).querySelector("pre code").textContent]),
    }))""")
    line = page.locator("#inspect-detect .code-line").first.text_content()
    page.close()
    assert [found["name"] for found in sets] == ["response-decision", "offline-decide", "hold", "inspect-batch",
                                                  "inspect-detect", "stripe-exceptions"], sets
    for found in sets:
        expected = printed(found["name"])
        for language, code in found["programs"]:
            where = (found["name"], language)
            if expected is None:
                assert compiles(language, code), where
                continue
            done = run_snippet(language, code, finished=True)
            assert (done.returncode, done.stderr) == (0, ""), (where, done.stderr)
            assert done.stdout == expected[language], (where, done.stdout, expected[language])
    detected = printed("inspect-detect")["JavaScript"].split()
    assert line == f"Prints {detected[0]}, {detected[1]} and {detected[2]}.", line


def main():
    ThreadingHTTPServer.request_queue_size = 128
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        failed = []
        with sync_playwright() as driver:
            browser = launch(driver)
            for check in (check_calls_print_their_results, check_docs_programs_print_what_the_library_returns):
                try:
                    check(browser, site)
                    print(check.__name__.replace("_", " "), "passed")
                except Exception as error:  # noqa: BLE001
                    failed.append(check.__name__)
                    print(check.__name__.replace("_", " "), "FAILED:", (str(error) or repr(error)).splitlines()[0])
            browser.close()
        server.shutdown()
    if failed:
        raise SystemExit(f"{len(failed)} failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
