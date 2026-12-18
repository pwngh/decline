"""Serve the built site as GitHub Pages does and use it in a browser."""

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import sys
from threading import Thread

from playwright.sync_api import Error, expect, sync_playwright

BUILD = Path(__file__).resolve().parents[1] / "build/client"
BASE = "/decline/"
# The engine the browser checks run in: chromium, the default, firefox or webkit.
ENGINE = os.environ.get("BROWSER", "chromium")
# What a page needs to read the clipboard. Firefox needs nothing, and WebKit lets a page write to it after a click.
CLIPBOARD = {"permissions": {"chromium": ["clipboard-read", "clipboard-write"], "firefox": [], "webkit": ["clipboard-read"]}[ENGINE]}
# Safari on macOS moves focus to links with Option+Tab, and Tab alone skips them.
TAB = "Alt+Tab" if ENGINE == "webkit" and sys.platform == "darwin" else "Tab"
# The library tries XML while it detects a response, so text that is not XML fails an XML parse. Firefox reports that
# parse error, and WebKit applies the page's policy to the parse's error document and reports its styles.
XML_ERRORS = {
    "firefox": ("XML Parsing Error:",),
    "webkit": ("Refused to apply a stylesheet because its hash, its nonce, or 'unsafe-inline' appears in neither",),
}.get(ENGINE, ())
# Warnings the checks ignore, as they come from the engine rather than from the site. Firefox can warn that it reordered
# a page's microtasks, naming the page but no script line, and warns when leaving a page stops a module that was still
# loading. A module that fails to load for good fails the same checks in Chromium. WebKit warns when a preloaded script
# runs more than a few seconds after the page has loaded, as it can while a slow runner hydrates a large page.
ENGINE_WARNINGS = {
    "firefox": ("The execution of microtasks on this page was reordered to avoid unsafe execution.",
                "Loading failed for the module with source"),
    "webkit": ("was preloaded using link preload but not used within a few seconds from the window's load event",),
}.get(ENGINE, ())
# How each engine reports a request cut short by leaving the page. WebKit names it either way.
ABORTED = {"chromium": ("net::ERR_ABORTED",), "firefox": ("NS_BINDING_ABORTED",),
           "webkit": ("Load request cancelled", "cancelled")}[ENGINE]
# On a CI runner, the largest provider page (2.4 MB of HTML) can take longer than Playwright's 5 seconds to hydrate,
# in WebKit above all, so assertions wait up to 20 seconds.
expect.set_options(timeout=20_000)
# Under npm, the output pipe can be non-blocking, and a long failure message would then end a run with
# BlockingIOError.
for stream in (sys.stdout, sys.stderr):
    os.set_blocking(stream.fileno(), True)


class Pages(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        return super().translate_path(path.removeprefix("/decline"))

    def __init__(self, *args):
        super().__init__(*args, directory=BUILD)

    def send_error(self, code, message=None, explain=None):
        """A missing address gets 404.html, as GitHub Pages serves it."""
        if code != 404:
            return super().send_error(code, message, explain)
        body = (BUILD / "404.html").read_bytes()
        self.send_response(404)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command != "HEAD":
            self.wfile.write(body)

    def log_message(self, *args):
        pass


def launch(driver, **options):
    """Start the engine that BROWSER names."""
    return getattr(driver, ENGINE).launch(**options)


def problem(message):
    """Whether a console message is an error or a warning, other than one the engine adds on its own."""
    return message.type in ("error", "warning") and not any(text in message.text for text in ENGINE_WARNINGS)


def started(page):
    """Wait until React has taken over the page. The page's policy rules out wait_for_function."""
    for _ in range(500):
        if page.evaluate("Object.keys(document.querySelector('h1')).some(key => key.startsWith('__react'))"):
            return
        page.wait_for_timeout(20)
    raise AssertionError(f"React did not start on {page.url}")


def read_clipboard(page):
    """The clipboard's text. Firefox can refuse a read made just after a click, while the page may still be writing the
    clipboard, so a refused read is tried again for up to two seconds."""
    for _ in range(10):
        try:
            return page.evaluate("navigator.clipboard.readText()")
        except Error as error:
            if "Clipboard read operation is not allowed" not in error.message:
                raise
            page.wait_for_timeout(200)
    return page.evaluate("navigator.clipboard.readText()")


def check_every_page(browser, site):
    """Each page starts without an error, a blocked resource or a request to another server, and fits a phone."""
    page = browser.new_page(viewport={"width": 320, "height": 844})
    problems = []
    page.on("console", lambda message: problems.append(message.text) if problem(message) else None)
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("request", lambda request: None if request.url.startswith((site, "data:")) else problems.append(request.url))
    for file in sorted(BUILD.rglob("index.html")):
        path = file.relative_to(BUILD).as_posix().removesuffix("index.html")
        page.goto(site + path)
        started(page)
        assert not problems, (path, problems)
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), path
    page.close()


def check_filter(browser, site):
    provider = site + "providers/braintree/"
    for width in (390, 1440):
        page = browser.new_page(viewport={"width": width, "height": 844})
        page.goto(provider)
        query = page.get_by_role("searchbox", name="Filter codes or meanings")
        field = page.get_by_role("combobox", name="Response field")
        status = page.locator(".matches")
        advice = page.locator('tr[id="code:braintree:node:merchantAdviceCode:21"]')

        query.fill("2001")
        expect(status).to_have_text("1 exact match")
        expect(page.locator(".code-table tbody tr:visible .key")).to_have_text(["2001"])
        field.select_option(label="node / merchantAdviceCode")
        expect(status).to_contain_text("No matches")
        expect(page.locator(".field-group:visible")).to_have_count(0)
        query.fill("")
        expect(page.locator(".field-group h3:visible code")).to_have_text(["merchantAdviceCode"])
        expect(advice).to_be_visible()
        query.fill("private-search-example")
        expect(status).to_contain_text("No matches")
        expect(page).to_have_url(provider)
        page.get_by_role("button", name="Reset").click()
        expect(query).to_have_value("")
        expect(query).to_be_focused()
        expect(field).to_have_value("")
        expect(status).to_be_empty()
        query.fill("2001")
        query.press("Escape")
        expect(query).to_have_value("")

        # A link to a filtered-out row brings it back.
        query.fill("2001")
        expect(advice).to_be_hidden()
        page.evaluate("location.hash = 'code:braintree:node:merchantAdviceCode:21'")
        expect(query).to_have_value("")
        expect(advice).to_be_in_viewport()
        expect(advice.locator(".action code")).to_have_text("stop_recurring")
        expect(page.locator("tr.warning:target")).to_be_visible()

        source = advice.locator(".source-list li").first
        expect(source).to_be_hidden()
        advice.get_by_text("Sources (").click()
        expect(source.locator("q")).not_to_be_empty()
        expect(source.locator("time")).to_have_text(re.compile(r"^\d{4}-\d{2}-\d{2}$"))
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        advice.get_by_text("Sources (").click()
        expect(source).to_be_hidden()

        query.fill("2001")
        page.go_back()
        expect(page).to_have_url(provider)
        page.go_forward()
        expect(advice).to_be_in_viewport()
        page.close()


def check_early_typing(browser, site):
    """Text typed while the scripts are still loading filters the page once they arrive."""
    page = browser.new_page()
    held = []
    page.route("**/entry.client-*.js", held.append)
    with page.expect_request("**/entry.client-*.js"):
        page.goto(site + "providers/stripe/", wait_until="commit")
    query = page.get_by_role("searchbox", name="Filter codes or meanings")
    query.fill("lost_card")
    expect(page.locator(".matches")).to_be_empty()
    held.pop().continue_()
    started(page)
    expect(query).to_have_value("lost_card")
    expect(page.locator(".matches")).to_have_text("1 exact match")
    page.close()


def check_row_links(browser, site):
    for width, scripts in ((320, False), (390, True), (1280, True)):
        page = browser.new_page(viewport={"width": width, "height": 844}, java_script_enabled=scripts)
        for api, field, action in (("card-present-nvp", "Reason Code", "stop"),
                                   ("json", "transactionResponse.responseCode", "check_status_first")):
            anchor = f"code:authorize.net:{api}:{field.replace(' ', '~20')}:4"
            page.goto(f"{site}providers/authorize-net/#{anchor}")
            row = page.locator("tr:target")
            context = row.locator(".row-scope")
            expect(context).to_contain_text(f"Authorize.net · {api}")
            expect(context.locator("code")).to_have_text(field)
            expect(context).to_be_in_viewport(ratio=1)
            step = row.locator('[data-label="Next step"]')
            expect(step).to_have_text(action)
            expect(step).to_be_in_viewport(ratio=1)
            row.get_by_text("Sources (").click()
            expect(row.locator(".sources q").first).to_be_visible()
            expect(row.locator(".row-copy")).to_be_visible(visible=scripts)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        page.close()


def check_stacked_rows(browser, site):
    """On a phone and in a window beside the menu, a stacked row's only detail cell is as wide as its name."""
    for width in (390, 1024):
        page = browser.new_page(viewport={"width": width, "height": 844})
        for path in ("install/", "reference/"):
            page.goto(site + path)
            started(page)
            page.evaluate("document.querySelectorAll('details').forEach(details => details.open = true)")
            rows = page.locator(".table-scroll tbody tr")
            expect(rows.first).to_have_css("display", "grid")
            narrow = rows.evaluate_all("""rows => rows.filter(row => row.querySelectorAll("td").length === 1)
                .filter(row => row.querySelector("td").offsetWidth < row.querySelector("th").offsetWidth)
                .map(row => row.querySelector("th").textContent)""")
            assert not narrow, (path, width, len(narrow), narrow[:3])
        page.close()


def check_copied_link(browser, site):
    context = browser.new_context(**CLIPBOARD)
    page = context.new_page()
    page.goto(site + "categories/insufficient-funds/")
    row = page.locator("tr[id]").first
    row.get_by_role("button", name="Copy link to code").click()
    expect(page.get_by_text("Row link copied.", exact=True)).to_be_visible()
    link = page.evaluate("navigator.clipboard.readText()")
    page.goto(link)
    expect(page.locator("tr:target")).to_be_in_viewport()
    assert "/providers/" in link

    # A browser can still refuse. The link is then offered for a manual copy.
    page.evaluate("void (navigator.clipboard.writeText = () => Promise.reject(new Error()))")
    page.locator("tr:target").get_by_role("button", name="Copy link to code").click()
    manual = page.get_by_label("Use your system copy command.")
    expect(manual).to_be_focused()
    expect(manual).to_have_value(link)
    manual.blur()
    expect(manual).to_have_count(0)
    context.close()


def check_code_samples(browser, site):
    """Copy takes the whole sample, including names that open a preview, and a result is valid JSON."""
    context = browser.new_context(**CLIPBOARD)
    page = context.new_page()
    page.goto(site + "docs/")
    started(page)
    tabs = page.locator("#response-decision ~ .language-tabs").first
    tabs.locator("label", has_text="Python").click()
    sample = tabs.locator(".radio-panel:visible .code-block")
    sample.get_by_role("button", name="Copy Python").click()
    expect(page.get_by_text("Python copied.", exact=True)).to_be_visible()
    copied = page.evaluate("navigator.clipboard.readText()")
    assert copied == sample.locator("pre").text_content()
    assert "primary_decision" in copied
    compile(copied, "Python sample", "exec")

    result = page.locator("#rest-request .result")
    copy = result.get_by_role("button", name="Copy payment")
    expect(copy).to_be_hidden()
    result.get_by_text("Example result").click()
    copy.click()
    expect(page.get_by_text("payment copied.", exact=True)).to_be_visible()
    assert json.loads(page.evaluate("navigator.clipboard.readText()"))["reason"] == "held_for_review"
    context.close()


def check_previews(browser, site):
    """A name opens its preview inside the window. Arrow keys step through the reference values."""
    for width, scripts in ((320, False), (390, True), (1280, True)):
        page = browser.new_page(viewport={"width": width, "height": 700}, java_script_enabled=scripts)
        page.goto(site + "docs/")
        preview = page.locator(".preview:popover-open")
        for name in (page.locator("pre .explained").first, page.locator("pre .explained").last):
            # From the keyboard, as Safari does not focus a button that is clicked.
            name.press("Enter")
            expect(preview).to_have_attribute("id", name.get_attribute("popovertarget"))
            expect(preview).to_be_in_viewport(ratio=1)
            page.keyboard.press("Escape")
            expect(preview).to_have_count(0)
            expect(name).to_be_focused()

        page.goto(site + "reference/")
        page.get_by_role("button", name="ask_new_card", exact=True).press("Enter")
        expect(preview.locator("pre")).to_contain_text('"baseAction": "ask_new_card"')
        expect(preview).to_be_in_viewport(ratio=1)
        if scripts:
            page.keyboard.press("ArrowDown")
            expect(preview.locator("pre")).to_contain_text('"baseAction": "reverify_card"')
            page.keyboard.press("ArrowUp")
            expect(preview.locator("pre")).to_contain_text('"baseAction": "ask_new_card"')
        page.close()


T1 = {"processor": "braintree", "response": {"processorResponseCode": "2001", "merchantAdviceCode": "21"}}


def check_json_opens_at_the_answer(browser, site):
    """A result opens settled at its answer: long parts fold under their first line, no box clips a line,
    Enter opens a fold and Escape folds it again. Copy takes the whole result, folded parts included, and leaves out
    the notes that name the field that decided each action. The docs page shows decide() as the reference does."""
    sys.path.insert(0, str(BUILD.parents[2] / "clients/python"))
    import decline  # noqa: PLC0415  The library's Python client reads the same catalog.

    for width, scripts, path in ((390, False, "reference/"), (390, True, "reference/"), (1280, True, "reference/"),
                                 (1280, False, "reference/"), (390, True, "docs/"), (1280, False, "docs/")):
        context = browser.new_context(viewport={"width": width, "height": 900}, java_script_enabled=scripts,
                                      **(CLIPBOARD if scripts else {}))
        page = context.new_page()
        page.goto(site + path)
        if scripts:
            started(page)
        cases = page.get_by_role("group", name="decide() examples")
        result = cases.locator(".radio-panel:visible .example-result:visible .json-view")
        expect(result).to_have_count(1)
        expect(result).to_contain_text('"action": "contact_customer"')
        expect(result.get_by_text('"action": "stop_recurring"')).to_be_visible()
        notes = result.locator(".l[data-note]").evaluate_all("""lines => lines.map((line) =>
            [line.textContent.trim(), line.dataset.note, getComputedStyle(line, "::after").content])""")
        assert [[text, note] for text, note, _ in notes] == [
            ['"action": "contact_customer",', "decided by processorResponseCode 2001"],
            ['"action": "stop_recurring"', "decided by merchantAdviceCode 21"]], notes
        # Engines report the note's content resolved, or as the attribute it reads.
        assert all(shown in (f'"{note}"', "attr(data-note)") for _, note, shown in notes), notes
        report = result.locator(".json-fold")
        expect(report).to_have_count(1)
        expect(report.locator("summary")).to_contain_text('"report": {')
        expect(report.locator(".fold-note")).to_have_text("97 lines")
        expect(report.locator("pre")).to_be_hidden()
        assert result.evaluate("""view => [...view.querySelectorAll("pre")].filter((pre) => pre.checkVisibility())
            .every((pre) => pre.scrollHeight <= pre.clientHeight)"""), width
        report.locator("summary").press("Enter")
        expect(report.locator("pre")).to_contain_text('"signals": [')
        expect(report.locator("pre")).to_be_visible()
        if scripts:
            report.locator("summary").press("Escape")
            expect(report.locator("pre")).to_be_hidden()
            expect(report.locator("summary")).to_be_focused()
            result.get_by_role("button", name="Copy decide() result").click()
            expect(page.get_by_text("decide() result copied.", exact=True)).to_be_visible()
            copied = page.evaluate("navigator.clipboard.readText()")
            # The JavaScript and Python clients print this result with the same keys in the same order.
            assert copied == json.dumps(decline.decide(T1), indent=2, ensure_ascii=False)

        cases.locator("label", has_text="Unresolved with stop").click()
        second = cases.locator(".radio-panel:visible .example-result:visible .json-view")
        expect(second).to_contain_text('"primaryDecision": null')
        expect(second).to_contain_text('"action": "stop_recurring"')

        if path == "docs/":
            context.close()
            continue
        # A docs result folds a signal that repeats the primary entry, so the stop is in view once it opens.
        page.goto(site + "docs/")
        if scripts:
            started(page)
        sale = page.locator("#braintree-sale ~ details.result").first
        sale.locator("summary").first.click()
        repeat = sale.locator(".json-fold")
        expect(repeat.locator(".fold-note")).to_have_text(re.compile(r"^\d+ lines, same as primary$"))
        stop = sale.get_by_text('"baseAction": "stop_recurring"')
        stop.scroll_into_view_if_needed()
        try:
            expect(stop).to_be_in_viewport()
        except AssertionError as error:
            # Rare in WebKit on Linux and not reproduced yet. Where things are next time tells which step failed.
            where = stop.evaluate("""line => [line.closest("details.result").open, Math.round(scrollY),
                Math.round(line.getBoundingClientRect().top), innerHeight, location.href]""")
            raise AssertionError(f"The stop is out of view at {width} px, scripts {scripts}: open, scrollY, top, "
                                 f"height, address {where}") from error
        context.close()


def decide_call(page, path):
    """decide()'s call, with its text and fields beside its examples, and the heading above it."""
    if path == "docs/":
        return page.locator("#decide > .call"), page.locator("#decide > h2")
    return page.locator(".call").filter(has=page.locator("#decide")), page.locator("#decide")


def check_calls_beside_their_text(browser, site):
    """On wide screens each call's example sits beside its text and stays in view while the text scrolls. It scrolls
    on its own when it is taller than the window. Phones stack the example under the returned fields. decide() on
    the docs page sits as it does on the API Reference."""
    for scripts, path in ((True, "reference/"), (False, "reference/"), (True, "docs/"), (False, "docs/")):
        context = browser.new_context(viewport={"width": 1280, "height": 900}, java_script_enabled=scripts)
        page = context.new_page()
        page.goto(site + path + "#decide")
        if scripts:
            started(page)
        call, heading = decide_call(page, path)
        text, example = call.locator("> .call-text"), call.locator("> .call-example")
        assert call.evaluate("call => getComputedStyle(call).display") == "grid"
        assert example.bounding_box()["x"] > text.bounding_box()["x"] + text.bounding_box()["width"]
        if path == "reference/":
            assert page.locator(".call").filter(has=page.locator("#customer-text")).evaluate(
                "call => getComputedStyle(call).display") == "block"
        # Scroll until the call runs past both edges of the window.
        box = call.bounding_box()
        page.mouse.move(300, 450)
        page.mouse.wheel(0, box["y"] + (box["height"] - 900) / 2)
        expect(heading).not_to_be_in_viewport()
        top = example.bounding_box()["y"]
        assert -1 <= top <= 1, top
        assert example.evaluate("box => box.scrollHeight > box.clientHeight && box.scrollWidth <= box.clientWidth")
        stop = example.locator(".example-result:visible").get_by_text('"action": "stop_recurring"')
        stop.scroll_into_view_if_needed()
        expect(stop).to_be_in_viewport()
        expect(heading).not_to_be_in_viewport()
        context.close()

    for path in ("reference/", "docs/"):
        page = browser.new_page(viewport={"width": 390, "height": 800})
        page.goto(site + path + "#decide")
        call, _ = decide_call(page, path)
        assert call.evaluate("call => getComputedStyle(call).display") == "block"
        fields = call.get_by_role("region", name="decide() returned fields").bounding_box()
        assert call.locator("> .call-example").bounding_box()["y"] >= fields["y"] + fields["height"]
        page.close()


STOPS = ['"stops": [', "{", '"signalIndex": 1,', '"action": "stop_recurring"', "}", "],"]


def center(locator):
    box = locator.bounding_box()
    return box["x"] + box["width"] / 2, box["y"] + box["height"] / 2


def check_fields_mark_their_lines(browser, site):
    """A row of decide()'s fields table marks its field's lines in the result shown, from the pointer or the
    keyboard, and the result beside the table scrolls them into view while the page stays. A marked line leads back
    to its row. Without scripts nothing is marked and the rows take no focus."""
    for path in ("docs/", "reference/"):
        page = browser.new_page(viewport={"width": 1280, "height": 900}, java_script_enabled=False)
        page.goto(site + path + "#decide")
        call, _ = decide_call(page, path)
        call.get_by_role("region", name="decide() returned fields").locator("tr", has_text="stops[]").hover()
        expect(call.locator(".marked")).to_have_count(0)
        expect(call.locator("tr[tabindex]")).to_have_count(0)
        page.close()

        page = browser.new_page(viewport={"width": 1280, "height": 900})
        page.goto(site + path + "#decide")
        started(page)
        call, _ = decide_call(page, path)
        rows = call.get_by_role("region", name="decide() returned fields")
        stops, report = rows.locator("tr[data-row='stops[]']"), rows.locator("tr[data-row=report]")
        lines = call.locator(".example-result:visible .l.marked:visible")
        expect(rows.locator("tr[tabindex='0']")).to_have_count(7)
        stops.scroll_into_view_if_needed()
        scrolled = page.evaluate("scrollY")
        stops.hover()
        expect(stops).to_have_class("marked")
        expect(lines).to_have_count(len(STOPS))
        assert [text.strip() for text in lines.all_text_contents()] == STOPS
        expect(lines.first).to_be_in_viewport()
        expect(lines.last).to_be_in_viewport()
        assert page.evaluate("scrollY") == scrolled
        # The pointer crosses to the result and the marks stay. A click on a marked line leads back to its row.
        page.mouse.move(*center(lines.nth(1)))
        expect(lines).to_have_count(len(STOPS))
        lines.nth(1).click()
        expect(stops).to_be_focused()
        expect(stops).to_be_in_viewport()

        # From the keyboard: a row's focus marks its lines, Enter goes to them and back, Escape clears them.
        report.focus()
        expect(lines).to_have_text(['"report": {'])
        page.keyboard.press("Enter")
        expect(lines).to_be_focused()
        page.keyboard.press("Enter")
        expect(report).to_be_focused()
        page.keyboard.press("Escape")
        expect(call.locator(".marked")).to_have_count(0)
        # Another case shows the same row's lines in its own result.
        call.get_by_role("group", name="decide() examples").locator("label", has_text="Single field matched").click()
        rows.locator("tr[data-row=action]").hover()
        expect(lines).to_have_text(['"action": "check_status_first",'])
        page.mouse.move(5, 5)
        expect(call.locator(".marked")).to_have_count(0)
        page.close()


def check_menu(browser, site):
    for width, scripts in ((320, False), (320, True), (390, True)):
        page = browser.new_page(viewport={"width": width, "height": 844}, java_script_enabled=scripts)
        page.goto(site + "providers/stripe/")
        if scripts:
            started(page)
        menu = page.get_by_role("button", name="Menu")
        nav = page.locator("#sections")
        github = page.get_by_role("link", name="Decline on GitHub")
        expect(github).to_be_in_viewport(ratio=1)
        # Nothing in the narrow header covers the GitHub link, with the search button beside it.
        assert github.evaluate("""link => {
            const box = link.getBoundingClientRect();
            return document.elementFromPoint(box.left + box.width / 2, box.top + box.height / 2).closest("a") === link;
        }"""), width
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        expect(nav).to_be_hidden()
        menu.press("Enter")
        expect(nav).to_be_visible()
        expect(nav.locator('[aria-current="page"]')).to_have_text("Stripe")
        page.keyboard.press("Escape")
        expect(nav).to_be_hidden()
        expect(menu).to_be_focused()
        menu.click()
        nav.get_by_role("link", name="Hard Declines").click()
        expect(page).to_have_url(site + "categories/hard-decline/")
        if scripts:
            menu.click()
            page.set_viewport_size({"width": 1440, "height": 900})
            expect(menu).to_be_hidden()
            expect(nav).to_be_visible()
            page.set_viewport_size({"width": width, "height": 844})
            expect(nav).to_be_hidden()
        page.close()


def check_current_page_in_sidebar(browser, site):
    page = browser.new_page(viewport={"width": 1440, "height": 600})
    page.goto(site + "providers/visa/")
    expect(page.locator('.sidebar [aria-current="page"]')).to_be_in_viewport(ratio=1)
    assert page.evaluate("scrollY") == 0
    page.close()


def main():
    # A cold page requests more assets at once than the default backlog on older Python runtimes.
    ThreadingHTTPServer.request_queue_size = 128
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        with sync_playwright() as driver:
            browser = launch(driver)
            for check in (check_every_page, check_filter, check_early_typing, check_row_links, check_stacked_rows,
                          check_copied_link, check_code_samples, check_previews, check_json_opens_at_the_answer,
                          check_calls_beside_their_text, check_fields_mark_their_lines, check_menu,
                          check_current_page_in_sidebar):
                check(browser, site)
                print(check.__name__.replace("_", " "), "passed")
            browser.close()
        server.shutdown()


if __name__ == "__main__":
    main()
