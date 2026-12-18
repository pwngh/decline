"""Pasted responses stay in the tab. Names, emails, card digits and ids never reach the result, the address,
the page's storage or the network, whichever way a response is pasted. The responses and the details they hold
come from leaks.py."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

# A runner such as runpy leaves the script's own folder off the path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import BASE, CLIPBOARD, launch, Pages, problem, started  # noqa: E402
from leaks import leaks, RESPONSES, unfold  # noqa: E402
from receipt import real_paste  # noqa: E402

# decide() echoes these values in its result, and the JSON tab shows that result as the library returned it (9.1 of
# the homepage spec). Its copy, under Scrub PII as the page starts, masks them, and every other tab, status and copy
# holds none of them.
ECHOED = {"Checkout.com status holding a name", "Stripe code holding a token"}

STORED = """async () => {
    const stored = [document.cookie];
    for (const storage of [localStorage, sessionStorage]) {
        for (let i = 0; i < storage.length; i++) stored.push(storage.key(i), storage.getItem(storage.key(i)));
    }
    stored.push(...(await indexedDB.databases()).map(({ name }) => name));
    stored.push(...await caches.keys());
    stored.push(...(await navigator.serviceWorker.getRegistrations()).map(({ scope }) => scope));
    return stored.filter(Boolean);
}"""


def watch(page, site):
    """Every request, and anything the page reports as wrong."""
    seen = {"requests": [], "problems": []}
    page.on("request", lambda request: seen["requests"].append(request))
    page.on("websocket", lambda socket: seen["problems"].append("websocket " + socket.url))
    page.on("popup", lambda popup: seen["problems"].append("popup " + popup.url))
    page.on("console", lambda message: seen["problems"].append(message.text) if problem(message) else None)
    page.on("pageerror", lambda error: seen["problems"].append(str(error)))
    return seen


def check_sent_and_stored(page, site, seen):
    for request in seen["requests"]:
        # Only the site's own files, fetched, never sent to.
        assert request.url.startswith(site) and request.method == "GET", (request.method, request.url)
        sent = request.url + json.dumps(request.headers) + (request.post_data or "")
        assert not leaks(sent), (request.url, leaks(sent))
    assert seen["problems"] == [], seen["problems"]
    assert page.evaluate(STORED) == []


def check_shown(page, region, what):
    """The result in each tab, with every panel open and every "more" pressed, its links and the clipboard after each
    Copy button hold none of the details. Only the JSON tab's own text shows a value the library echoes."""
    # A list of possible matches has no tabs.
    for tab in [None, *region.get_by_role("tab").all()]:
        if tab:
            tab.click()
        unfold(region)
        text = region.inner_text() + " ".join(region.locator("a[href]").evaluate_all("links => links.map(link => link.href)"))
        echoed = what in ECHOED and tab and tab.inner_text() == "JSON"
        assert text.strip() and (echoed or not leaks(text)), (what, tab and tab.inner_text(), leaks(text))
        for button in region.get_by_role("button", name=re.compile("^Copy")).all():
            if button.is_visible():
                button.click()
                copied = page.evaluate("navigator.clipboard.readText()")
                assert copied and not leaks(copied), (what, copied[:200])
    for status in page.get_by_role("status").all():
        assert not leaks(status.inner_text()), (what, status.inner_text())
    assert not leaks(page.title()), page.title()


def check_homepage_inspector(browser, site):
    """Each response pasted on the homepage is read in the tab and shown without its personal details."""
    context = browser.new_context(**CLIPBOARD)
    page = context.new_page()
    seen = watch(page, site)
    page.goto(site)
    started(page)
    box = page.get_by_role("textbox", name="Response, field or code")
    expect(box).to_have_accessible_description(re.compile("Stays in this tab · Runs locally in your browser"))
    history = page.evaluate("history.length")
    output = page.locator(".inspector-output")
    for what, response in RESPONSES.items():
        real_paste(page, json.dumps(response, indent=2))
        expect(output).to_have_attribute("aria-busy", "false")
        check_shown(page, output, what)
        assert page.url == site, page.url
        assert page.evaluate("history.length") == history
    check_sent_and_stored(page, site, seen)
    context.close()


def check_search_inspector(browser, site):
    """A response pasted into search is read in the tab, and going back to search leaves nothing of it."""
    context = browser.new_context(**CLIPBOARD)
    page = context.new_page()
    seen = watch(page, site)
    page.goto(site + "docs/")
    started(page)
    # React can start on the page before search listens for its shortcut.
    expect(page.locator(".search-trigger[data-ready]").first).to_be_attached()
    history = page.evaluate("history.length")
    dialog = page.get_by_role("dialog")
    search = page.get_by_role("combobox", name="Code or meaning")
    for what in ("Braintree sale result", "Stripe error body", "Checkout.com decline"):
        page.keyboard.press("/")
        # Search gives its box focus as it opens. If it does not open, say what the page showed instead.
        try:
            expect(search).to_be_focused()
        except AssertionError as error:
            shown = page.evaluate("""() => {
                const focused = document.activeElement;
                return {
                    focused: focused && `${focused.tagName} ${focused.className} ${focused.getAttribute('aria-label') || ''}`,
                    statuses: [...document.querySelectorAll('[role=status]')].map(status => status.textContent).filter(Boolean),
                    dialogs: document.querySelectorAll('.search-dialog').length,
                };
            }""")
            raise AssertionError(f"/ did not open search for the {what}: {shown} {seen['problems']}") from error
        page.evaluate("""text => {
            const data = new DataTransfer();
            data.setData('text/plain', text);
            // Firefox fills the event's clipboard from dataType and data, the other engines from clipboardData.
            document.activeElement.dispatchEvent(new ClipboardEvent('paste', {clipboardData: data, dataType: 'text/plain', data: text, bubbles: true, cancelable: true}));
        }""", json.dumps(RESPONSES[what], indent=2))
        expect(dialog.get_by_role("heading", name="Inspect a response")).to_be_visible()
        output = dialog.locator(".inspector-output")
        expect(output).to_have_attribute("aria-busy", "false")
        check_shown(page, output, what)
        dialog.get_by_role("button", name="Back to search").click()
        expect(search).to_have_value("")
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        # Search takes its next shortcut once the closed dialog has left the page.
        expect(page.locator(".search-dialog")).to_have_count(0)
        assert page.url == site + "docs/", page.url
        assert page.evaluate("history.length") == history
    check_sent_and_stored(page, site, seen)
    context.close()


def main():
    ThreadingHTTPServer.request_queue_size = 128
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        with sync_playwright() as driver:
            browser = launch(driver)
            for check in (check_homepage_inspector, check_search_inspector):
                check(browser, site)
                print(check.__name__.replace("_", " "), "passed")
            browser.close()
        server.shutdown()


if __name__ == "__main__":
    main()
