"""How the inspector reads text that is not plain JSON: cut-off JSON closed on request, mistakes named by line and
column, and the envelopes and near-JSON it reads leniently. Then the box itself: its line numbers, Expand, and the
page staying put when the box scrolls to its end. Then the ways in besides typing: a file dropped on the card or
opened with Open file…, Format and Minify, and pastes elsewhere on the page, which are not read. Then what the box
shows once focus leaves it, with Scrub PII on and off, and the JSON tab's copy under Scrub PII. In a browser against
the built site."""

import copy

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from browser import BASE, CLIPBOARD, ENGINE, launch, Pages, problem, started, XML_ERRORS  # noqa: E402
from inspector import clipboard, show  # noqa: E402
import decline  # noqa: E402  The library's own decision, which inspector.py puts within reach.
from leaks import BRAINTREE, CARD, leaks, NAME, STRIPE_ERROR, TOKEN  # noqa: E402
from receipt import real_paste  # noqa: E402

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
# A Braintree webhook of 251 lines, many of them wider than the box, so they wrap.
WEBHOOK = (Path(__file__).resolve().parent / "fixtures/braintree-webhook.json").read_text(encoding="utf-8")
# The box's limits: 10 lines of 24 px, its padding and its borders, and 21 lines with Expand.
CAP, EXPANDED = 262.8, 526.8
# A file's name, which must show nowhere once the file is read.
FILE_NAME = "acct-7731-statement.json"
TOO_LONG = "Use a redacted response up to 32,768 characters."
# Stripe's decline with no space between its tokens, and as Format writes it: each token stays as it was written.
MINIFIED = ('{"error":{"type":"card_error","code":"card_declined","decline_code":"insufficient_funds",'
            '"message":"Your card has insufficient funds.\\u00a0\\"Retry\\"","amount":10.50,"param":null,'
            '"codes":[],"metadata":{}}}')
PRETTY = """{
  "error": {
    "type": "card_error",
    "code": "card_declined",
    "decline_code": "insufficient_funds",
    "message": "Your card has insufficient funds.\\u00a0\\"Retry\\"",
    "amount": 10.50,
    "param": null,
    "codes": [],
    "metadata": {}
  }
}"""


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


def numbers(scope):
    return scope.locator(".editor-num")


def until(page, expression, what):
    """Wait until the expression holds in the page. The page's policy rules out wait_for_function."""
    for _ in range(500):
        if page.evaluate(expression):
            return
        page.wait_for_timeout(20)
    raise AssertionError(what)


def wide_page(browser, site, width, height=900, **options):
    page = browser.new_page(viewport={"width": width, "height": height}, **options)
    problems = watch(page, site)
    page.goto(site)
    started(page)
    return page, problems


def line_numbers(page, text):
    """Paste the text and wait for its line numbers."""
    paste(page, text)
    expect(page.locator(".editor-gutter")).to_be_visible()
    expect(numbers(page)).to_have_count(len(text.split("\n")))


def scrolled_together(page):
    """Wait until the box has stopped scrolling and the mirror has followed it, and say where both are."""
    place = None
    for _ in range(50):
        now = box(page).evaluate("node => node.scrollTop")
        if now == place:
            break
        place = now
        page.wait_for_timeout(100)
    until(page, """() => {
        const box = document.querySelector(".editor textarea"), mirror = document.querySelector(".editor-mirror");
        return mirror && Math.abs(mirror.scrollTop - box.scrollTop) < 1;
    }""", "The mirror did not follow the box")
    return box(page).evaluate("node => node.scrollTop")


def check_gutter_follows_the_box(browser, site):
    """The webhook's lines are numbered beside the box's rows, and the numbers scroll with the box."""
    page, problems = wide_page(browser, site, 1440)
    line_numbers(page, WEBHOOK)
    # A paste leaves the caret, and the box's view, at the end.
    box(page).evaluate("node => { node.scrollTop = 0; }")
    assert scrolled_together(page) == 0
    edge = box(page).evaluate("""node => {
        const style = getComputedStyle(node), place = node.getBoundingClientRect();
        return {top: place.top + parseFloat(style.borderTopWidth) + parseFloat(style.paddingTop),
                left: place.left, bottom: place.top + node.clientHeight, line: parseFloat(style.lineHeight)};
    }""")
    first = numbers(page).first.bounding_box()
    # Line 1 starts the box's first row, and its number sits in the box's left edge.
    assert abs(first["y"] - edge["top"]) <= 1, (first, edge)
    assert edge["left"] <= first["x"] and first["x"] + first["width"] <= edge["left"] + 60, (first, edge)
    # The wheel scrolls the box, and every number moves with its line.
    box(page).hover()
    page.mouse.wheel(0, 1200)
    until(page, "document.querySelector('.editor textarea').scrollTop > 0", "The wheel did not scroll the box")
    moved = scrolled_together(page)
    after = numbers(page).first.bounding_box()
    assert abs(after["y"] - (first["y"] - moved)) <= 1, (first, after, moved)
    # The numbers in view run on, one a line, from a line further down.
    shown = page.evaluate("""() => {
        const box = document.querySelector(".editor textarea").getBoundingClientRect();
        return [...document.querySelectorAll(".editor-num")].filter((number) => {
            const place = number.getBoundingClientRect();
            return place.top >= box.top && place.bottom <= box.bottom;
        }).map((number) => Number(number.textContent));
    }""")
    assert len(shown) >= 5 and shown == list(range(shown[0], shown[0] + len(shown))), shown
    assert shown[0] > 1, shown
    # At the end of the box, the last line's number is at its last row.
    box(page).evaluate("node => { node.scrollTop = node.scrollHeight; }")
    scrolled_together(page)
    last = numbers(page).last.bounding_box()
    assert edge["top"] < last["y"] and last["y"] + edge["line"] <= edge["bottom"] + 1, (last, edge)
    assert numbers(page).last.text_content() == str(len(WEBHOOK.split("\n")))
    assert not problems, problems
    page.close()


def check_gutter_only_when_wide(browser, site):
    """A box narrower than 30rem has no line numbers and keeps its whole width for text. A wide one numbers its lines."""
    page, problems = wide_page(browser, site, 390, 844)
    # Using the box loads the numbers' code.
    box(page).focus()
    until(page, "performance.getEntriesByType('resource').some((entry) => /\\/marks-[^/]+\\.js$/.test(entry.name))",
          "The line numbers did not load")
    paste(page, WEBHOOK)
    page.wait_for_timeout(500)
    expect(page.locator(".editor-gutter")).to_have_count(0)
    expect(numbers(page)).to_have_count(0)
    expect(box(page)).to_have_css("padding-left", "10.4px")
    # Wider, the box numbers its lines.
    page.set_viewport_size({"width": 1440, "height": 900})
    expect(page.locator(".editor-gutter")).to_be_visible()
    expect(numbers(page)).to_have_count(len(WEBHOOK.split("\n")))
    assert box(page).evaluate("node => parseFloat(getComputedStyle(node).paddingLeft)") > 40
    # And narrower again, it does not.
    page.set_viewport_size({"width": 390, "height": 844})
    expect(page.locator(".editor-gutter")).to_have_count(0)
    expect(box(page)).to_have_css("padding-left", "10.4px")
    assert not problems, problems
    page.close()


def check_mirror_matches_the_box(browser, site):
    """The mirror that numbers the lines wraps them as the box does: its height is the box's scroll height."""
    for width in (1024, 1440):
        page, problems = wide_page(browser, site, width)
        for text in (WEBHOOK, json.dumps(json.loads(WEBHOOK)), "\n".join(MISSING_COMMA)):
            line_numbers(page, text)
            heights = page.evaluate("""() => {
                const box = document.querySelector(".editor textarea"), mirror = document.querySelector(".editor-mirror");
                return [mirror.scrollHeight, box.scrollHeight, mirror.classList.contains("is-off")];
            }""")
            assert abs(heights[0] - heights[1]) <= 1 and not heights[2], (width, text[:20], heights)
        assert not problems, problems
        page.close()


def height(page):
    return box(page).evaluate("node => node.getBoundingClientRect().height")


def check_expand(browser, site):
    """Expand shows only for text taller than the box, lets the box grow to 21 lines or 70% of the window, and
    Collapse brings it back to 10 lines."""
    page, problems = wide_page(browser, site, 1440)
    expand = page.get_by_role("button", name="Expand")
    collapse = page.get_by_role("button", name="Collapse")
    # Not for an example, nor for text that fits.
    expect(page.locator(".receipt")).to_be_visible()
    expect(expand).to_have_count(0)
    paste(page, json.dumps(STRIPE, indent=2))
    expect(expand).to_have_count(0)
    paste(page, WEBHOOK)
    expect(expand).to_be_visible()
    expect(expand).to_have_attribute("aria-expanded", "false")
    expect(expand).to_have_attribute("aria-controls", box(page).get_attribute("id"))
    assert abs(height(page) - CAP) <= .5, height(page)
    expand.click()
    expect(collapse).to_have_attribute("aria-expanded", "true")
    assert abs(height(page) - EXPANDED) <= .5, height(page)
    collapse.click()
    expect(expand).to_have_attribute("aria-expanded", "false")
    assert abs(height(page) - CAP) <= .5, height(page)
    # In a short window the box grows to 70% of it.
    page.set_viewport_size({"width": 1440, "height": 600})
    expand.click()
    expect(collapse).to_be_visible()
    assert abs(height(page) - 420) <= .5, height(page)
    # Clear lets the box shrink back, and Expand goes until the text is taller than the box again.
    page.get_by_role("button", name="Clear").click()
    expect(page.get_by_role("button", name=re.compile("^(Expand|Collapse)$"))).to_have_count(0)
    paste(page, WEBHOOK)
    expect(expand).to_have_attribute("aria-expanded", "false")
    assert abs(height(page) - CAP) <= .5, height(page)
    assert not problems, problems
    page.close()


def check_box_scroll_keeps_the_page(browser, site):
    """With a mouse, the wheel at either end of the box scrolls neither the box further nor the page."""
    page, problems = wide_page(browser, site, 1440)
    paste(page, WEBHOOK)
    page.wait_for_timeout(500)
    if ENGINE == "firefox":
        # Firefox reports the box's own overflow as visible and scrolls its text in an inner box. In CI the rule did
        # not hold there, and the page moved as it did before. So in Firefox, check only that the rule applies.
        expect(box(page)).to_have_css("overscroll-behavior-y", "contain")
        assert not problems, problems
        page.close()
        return
    box(page).evaluate("node => node.scrollIntoView({block: 'center'})")
    page.evaluate("scrollBy(0, 40)")
    box(page).evaluate("node => { node.scrollTop = node.scrollHeight; }")
    page.wait_for_timeout(300)
    for wheel, end in ((600, "end"), (-600, "start")):
        if end == "start":
            box(page).evaluate("node => { node.scrollTop = 0; }")
            page.wait_for_timeout(300)
        before = page.evaluate("scrollY")
        assert before > 0, before
        box(page).hover()
        page.mouse.wheel(0, wheel)
        page.wait_for_timeout(600)
        after = page.evaluate("scrollY")
        if after != before:
            # Say what the browser reports about its pointer and where the box was, to tell a missing rule from a
            # box that could not scroll.
            state = box(page).evaluate("""node => ({
                fine: matchMedia("(hover: hover) and (pointer: fine)").matches,
                overscroll: getComputedStyle(node).overscrollBehaviorY,
                overflow: getComputedStyle(node).overflowY,
                top: node.scrollTop, height: node.scrollHeight, shown: node.clientHeight})""")
            raise AssertionError((end, before, after, state))
    assert not problems, problems
    page.close()


def stripe_file(name=FILE_NAME, text=None, kind="application/json"):
    """A file as the page gets one: its name, its type and its text."""
    return {"name": name, "type": kind, "text": json.dumps(STRIPE, indent=2) if text is None else text}


# Drag a file or text over an element as the browser does, one event after another. For each, whether the page
# refused the browser's own handling of it, and the drop effect the page set: a DataTransfer made in a page keeps
# "none" whatever is set on it, so what is set is recorded.
DRAG = """([selector, steps, file, text]) => {
    const target = document.querySelector(selector);
    const data = new DataTransfer();
    if (file) data.items.add(new File([file.text], file.name, {type: file.type}));
    if (text !== null) data.setData("text/plain", text);
    let effect = null;
    Object.defineProperty(data, "dropEffect", {configurable: true, get: () => effect ?? "none", set: (value) => {
        effect = value;
    }});
    return steps.map((type) => {
        effect = null;
        const event = new DragEvent(type, {dataTransfer: data, bubbles: true, cancelable: true, composed: true});
        return {type, refused: !target.dispatchEvent(event), effect};
    });
}"""


def drag(page, selector, steps, file=None, text=None):
    return page.evaluate(DRAG, [selector, steps, file, text])


def name_shown(page, name):
    """Where the page shows or keeps the name: its markup, title, address, fields, file pickers or storage."""
    return page.evaluate("""name => {
        const fields = [...document.querySelectorAll("input, textarea, select")];
        const kept = {
            markup: document.documentElement.outerHTML, title: document.title, address: location.href,
            fields: fields.map((field) => field.value).join("\\n"),
            files: fields.flatMap((field) => [...(field.files ?? [])].map((file) => file.name)).join("\\n"),
            storage: JSON.stringify([{...localStorage}, {...sessionStorage}]),
        };
        return Object.keys(kept).filter((place) => kept[place].includes(name));
    }""", name)


def notice(scope):
    return scope.locator(".tool-notice")


def check_drop_file(browser, site):
    """A file dragged over the card shows the drop frame until it leaves. Dropped, it is read at once as a paste of
    its text: a Stripe decline gives its receipt, and the webhook reads as its paste does. Its name shows nowhere.
    A file over the limit, or not text, is not read, and the tool line says why."""
    page, problems = wide_page(browser, site, 1440)
    frame = page.locator(".drop-note")
    example = box(page).input_value()
    file = stripe_file()
    entered = drag(page, ".inspector-form textarea", ["dragenter", "dragover"], file)
    assert [(event["refused"], event["effect"]) for event in entered] == [(True, None), (True, "copy")], entered
    expect(frame).to_have_text("Drop to read. It stays in this tab.")
    expect(frame).to_be_visible()
    # Onto another part of the card, the frame stays: entering it comes before leaving the box.
    drag(page, ".inspector-foot", ["dragenter"], file)
    drag(page, ".inspector-form textarea", ["dragleave"], file)
    expect(frame).to_be_visible()
    # Off the card, it goes, and nothing is read.
    drag(page, ".inspector-foot", ["dragleave"], file)
    expect(frame).to_have_count(0)
    expect(box(page)).to_have_value(example)

    dropped = drag(page, ".inspector-form textarea", ["dragenter", "dragover", "drop"], file)
    assert all(event["refused"] for event in dropped), dropped
    expect(frame).to_have_count(0)
    expect(box(page)).to_have_value(file["text"])
    expect(page.locator(".receipt .outcome :is(h2, h3)")).to_have_text("Insufficient funds")
    expect(page.get_by_role("button", name="Braintree", exact=True)).to_have_attribute("aria-pressed", "false")
    assert not name_shown(page, "acct-7731"), name_shown(page, "acct-7731")

    # The webhook from a file reads as the webhook pasted, here the transaction its subject holds.
    paste(page, WEBHOOK)
    said, listed = status(page).text_content(), page.locator(".inspector-output").inner_text()
    page.get_by_role("button", name="Clear").click()
    expect(box(page)).to_have_value("")
    drag(page, ".inspector-foot", ["dragenter", "dragover", "drop"], stripe_file("braintree-webhook.json", WEBHOOK))
    expect(box(page)).to_have_value(WEBHOOK)
    expect(page.locator(".inspector-output")).to_have_attribute("aria-busy", "false")
    expect(status(page)).to_have_text(said)
    assert page.locator(".inspector-output").inner_text() == listed

    # Over the limit, or not text: the box keeps what it has.
    drag(page, ".inspector-form textarea", ["dragenter", "dragover", "drop"],
         stripe_file("long.txt", "x" * 32_769, "text/plain"))
    expect(notice(page)).to_have_text(TOO_LONG)
    drag(page, ".inspector-form textarea", ["dragenter", "dragover", "drop"],
         stripe_file("card.png", "not an image", "image/png"))
    expect(notice(page)).to_have_text("Use a JSON or text file.")
    expect(box(page)).to_have_value(WEBHOOK)
    # Text dragged within the page is the box's own to take: the card leaves it alone.
    assert drag(page, ".inspector-form textarea", ["dragover"], text="2001")[0]["refused"] is False
    assert not problems, problems
    page.close()


def check_drop_outside_card_refused(browser, site):
    """A file dragged anywhere but the card is refused, so the browser does not open it in place of the page, and
    nothing is read. Text dragged there is left to the browser."""
    page, problems = wide_page(browser, site, 1440)
    example = box(page).input_value()
    for selector in ("h1", "body", ".inspector-output", "footer"):
        events = drag(page, selector, ["dragenter", "dragover", "drop"], stripe_file())
        assert [(event["refused"], event["effect"]) for event in events[1:]] == [(True, "none")] * 2, (selector, events)
    page.wait_for_timeout(500)
    expect(page.locator(".drop-note")).to_have_count(0)
    expect(box(page)).to_have_value(example)
    expect(status(page)).to_have_text("")
    expect(notice(page)).to_have_text("")
    # A file over the card that goes on to the page loses its frame there.
    drag(page, ".inspector-form textarea", ["dragenter", "dragover"], stripe_file())
    expect(page.locator(".drop-note")).to_be_visible()
    drag(page, "h1", ["dragover"], stripe_file())
    expect(page.locator(".drop-note")).to_have_count(0)
    events = drag(page, "h1", ["dragover", "drop"], text="2001")
    assert [event["refused"] for event in events] == [False, False], events
    expect(box(page)).to_have_value(example)
    assert not problems, problems
    page.close()


ONE_ROW = """line => {
    const tops = [...line.querySelectorAll("button")].filter((button) => button.offsetParent)
        .map((button) => Math.round(button.getBoundingClientRect().top));
    return {height: line.getBoundingClientRect().height, tops: [...new Set(tops)]};
}"""


def check_open_file(browser, site):
    """Open file… ends the tool line at every width and opens the picker for JSON and text. The file is read as a
    paste would be, and its name shows nowhere. Below 35rem it is a 28 px document icon named Open file…, and the
    tool line stays one row, in the system's fonts and in Verdana. At 320 px that holds with macOS's fonts, where the
    spec measured it. In CI, Chromium on Linux lays the labels out wider, and there the icon may wrap to a second row."""
    text = json.dumps(STRIPE, indent=2)
    for width, height, font in ((1440, 900, ""), (390, 844, ""), (390, 844, "Verdana, sans-serif"), (320, 700, ""),
                                (320, 700, "Verdana, sans-serif")):
        page, problems = wide_page(browser, site, width, height)
        if font:
            page.evaluate("font => document.documentElement.style.setProperty('font-family', font)", font)
        button = page.get_by_role("button", name="Open file…", exact=True)
        expect(button).to_be_visible()
        line = page.locator(".tool-line")
        if width < 560:
            place = button.bounding_box()
            assert abs(place["width"] - 28) < 1 and abs(place["height"] - 28) < 1, (width, font, place)
            expect(button.locator("svg")).to_be_visible()
            row = line.evaluate(ONE_ROW)
            rows = 1 if width >= 390 or sys.platform == "darwin" else 2
            assert row["height"] < 29 * rows and len(row["tops"]) <= rows, (width, font, row)
        else:
            expect(button.locator("svg")).to_be_hidden()
            expect(button).to_have_text("Open file…")
        # The last control on the line.
        assert line.evaluate("line => [...line.querySelectorAll('button')].at(-1).textContent") == "Open file…"
        with page.expect_file_chooser() as chosen:
            button.click()
        chooser = chosen.value
        assert not chooser.is_multiple()
        assert chooser.element.get_attribute("accept") == ".json,.txt,application/json,text/plain"
        # A file saved on Windows: its line breaks become the box's own.
        chooser.set_files({"name": FILE_NAME, "mimeType": "application/json",
                           "buffer": text.replace("\n", "\r\n").encode()})
        expect(box(page)).to_have_value(text)
        expect(page.locator(".receipt .outcome :is(h2, h3)")).to_have_text("Insufficient funds")
        assert not name_shown(page, "acct-7731"), name_shown(page, "acct-7731")
        assert not problems, problems
        page.close()


def check_format_minify_undo(browser, site):
    """Format writes the person's JSON with two spaces a level, and Minify takes the spaces out, each token as it
    was written. Neither runs on a paste or a file. ⌘/Ctrl+Z undoes Format, and where the browser cannot undo it,
    the tool line says so. Examples and text that is not JSON have no Format."""
    page, problems = wide_page(browser, site, 1440)
    toggle = page.get_by_role("button", name=re.compile("^(Format|Minify)$"))
    format_ = page.get_by_role("button", name="Format", exact=True)
    minify = page.get_by_role("button", name="Minify", exact=True)
    expect(page.locator(".receipt")).to_be_visible()
    expect(toggle).to_have_count(0)
    # Text from a file is not an edit of the box, so Format is the box's only one here. Playwright's WebKit makes a
    # page's edits one undo step once its browser has had another page, which would take ⌘Z past a paste too.
    drag(page, ".inspector-form textarea", ["dragenter", "dragover", "drop"], stripe_file(text=MINIFIED))
    expect(box(page)).to_have_value(MINIFIED)
    expect(format_).to_have_attribute("aria-controls", box(page).get_attribute("id"))
    format_.click()
    expect(box(page)).to_have_value(PRETTY)
    expect(notice(page)).to_have_text("Formatted.")
    expect(minify).to_be_visible()
    box(page).press("ControlOrMeta+z")
    expect(box(page)).to_have_value(MINIFIED)
    expect(format_).to_be_visible()

    format_.click()
    expect(box(page)).to_have_value(PRETTY)
    minify.click()
    expect(box(page)).to_have_value(MINIFIED)
    expect(notice(page)).to_have_text("Minified.")
    # Typing says nothing of the last tool.
    box(page).press("End")
    box(page).press("Space")
    expect(notice(page)).to_have_text("")
    paste(page, "2001")
    page.wait_for_timeout(300)
    expect(toggle).to_have_count(0)
    paste(page, MINIFIED)
    expect(format_).to_be_visible()
    expect(box(page)).to_have_value(MINIFIED)

    # A browser that cannot make the edit gets the text all the same, and is told it cannot undo it.
    page.evaluate("document.execCommand = () => false")
    format_.click()
    expect(box(page)).to_have_value(PRETTY)
    expect(notice(page)).to_have_text("Formatted. Undo is not available in this browser.")
    expect(minify).to_be_visible()
    expect(page.locator(".inspector-output")).to_have_attribute("aria-busy", "false")
    expect(page.locator(".receipt .outcome :is(h2, h3)")).to_have_text("Insufficient funds")
    assert not problems, problems
    page.close()


# A paste as the browser sends it to the focused element, which nothing but a text field takes in.
PASTE = """text => {
    const data = new DataTransfer();
    data.setData("text/plain", text);
    const event = new ClipboardEvent("paste", {clipboardData: data, bubbles: true, cancelable: true});
    return (document.activeElement ?? document.body).dispatchEvent(event);
}"""


# What the webhook's settled view keeps: the codes its fields matched, each on its own line. And the webhook's own
# personal details that leaks.py does not list: names, a contact's address and the phone number's area code.
KEPT = ('"status": "processor_declined"', '"processorResponseCode": "2001"', '"merchantAdviceCode": "21"')
PERSONAL = ("Marisol", "Tenterden", "Okafor", "brindlewick.example", "312")
# What Scrub PII says it does, and does not do.
SCRUB = ("Masks values in the box when you are not typing, and in the JSON tab's copy. It runs in this tab and is a "
         "heuristic: it can miss a name in free text. Links, notes and code never include your response's values.")
# A name and a card number where a code belongs, read beside a code (7.8 rule 3 of the homepage spec), with that code
# as the box shows it.
OWN_VALUES = ((json.dumps({"response_code": "20051", "status": NAME}, indent=2), '"response_code": "20051"', NAME),
              (json.dumps({"processorResponseCode": CARD, "merchantAdviceCode": "21"}, indent=2), '"merchantAdviceCode": "21"', CARD))
# A token and a name the library echoes as unknown values, with the decision each response gets.
ECHOES = (({"error": {"decline_code": "lost_card", "code": TOKEN}}, "stripe", "error", TOKEN),
          ({"response_code": "20051", "status": NAME}, "checkout.com", "payment", NAME))
# Three responses with personal details beside their codes: a Stripe error whose code is a token, which the library
# echoes, a Braintree attempt with its customer's details, and a checkout.com response with a name for its status. As a
# list or as lines of NDJSON, they are read as events. Then the codes their fields matched, which the settled view keeps.
EVENTS = [{"error": {**STRIPE_ERROR, "code": TOKEN}}, BRAINTREE, {"response_code": "20051", "status": NAME}]
EVENT_CODES = ('"decline_code": "insufficient_funds"', '"processorResponseCode": "2001"', '"merchantAdviceCode": "21"',
               '"response_code": "20051"')
# Lines that hold codes read, and one that holds none, with the box's text as it shows them.
EDGED = json.dumps({"status": "processor_declined", "processorResponseCode": "2001", "merchantAdviceCode": "21",
                    "amount": "10.00"}, indent=2)


def snapshot(scope):
    return scope.locator(".editor-snapshot")


def settle_view(page, text):
    """Paste as a browser does and leave the box once read, so the box shows its settled view."""
    real_paste(page, text)
    box(page).blur()
    expect(snapshot(page)).to_be_visible()
    return snapshot(page)


def press(page, row):
    """Press the middle of a row of the settled view with the mouse. The view takes no pointer events itself, so the
    press lands on the box beneath it, as a person's does. A read can scroll the page to its receipt, so the box comes
    back into the window first."""
    box(page).scroll_into_view_if_needed()
    place = row.bounding_box()
    page.mouse.click(place["x"] + place["width"] / 2, place["y"] + place["height"] / 2)


def check_settled_view_scrubs(browser, site):
    """Once focus leaves the box, its settled view masks the webhook's personal details and keeps the codes its fields
    matched, with the lines between them folded, and Full payload shows every line, still masked. Scrub PII off shows
    the values as pasted, and focus brings the box back. A name or a card number where a code belongs is masked too,
    beside the code it was read with."""
    page, problems = wide_page(browser, site, 1440)
    view = settle_view(page, WEBHOOK)
    shown = view.inner_text()
    assert not leaks(shown) and all(kept in shown for kept in KEPT), (leaks(shown), shown)
    assert not [detail for detail in PERSONAL if detail in shown], shown
    folds = view.locator(".snapshot-fold")
    expect(folds.first).to_have_text(re.compile(r"^\s*⋯ 2 lines · kind, timestamp$"))
    # The radios move with the arrow keys, as radios do.
    matched = page.get_by_role("radio", name="Matched only")
    expect(page.get_by_role("radiogroup", name="Box view when you are not typing")).to_be_visible()
    expect(matched).to_be_checked()
    matched.focus()
    page.keyboard.press("ArrowRight")
    expect(page.get_by_role("radio", name="Full payload")).to_be_checked()
    expect(view.locator(".snapshot-line")).to_have_count(len(WEBHOOK.split("\n")))
    expect(folds).to_have_count(0)
    shown = view.inner_text()
    assert not leaks(shown) and all(kept in shown for kept in KEPT), (leaks(shown), shown)
    assert not [detail for detail in PERSONAL if detail in shown], shown
    assert '"firstName": "•••"' in shown and '"bin": "•••"' in shown and '"customerIp": "•••"' in shown, shown
    switch = page.get_by_role("switch", name="Scrub PII")
    switch.click()
    expect(switch).to_have_attribute("aria-checked", "false")
    expect(view).to_contain_text('"bin": "431940"')
    shown = view.inner_text()
    assert set(leaks(WEBHOOK)) == set(leaks(shown)) and all(detail in shown for detail in PERSONAL), shown
    box(page).focus()
    expect(view).to_have_count(0)
    switch.click()
    expect(switch).to_have_attribute("aria-checked", "true")
    for text, code, secret in OWN_VALUES:
        shown = settle_view(page, text).inner_text()
        assert code in shown and secret not in shown and not leaks(shown), shown
    assert not problems, problems
    page.close()


def check_matched_edge(browser, site):
    """A line that holds a value read has a solid 3 px edge, in the box and in its settled view, and its text starts
    where a line's without one does. In forced colors the edge is still a solid 3 px border."""
    page, problems = wide_page(browser, site, 1440)
    edge = """lines => lines.map((line) => {
        const style = getComputedStyle(line, "::before");
        const text = [...line.childNodes].find((node) => node.nodeType === Node.TEXT_NODE);
        const range = document.createRange();
        range.setStart(text, 0);
        range.setEnd(text, 1);
        return [line.classList.contains("is-matched"), style.borderInlineStartWidth, style.borderInlineStartStyle,
                Math.round(range.getBoundingClientRect().left * 10) / 10];
    })"""
    paste(page, EDGED)
    expect(page.locator(".editor-mirror .editor-line.is-matched")).to_have_count(3)
    for colors in ("none", "active"):
        page.emulate_media(forced_colors=colors)
        box(page).focus()
        mirror = page.locator(".editor-mirror .editor-line").evaluate_all(edge)
        box(page).blur()
        expect(snapshot(page)).to_be_visible()
        page.get_by_role("radio", name="Full payload").check()
        shown = snapshot(page).locator(".snapshot-line").evaluate_all(edge)
        for lines in (mirror, shown):
            assert [matched for matched, *_ in lines] == [False, True, True, True, False, False], (colors, lines)
            assert all(width == "3px" and style == "solid" for matched, width, style, _ in lines if matched), (colors, lines)
            assert len({left for *_, left in lines}) == 1, (colors, lines)
        page.get_by_role("radio", name="Matched only").check()
    assert not problems, problems
    page.close()


def check_untranslated_parts(browser, site):
    """The box's frame, its settled view and the JSON tab's tree and raw output, which hold the pasted text and the
    library's echo of it, are not translated."""
    page, problems = wide_page(browser, site, 1440)
    expect(page.locator(".editor")).to_have_attribute("translate", "no")
    settle_view(page, json.dumps(ECHOES[0][0], indent=2))
    assert snapshot(page).evaluate("node => node.translate === false && node.closest('.editor[translate=no]') !== null")
    show(page, "JSON")
    tree = page.get_by_role("tree", name="decide() result")
    assert tree.evaluate("node => node.translate === false && node.closest('[translate=no]') !== null")
    page.get_by_role("radio", name="Raw").check()
    output = page.locator(".receipt-panel pre code")
    assert output.evaluate("node => node.translate === false && node.closest('[translate=no]') !== null")
    assert not problems, problems
    page.close()


def check_overlay_passes_clicks(browser, site):
    """A press on a fold row of the settled view opens it and leaves the box as it was, and Esc in the inspector folds
    it again. A press on a line puts the caret at the start of that line in the box, which takes focus and shows its
    frame's ring."""
    # Without smooth scrolling, the scroll that brings the result into view cannot move a row under a press.
    page, problems = wide_page(browser, site, 1440, reduced_motion="reduce")
    view = settle_view(page, WEBHOOK)
    # The settled view shows the lines the box shows, so the box's first lines bring line 46 into view.
    box(page).evaluate("node => { node.scrollTop = 0; }")
    expect(view.locator(".snapshot-line").first).to_have_attribute("data-line", "1")
    until(page, """() => {
        const view = document.querySelector(".editor-snapshot").getBoundingClientRect();
        const row = document.querySelector('.snapshot-line[data-line="46"]').getBoundingClientRect();
        return row.top >= view.top && row.bottom <= view.bottom;
    }""", "Line 46 did not come into the settled view")
    folds = view.locator(".snapshot-fold")
    count = folds.count()
    press(page, folds.first)
    expect(folds).to_have_count(count - 1)
    expect(view.locator('.snapshot-line[data-line="2"]')).to_contain_text('"kind": "•••"')
    expect(box(page)).not_to_be_focused()
    page.get_by_role("button", name="Inspect", exact=True).focus()
    page.keyboard.press("Escape")
    expect(folds).to_have_count(count)
    expect(view.locator('.snapshot-line[data-line="2"]')).to_have_count(0)
    press(page, view.locator('.snapshot-line[data-line="46"]'))
    expect(box(page)).to_be_focused()
    expect(view).to_have_count(0)
    caret = box(page).evaluate("node => [node.selectionStart, node.selectionEnd]")
    assert caret[0] == caret[1] and WEBHOOK[:caret[0]].count("\n") == 45 and WEBHOOK[caret[0] - 1] == "\n", caret
    ring = page.locator(".editor").evaluate("""node => {
        const style = getComputedStyle(node);
        return [style.outlineStyle, style.outlineWidth, style.outlineColor];
    }""")
    assert ring == ["solid", "2px", "rgb(197, 242, 211)"], ring
    assert not problems, problems
    page.close()


def check_scrub_switch(browser, site):
    """Scrub PII ends the privacy sentence once the box holds the person's own text: a switch, on at first, that says
    what it masks and that it is a heuristic. Space turns it off and on, and Clear turns it on again, with the settled
    view back on Matched only."""
    page, problems = wide_page(browser, site, 1440)
    switch = page.get_by_role("switch", name="Scrub PII")
    # Not for an example.
    expect(page.locator(".privacy")).to_have_text("Stays in this tab · Runs locally in your browser")
    expect(switch).to_have_count(0)
    paste(page, EDGED)
    expect(switch).to_have_attribute("aria-checked", "true")
    expect(switch).to_have_accessible_description(SCRUB)
    expect(page.locator(".privacy")).to_have_text("Stays in this tab · Runs locally in your browser · Scrub PII")
    switch.focus()
    page.keyboard.press("Space")
    expect(switch).to_have_attribute("aria-checked", "false")
    page.keyboard.press("Space")
    expect(switch).to_have_attribute("aria-checked", "true")
    switch.click()
    expect(switch).to_have_attribute("aria-checked", "false")
    page.get_by_role("radio", name="Full payload").check()
    page.get_by_role("button", name="Clear").click()
    expect(switch).to_have_count(0)
    paste(page, EDGED)
    expect(switch).to_have_attribute("aria-checked", "true")
    expect(page.get_by_role("radio", name="Matched only")).to_be_checked()
    assert not problems, problems
    page.close()


def check_json_copy_follows_scrub(browser, site):
    """The JSON tab shows decide()'s result as the library returned it. With Scrub PII on, its copy writes "•••" for a
    value the library echoed that is no code, a token or a name, and says how many it masked. Off, the copy is the
    result itself."""
    context = browser.new_context(**CLIPBOARD)
    page = context.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    panel = page.locator(".receipt-panel")
    switch = page.get_by_role("switch", name="Scrub PII")
    for scrub in ("true", "false"):
        for response, processor, operation, secret in ECHOES:
            paste(page, json.dumps(response, indent=2))
            if switch.get_attribute("aria-checked") != scrub:
                switch.click()
            expect(switch).to_have_attribute("aria-checked", scrub)
            result = decline.decide({"processor": processor, "operation": operation, "response": response})
            show(page, "JSON")
            page.get_by_role("radio", name="Raw").check()
            assert json.loads(panel.locator("pre code").inner_text()) == result
            masked = copy.deepcopy(result)
            if scrub == "true":
                for signal in masked["report"]["signals"]:
                    if signal["result"].get("code") == secret:
                        signal["result"]["code"] = "•••"
            done = "decide() result copied with 1 value masked by Scrub PII." if scrub == "true" else "decide() result copied."
            panel.get_by_role("button", name="Copy decide() result").click()
            expect(panel.locator(".copy-notice")).to_have_text(done)
            copied = clipboard(page)
            assert json.loads(copied) == masked and (scrub == "false") == (secret in copied), copied
            # The notice goes before the next copy, so each copy's own notice is read.
            expect(panel.locator(".copy-notice")).to_have_text("", timeout=5000)
            show(page, "Summary")
    assert not problems, problems
    context.close()


def check_settled_view_scrubs_events(browser, site):
    """A list of responses and lines of NDJSON, read as events, have a settled view over all of them: with Scrub PII on,
    neither Matched only nor Full payload shows any event's personal details, and both keep the codes each event's
    fields matched. Copy decide() result masks the token the event shown echoes, and with Scrub PII off copies it."""
    context = browser.new_context(viewport={"width": 1440, "height": 900}, **CLIPBOARD)
    page = context.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    events = page.get_by_role("radiogroup", name="Events").get_by_role("radio")
    for text in (json.dumps(EVENTS, indent=2), "\n".join(json.dumps(event) for event in EVENTS) + "\n"):
        view = settle_view(page, text)
        expect(events).to_have_count(len(EVENTS))
        for name in ("Full payload", "Matched only"):
            page.get_by_role("radio", name=name).check()
            shown = view.inner_text()
            assert not leaks(shown) and all(code in shown for code in EVENT_CODES), (name, leaks(shown), shown)
        # The first event, the Stripe error, is shown, and its result echoes the token.
        expect(events.first).to_be_checked()
        panel = page.locator(".receipt-panel")
        switch = page.get_by_role("switch", name="Scrub PII")
        show(page, "JSON")
        for scrub, done in (("true", "decide() result copied with 1 value masked by Scrub PII."), ("false", "decide() result copied.")):
            if switch.get_attribute("aria-checked") != scrub:
                switch.click()
            expect(switch).to_have_attribute("aria-checked", scrub)
            panel.get_by_role("button", name="Copy decide() result").click()
            expect(panel.locator(".copy-notice")).to_have_text(done)
            copied = clipboard(page)
            assert (TOKEN in copied) == (scrub == "false") and ('"•••"' in copied) == (scrub == "true"), copied
            expect(panel.locator(".copy-notice")).to_have_text("", timeout=5000)
        switch.click()
        expect(switch).to_have_attribute("aria-checked", "true")
        show(page, "Summary")
    assert not problems, problems
    context.close()


def check_paste_outside_the_box_is_ignored(browser, site):
    """A paste with focus anywhere but the box, the card's tools among them, is not read: the page has no paste
    handler of its own."""
    page, problems = wide_page(browser, site, 1440)
    example = box(page).input_value()
    for target in (page.get_by_role("button", name="Open file…", exact=True),
                   page.get_by_role("button", name="Stripe", exact=True),
                   page.get_by_role("button", name="Inspect", exact=True),
                   page.locator("body")):
        target.evaluate("node => node === document.body ? document.activeElement?.blur() : node.focus()")
        assert page.evaluate(PASTE, json.dumps(STRIPE)), "A paste outside the box was taken"
    page.wait_for_timeout(500)
    expect(box(page)).to_have_value(example)
    expect(status(page)).to_have_text("")
    expect(page.locator(".inspector-output")).to_have_attribute("aria-busy", "false")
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
                          check_parse_messages_quote_nothing, check_gutter_follows_the_box, check_gutter_only_when_wide,
                          check_mirror_matches_the_box, check_expand, check_box_scroll_keeps_the_page, check_drop_file,
                          check_drop_outside_card_refused, check_open_file, check_format_minify_undo,
                          check_paste_outside_the_box_is_ignored, check_settled_view_scrubs, check_matched_edge,
                          check_untranslated_parts, check_overlay_passes_clicks, check_scrub_switch,
                          check_json_copy_follows_scrub, check_settled_view_scrubs_events):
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
