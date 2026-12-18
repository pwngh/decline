"""Side by side follows the homepage's receipt: a dot marks the pair whose codes mean what the receipt says, the
receipt's Compare side by side button opens that pair, and each card loads its code into the inspector. In a browser
against the built site."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from browser import BASE, launch, Pages, problem, started, XML_ERRORS  # noqa: E402

PAIRS = ["Held for review", "Recurring stop", "Lost or stolen", "Unauthorized ACH"]
HELD = {"transactionResponse": {"responseCode": "4"}}
INK = "rgb(25, 43, 41)"


def watch(page, site):
    """Collect console errors and warnings, page errors and requests to other servers."""
    problems = []
    page.on("console", lambda message: problems.append(message.text) if problem(message)
            and not any(text in message.text for text in XML_ERRORS) else None)
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("request", lambda request: None if request.url.startswith((site, "data:"))
            else problems.append(request.url))
    return problems


def visit(browser, site, width=1280, height=800):
    page = browser.new_page(viewport={"width": width, "height": height})
    problems = watch(page, site)
    page.goto(site)
    started(page)
    return page, problems


def box(page):
    return page.get_by_role("textbox", name="Response, field or code")


def heading(page):
    return page.locator(".inspector .receipt .outcome h2")


def labels(page):
    return page.locator("#compare .radio-tabs > label")


def marked(page):
    """The tabs the dot marks."""
    return page.locator("#compare label.matches-receipt")


def dot(page, title):
    """The background of the dot after a tab's label."""
    return page.locator("#compare label", has_text=title).evaluate(
        "label => getComputedStyle(label, '::after').backgroundColor")


def example(page, name):
    page.get_by_role("group", name="Examples").get_by_role("button", name=name).click()


def tab(page, title):
    return page.locator("#compare").get_by_role("radio", name=title)


def follows(page, title):
    """The dot marks one tab, whose radio says it matches the receipt, and no other radio says so."""
    expect(marked(page)).to_have_text([title])
    for name in PAIRS:
        if name == title:
            expect(tab(page, name)).to_have_accessible_description("Matches your receipt")
        else:
            expect(tab(page, name)).not_to_have_attribute("aria-describedby", "outcome-matched")
    expect(labels(page)).to_have_text(PAIRS)


def check_side_by_side_follows_the_receipt(browser, site):
    """The first example's stop band is a recurring stop, so the dot starts on Recurring stop before any script runs.
    A held Authorize.net response moves it to Held for review, and a receipt that matches no pair takes it away. The
    dot is drawn in ink on a checked or unchecked label, never red, and the labels' text never changes."""
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    page.goto(site)
    expect(marked(page)).to_have_text(["Recurring stop"])
    expect(labels(page)).to_have_text(PAIRS)
    expect(tab(page, "Recurring stop")).to_have_accessible_description("Matches your receipt")
    expect(page.get_by_text("Matches your receipt")).to_be_hidden()
    # The buttons need scripts, so they stay hidden until scripts run.
    expect(page.locator(".receipt .bridge")).to_be_hidden()
    expect(page.locator("#compare article > button").first).to_be_hidden()
    context.close()

    page, problems = visit(browser, site)
    follows(page, "Recurring stop")
    expect(tab(page, "Recurring stop")).not_to_be_checked()
    assert dot(page, "Recurring stop") == INK, dot(page, "Recurring stop")
    box(page).fill(json.dumps(HELD, indent=2))
    expect(heading(page)).to_have_text("Held for review")
    follows(page, "Held for review")
    # The first tab is the checked one, whose label is ink too.
    expect(tab(page, "Held for review")).to_be_checked()
    assert dot(page, "Held for review") == INK, dot(page, "Held for review")
    # A decline no pair shares, and text that is no response, leave no dot.
    example(page, "Stripe")
    expect(heading(page)).to_have_text("Do not honor")
    expect(marked(page)).to_have_count(0)
    example(page, "Nacha")
    follows(page, "Unauthorized ACH")
    # The dot after the last tab stays inside the page on a narrow phone.
    page.set_viewport_size({"width": 320, "height": 700})
    page.locator("#compare").scroll_into_view_if_needed()
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "The page scrolls sideways"
    box(page).fill('{"processorResponseCode": ')
    expect(page.locator(".inspector .receipt")).to_have_count(0)
    expect(marked(page)).to_have_count(0)
    for name in PAIRS:
        expect(tab(page, name)).not_to_have_attribute("aria-describedby", "outcome-matched")
    assert not problems, problems
    page.close()


def check_compare_button_keeps_the_url(browser, site):
    """Compare side by side checks the receipt's pair, brings Side by side into view and focuses the pair's tab,
    without a hash or a history entry. A receipt that matches no pair has no button, and neither does search's."""
    page, problems = visit(browser, site)
    url = page.url
    history = page.evaluate("history.length")
    bridge = page.locator(".inspector .receipt").get_by_role("button", name="Compare side by side")
    expect(bridge).to_have_text("Compare side by side ↓")
    expect(bridge).to_have_class(re.compile(r"\bbridge\b"))
    bridge.click()
    expect(tab(page, "Recurring stop")).to_be_checked()
    expect(tab(page, "Recurring stop")).to_be_focused()
    expect(page.locator("#compare-heading")).to_be_in_viewport()
    expect(page.locator("#compare .radio-panel:visible h3").first).to_contain_text("NMI")
    assert page.url == url and page.evaluate("history.length") == history, page.url

    box(page).fill(json.dumps(HELD))
    expect(heading(page)).to_have_text("Held for review")
    # By keyboard as well. WebKit does not focus a clicked button, so focus moves to it first.
    bridge.focus()
    page.keyboard.press("Enter")
    expect(tab(page, "Held for review")).to_be_checked()
    expect(tab(page, "Held for review")).to_be_focused()
    expect(page.locator("#compare .radio-panel:visible h3").first).to_contain_text("Authorize.net")
    assert page.url == url and page.evaluate("history.length") == history, page.url

    example(page, "Stripe")
    expect(heading(page)).to_have_text("Do not honor")
    expect(page.locator(".receipt .bridge")).to_have_count(0)

    # Search's own inspector has no Side by side to open.
    page.locator(".mast .search-trigger").click()
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="Paste response").click()
    box(dialog).fill(json.dumps({"processorResponseCode": "2001", "merchantAdviceCode": "21"}))
    box(dialog).press("ControlOrMeta+Enter")
    expect(dialog.locator(".receipt .outcome h3")).to_have_text("Insufficient funds")
    expect(dialog.locator(".receipt .bridge")).to_have_count(0)
    assert page.url == url, page.url
    assert not problems, problems
    page.close()


def check_load_in_inspector(browser, site):
    """Load in inspector reads a card's row in the homepage's inspector, as search's Inspect does: the box holds a
    response that reproduces it, or the code alone when none does. The inspector comes into view, the receipt takes
    focus, and the dot follows. The address and history stay as they were."""
    page, problems = visit(browser, site, 390, 844)
    url = page.url
    history = page.evaluate("history.length")
    compare = page.locator("#compare")
    head = page.locator(".inspector .inspector-head")
    # One button at the foot of each card, two to a pair, and the open pair's two show.
    expect(compare.locator("article > button")).to_have_count(8)
    expect(compare.get_by_role("button", name="Load in inspector")).to_have_count(2)
    load = compare.locator("article", has_text="PayPal").get_by_role("button", name="Load in inspector")
    expect(load).to_have_text("Load in inspector ↑")
    load.scroll_into_view_if_needed()
    expect(head).not_to_be_in_viewport()
    load.click()
    receipt = page.locator(".inspector .receipt")
    expect(heading(page)).to_have_text("Held for review")
    expect(box(page)).to_have_value("126")
    expect(page.locator(".inspector-status")).to_have_text("Loaded PayPal RESULT 126. Held for review")
    expect(receipt.locator(".ticket span")).to_have_text("Loaded · payflow-gateway / RESULT")
    expect(receipt).to_be_focused()
    expect(head).to_be_in_viewport()
    follows(page, "Held for review")
    assert page.url == url and page.evaluate("history.length") == history, page.url

    # A row a response reproduces puts that response in the box, read by its operation.
    compare.locator("label", has_text="Recurring stop").click()
    load = compare.locator("article", has_text="NMI").get_by_role("button", name="Load in inspector")
    load.scroll_into_view_if_needed()
    expect(head).not_to_be_in_viewport()
    load.click()
    expect(heading(page)).to_have_text("Payment stopped")
    expect(box(page)).to_have_value(json.dumps({"response_code": "262"}, indent=2))
    expect(page.get_by_role("combobox", name="Provider and operation")).to_have_value("nmi payment")
    expect(receipt).to_be_focused()
    expect(head).to_be_in_viewport()
    follows(page, "Recurring stop")
    assert page.url == url and page.evaluate("history.length") == history, page.url
    assert not problems, problems
    page.close()


CHECKS = (
    check_side_by_side_follows_the_receipt,
    check_compare_button_keeps_the_url,
    check_load_in_inspector,
)


def main():
    ThreadingHTTPServer.request_queue_size = 128
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        failed = []
        with sync_playwright() as driver:
            browser = launch(driver)
            for check in CHECKS:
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
