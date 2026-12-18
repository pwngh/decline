"""Every call on the built pages runs and prints the result shown under it, in each language it has."""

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


def run(command, folder=ROOT, stdin=None):
    env = {**os.environ, "PYTHONPATH": str(ROOT / "clients/python")}
    done = subprocess.run(command, cwd=folder, env=env, input=stdin, capture_output=True, text=True, timeout=60)
    return done.stdout


def run_snippet(language, code):
    """What a JavaScript, Python or PHP sample prints, run against the library in this checkout."""
    with TemporaryDirectory() as scratch:
        if language == "JavaScript":
            return run(["node", "--input-type=module", "-e", code])
        if language == "Python":
            return run([sys.executable, "-B", "-c", code])
        # A Composer autoloader that loads the library from this checkout.
        Path(scratch, "vendor").mkdir()
        Path(scratch, "vendor/autoload.php").write_text(
            f"<?php require_once {json.dumps(str(ROOT / 'clients/php/decline.php'))};\n")
        Path(scratch, "snippet.php").write_text(code)
        return run(["php", "snippet.php"], scratch)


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
    """Each call on the reference page prints its result: the client libraries, the CLI, MCP and the HTTP API."""
    page = browser.new_page()
    page.goto(site + "reference/")
    found = examples(page)
    page.close()
    assert len(found) >= 5, len(found)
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


def main():
    ThreadingHTTPServer.request_queue_size = 128
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        failed = []
        with sync_playwright() as driver:
            browser = launch(driver)
            for check in (check_calls_print_their_results,):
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
