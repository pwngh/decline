"""How the inspector reads text that is not plain JSON: cut-off JSON closed on request, mistakes named by line and
column, and the envelopes and near-JSON it reads leniently, in a browser against the built site."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from browser import BASE, launch, Pages, problem, started, XML_ERRORS  # noqa: E402

STRIPE = {"error": {"type": "card_error", "code": "card_declined", "decline_code": "insufficient_funds"}}
MARKER = "tok_marker_4242"
# A Braintree transaction whose line 11 lacks its comma, so reading stops at line 12, column 7.
MISSING_COMMA = [
    "{",
    '  "transaction": {',
    '    "id": "txn_1",',
    '    "status": "processor_declined",',
    '    "type": "sale",',
    '    "amount": "10.00",',
    '    "currencyIsoCode": "USD",',
    '    "processorResponseCode": "2001",',
    '    "processorResponseText": "Insufficient Funds",',
    '    "riskData": {',
    '      "decision": "Approve"',
    '      "id": "risk_1"',
    "    }",
    "  }",
    "}",
]
NOT_PARSED = "This JSON does not parse at line 12, column 7: expected a comma or a closing brace, found a string."


def watch(page, site):
    """Collect console errors and warnings, page errors and requests to other servers."""
    problems = []
    page.on("console", lambda message: problems.append(message.text) if problem(message)
            and not any(text in message.text for text in XML_ERRORS) else None)
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("request", lambda request: None if request.url.startswith((site, "data:"))
            else problems.append(request.url))
    return problems


def box(scope):
    return scope.get_by_role("textbox", name="Response, field or code")


def status(scope):
    return scope.locator(".inspector-status")


def paste(scope, text):
    """Replace the box's text and wait for the reading."""
    box(scope).fill(text)
    expect(box(scope)).to_have_value(text)
    expect(scope.locator(".inspector-output")).to_have_attribute("aria-busy", "false")


def homepage(browser, site):
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    return page, problems


def check_close_brackets(browser, site):
    """JSON cut off at its end is read only after Close, which says how many brackets it closes."""
    page, problems = homepage(browser, site)
    paste(page, '{"error":{"decline_code":"do_not_honor"}')
    expect(status(page)).to_have_text("This JSON stops early: 1 bracket is still open at the end.")
    expect(status(page)).to_be_visible()
    expect(page.locator(".receipt")).to_have_count(0)
    expect(page.get_by_role("button", name=re.compile("^Search codes and meanings"))).to_have_count(0)
    close = page.get_by_role("button", name="Close 1 bracket and read")
    # Inspect hands focus to what can be done about the text.
    page.get_by_role("button", name="Inspect", exact=True).click()
    expect(close).to_be_focused()
    close.click()
    expect(page.locator(".receipt .receipt-note")).to_have_text(["Read with 1 bracket closed at the end."])
    expect(page.locator(".receipt .matched")).to_contain_text("do_not_honor")
    expect(close).to_have_count(0)
    assert page.evaluate("document.activeElement !== document.body"), "Focus was lost with the Close button"
    # The box keeps what was pasted: only the copy that was read is closed.
    expect(box(page)).to_have_value('{"error":{"decline_code":"do_not_honor"}')

    paste(page, json.dumps(STRIPE)[:-2])
    expect(status(page)).to_have_text("This JSON stops early: 2 brackets are still open at the end.")
    page.get_by_role("button", name="Close 2 brackets and read").click()
    expect(page.locator(".receipt .outcome :is(h2, h3)")).to_have_text("Insufficient funds")
    expect(page.locator(".receipt .receipt-note")).to_have_text(["Read with 2 brackets closed at the end."])

    for text in ("{", '{"error": {', '{"code": 20'):
        paste(page, text)
        expect(status(page)).to_have_text("This JSON stops early, before its first field.")
        expect(page.locator(".inspector-output button")).to_have_count(0)
    assert not problems, problems
    page.close()


def selected(scope):
    return box(scope).evaluate("node => [node.selectionStart, node.selectionEnd]")


def check_invalid_names_line_and_column(browser, site):
    """A mistake is named by line and column. Go to line selects that line in the box, and Esc comes back."""
    text = "\n".join(MISSING_COMMA)
    start = len("\n".join(MISSING_COMMA[:11])) + 1
    line = [start, start + len(MISSING_COMMA[11])]
    page, problems = homepage(browser, site)
    paste(page, text)
    expect(status(page)).to_have_text(NOT_PARSED)
    expect(page.locator(".receipt")).to_have_count(0)
    go = page.get_by_role("button", name="Go to line 12")
    go.click()
    expect(box(page)).to_be_focused()
    assert selected(page) == line, selected(page)
    # Line 12 shows in the box, which holds ten lines at most.
    shown = box(page).evaluate("""node => {
        const style = getComputedStyle(node);
        const height = parseFloat(style.lineHeight);
        const top = 11 * height + parseFloat(style.paddingTop);
        return top >= node.scrollTop && top + height <= node.scrollTop + node.clientHeight;
    }""")
    assert shown, "Line 12 is scrolled out of the box"
    page.keyboard.press("Escape")
    expect(go).to_be_focused()
    expect(box(page)).to_have_value(text)
    # Esc in the box is the box's own otherwise.
    box(page).focus()
    page.keyboard.press("Escape")
    expect(box(page)).to_be_focused()
    assert not problems, problems
    page.close()

    # In search, the first Esc after the jump comes back, and the next closes search.
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site + "docs/")
    started(page)
    expect(page.locator(".search-trigger[data-ready]")).to_be_visible()
    page.keyboard.press("/")
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="Paste response").click()
    expect(box(dialog)).to_be_focused()
    paste(dialog, text)
    expect(status(dialog)).to_have_text(NOT_PARSED)
    go = dialog.get_by_role("button", name="Go to line 12")
    go.click()
    expect(box(dialog)).to_be_focused()
    assert selected(dialog) == line, selected(dialog)
    page.keyboard.press("Escape")
    expect(go).to_be_focused()
    expect(dialog).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    assert not problems, problems
    page.close()


def check_reads_curl_and_http(browser, site):
    """A curl command, an HTTP response, single quotes, comments and a log line are read, and the receipt says so."""
    body = json.dumps(STRIPE)
    lines = json.dumps(STRIPE, indent=2).split("\n")
    cases = {
        f"curl https://example.test/hooks \\\n  -H 'Content-Type: application/json' \\\n  -d '{body}'":
            "Read leniently: a curl command.",
        f"HTTP/1.1 402 Payment Required\nContent-Type: application/json\nRequest-Id: req_1\n\n{json.dumps(STRIPE, indent=2)}":
            "Read leniently: HTTP headers.",
        str(STRIPE): "Read leniently: single quotes.",
        "\n".join([lines[0], "  // copied from the dashboard", *lines[1:]]): "Read leniently: a comment on line 2.",
        f"2026-12-17T10:00:00Z ERROR payment failed: {body}": "Read leniently: a log prefix.",
    }
    page, problems = homepage(browser, site)
    for text, note in cases.items():
        paste(page, text)
        expect(page.locator(".receipt .outcome :is(h2, h3)")).to_have_text("Insufficient funds")
        expect(page.locator(".receipt .receipt-note")).to_have_text([note])
        # The box keeps the text as pasted.
        expect(box(page)).to_have_value(text)
    # Plain JSON needs no note.
    paste(page, body)
    expect(page.locator(".receipt .outcome :is(h2, h3)")).to_have_text("Insufficient funds")
    expect(page.locator(".receipt-note")).to_have_count(0)
    assert not problems, problems
    page.close()


def check_parse_messages_quote_nothing(browser, site):
    """What the inspector says about text it cannot read names places and kinds of token, never the text."""
    texts = (
        f'{{"error": {{"decline_code": {MARKER}}}}}',
        f'{{"{MARKER}" "card_declined"}}',
        f'{{"error": {{"message": "{MARKER}"',
        f'{{"error": "{MARKER}\n"}}',
        f'{{"error": "{MARKER}", "code": }}',
        f"curl https://example.test -d '{{\"code\": {MARKER}}}'",
        f'HTTP/1.1 402 Payment Required\n\n{{"code": "2001" "{MARKER}"}}',
        f"{{'{MARKER}': True,, }}",
    )
    page, problems = homepage(browser, site)
    quoted = []
    for text in texts:
        paste(page, text)
        expect(status(page)).to_have_text(re.compile(r"^This JSON (stops early|does not parse)"))
        said = page.locator(".inspector-output").inner_text()
        if MARKER in said or MARKER in page.url:
            quoted.append((text, said))
    assert not quoted, f"The text was quoted: {quoted}"
    assert not problems, problems
    page.close()


def main():
    ThreadingHTTPServer.request_queue_size = 128
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        failed = []
        with sync_playwright() as driver:
            browser = launch(driver)
            for check in (check_close_brackets, check_invalid_names_line_and_column, check_reads_curl_and_http,
                          check_parse_messages_quote_nothing):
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
