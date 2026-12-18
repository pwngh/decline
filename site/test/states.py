"""How the inspector reads, announces and shows a result: its status, scrolling, focus and loading, in a browser
against the built site."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from browser import BASE, ENGINE, launch, Pages, problem, started, XML_ERRORS  # noqa: E402

BRAINTREE = {"status": "processor_declined", "processorResponseCode": "2001", "merchantAdviceCode": "21"}
STOLEN = {"error": {"type": "card_error", "code": "card_declined", "decline_code": "stolen_card",
                    "advice_code": "confirm_card_data"}}
STRIPE = {"error": {"type": "card_error", "code": "card_declined", "decline_code": "insufficient_funds"}}
# A whole Braintree webhook, 251 lines, with made-up personal details.
WEBHOOK = (Path(__file__).resolve().parent / "fixtures/braintree-webhook.json").read_text(encoding="utf-8")
# Firefox has no mobile mode. The phone checks there keep the phone's size.
PHONE = {"is_mobile": True, "has_touch": True} if ENGINE != "firefox" else {}
# Files the homepage needs only to read a response, which wait for idle time, focus or a paste.
HEAVY = re.compile(r"/(catalog\.json|assets/(engine|run|marks|tree)-[\w-]{8}\.js)$")


def watch(page, site, *expected):
    """Collect console errors and warnings, page errors and requests to other servers, except expected messages."""
    problems = []
    page.on("console", lambda message: problems.append(message.text) if problem(message)
            and not any(text in message.text for text in (*expected, *XML_ERRORS)) else None)
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("request", lambda request: None if request.url.startswith((site, "data:"))
            else problems.append(request.url))
    return problems


def box(scope):
    return scope.get_by_role("textbox", name="Response, field or code")


def menu(scope):
    return scope.get_by_role("combobox", name="Provider and operation")


def settled(scope):
    expect(scope.locator(".inspector-output")).to_have_attribute("aria-busy", "false")


def real_paste(page, text):
    """Paste into the box as the browser does: a paste event, then an input event that says it was a paste."""
    box(page).focus()
    page.evaluate("""text => {
        const box = document.activeElement;
        box.select();
        const data = new DataTransfer();
        data.setData("text/plain", text);
        const event = new ClipboardEvent("paste", {clipboardData: data, bubbles: true, cancelable: true});
        if (box.dispatchEvent(event)) box.setRangeText(text, 0, box.value.length, "end");
        box.dispatchEvent(new InputEvent("input", {bubbles: true, inputType: "insertFromPaste"}));
    }""", text)


def still(page):
    """Wait until nothing scrolls: the page and every scrolled element keep their place for 200 ms."""
    places = None
    for _ in range(50):
        now = page.evaluate("[scrollY, ...[...document.querySelectorAll('*')].map((node) => node.scrollTop)]")
        if now == places:
            return
        places = now
        page.wait_for_timeout(200)
    raise AssertionError("The page kept scrolling")


def outside(page, name, locator):
    """Where the element is, if any of it is outside the window."""
    place = locator.bounding_box()
    height = page.viewport_size["height"]
    if place["y"] < 0 or place["y"] + place["height"] > height:
        return [f"the {name} spans {place['y']:.0f} to {place['y'] + place['height']:.0f}px of {height}px"]
    return []


def first_block(scope):
    """What the output shows first: a receipt's outcome and first stop, or the opening line of a list."""
    receipt = scope.locator(".receipt")
    if receipt.count():
        stops = receipt.locator(".alert")
        return [("outcome", receipt.locator(".outcome :is(h2, h3)"))] + ([("stop", stops.first)] if stops.count() else [])
    return [("list", scope.locator(".matches > p"))]


def red(color):
    """Whether a computed color is red: its red channel well above the other two."""
    r, g, b = (int(part) for part in re.findall(r"\d+", color)[:3])
    return r - max(g, b) > 60


def check_result_comes_into_view(browser, site):
    """On a phone, reading a response shows its outcome and first stop, in search as on the homepage."""
    def out_of_view(page, scope, where):
        heading, stop = scope.locator(".receipt .outcome :is(h2, h3)"), scope.locator(".receipt .alert").first
        expect(heading).to_have_text("Insufficient funds")
        expect(stop).to_contain_text("STOP_RECURRING · 21")
        still(page)
        return [f"{where}: {place}" for place in outside(page, "outcome", heading) + outside(page, "stop", stop)]

    hidden = []
    # The published paste view kept the stop and its status in view at this size.
    page = browser.new_page(viewport={"width": 360, "height": 640})
    problems = watch(page, site)
    page.goto(site)
    started(page)
    page.keyboard.press("/")
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="Paste response").click()
    menu(dialog).select_option("braintree transaction")
    box(dialog).fill(json.dumps(BRAINTREE))
    box(dialog).press("ControlOrMeta+Enter")
    hidden += out_of_view(page, dialog, "search at 360x640")
    # The shortcut is pressed while editing, so focus stays in the box.
    expect(box(dialog)).to_be_focused()
    assert page.evaluate("scrollY") == 0, "The page under the dialog scrolled"
    assert not problems, problems
    page.close()

    # The published debugger moved focus to the result, which scrolls it into view.
    page = browser.new_page(viewport={"width": 390, "height": 844}, **PHONE)
    problems = watch(page, site)
    page.goto(site)
    started(page)
    box(page).fill(json.dumps(BRAINTREE))
    page.get_by_role("button", name="Inspect", exact=True).click()
    settled(page)
    hidden += out_of_view(page, page, "homepage at 390x844")
    expect(page.locator(".receipt")).to_be_focused()
    assert not problems, problems
    page.close()
    assert not hidden, hidden


def check_status_not_red(browser, site):
    """Red marks stops only. The status and the receipt's notes are in the text's own colors."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    status = page.locator(".inspector-status")
    colors = {}
    box(page).fill('{"processorResponseCode": }')
    settled(page)
    expect(status).to_have_text("This JSON does not parse.")
    expect(status).to_be_visible()
    colors["status"] = status.evaluate("node => getComputedStyle(node).color")
    menu(page).select_option("stripe error")
    box(page).fill(json.dumps({"error": {"decline_code": "lost_card", "code": "tok_private_test"}}))
    settled(page)
    notice = page.locator(".receipt .notice")
    expect(notice).to_have_text("1 field has no catalog entry for the value sent.")
    colors["notice"] = notice.evaluate("node => getComputedStyle(node).color")
    colors["quiet status"] = status.evaluate("node => getComputedStyle(node).color")
    assert not [name for name, color in colors.items() if red(color)], colors
    assert not problems, problems
    page.close()


def check_examples_announce_their_outcome(browser, site):
    """Choosing an example says what it shows, as a pasted response does, without repeating it on the page."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    status = page.locator(".inspector-status")
    expect(status).to_have_text("")
    page.get_by_role("group", name="Examples").get_by_role("button", name="Authorize.net").click()
    expect(status).to_have_text("Example: Held for review")
    expect(page.locator(".receipt .ticket span")).to_have_text("Example")
    # The receipt below says the same, so the status is read out but not shown.
    assert status.evaluate("node => node.getBoundingClientRect().width") <= 1
    assert not problems, problems
    page.close()


def check_reveal_only_when_out_of_view(browser, site):
    """Inspect leaves the page where it is when the outcome shows already, and scrolls to it when it does not."""
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    problems = watch(page, site)
    page.goto(site)
    started(page)
    page.get_by_role("button", name="Inspect", exact=True).click()
    settled(page)
    expect(page.locator(".receipt .ticket span")).to_have_text("transaction")
    still(page)
    assert page.evaluate("scrollY") == 0, page.evaluate("scrollY")
    assert not problems, problems
    page.close()

    page = browser.new_page(viewport={"width": 1440, "height": 600})
    problems = watch(page, site)
    page.goto(site)
    started(page)
    page.get_by_role("button", name="Inspect", exact=True).click()
    settled(page)
    expect(page.locator(".receipt .ticket span")).to_have_text("transaction")
    still(page)
    hidden = outside(page, "outcome", page.locator(".receipt .outcome :is(h2, h3)"))
    assert not hidden, hidden
    assert not problems, problems
    page.close()


def check_paste_reveals_on_phones(browser, site):
    """A long response pasted on a phone pushes the result down, so the result comes into view once it is read."""
    hidden = []
    for width, height in ((390, 844), (360, 640)):
        page = browser.new_page(viewport={"width": width, "height": height}, **PHONE)
        problems = watch(page, site)
        page.goto(site)
        started(page)
        real_paste(page, WEBHOOK)
        expect(box(page)).to_have_value(WEBHOOK)
        settled(page)
        expect(page.locator(".receipt, .matches")).to_have_count(1)
        still(page)
        for name, locator in first_block(page):
            hidden += [f"{width}x{height}: {place}" for place in outside(page, name, locator)]
        assert not problems, problems
        page.close()
    assert not hidden, hidden


def check_typing_never_scrolls(browser, site):
    """Typing reads the text without moving the page, wherever the result lands."""
    page = browser.new_page(viewport={"width": 390, "height": 844}, **PHONE)
    problems = watch(page, site)
    page.goto(site)
    started(page)
    box(page).fill("")
    settled(page)
    before = page.evaluate("scrollY")
    box(page).press_sequentially("2001", delay=120)
    settled(page)
    expect(page.locator(".matches li")).to_have_count(3)
    still(page)
    assert page.evaluate("scrollY") == before, (before, page.evaluate("scrollY"))
    expect(box(page)).to_be_focused()
    assert not problems, problems
    page.close()


def check_operation_change_while_reading(browser, site):
    """An operation chosen while a paste waits for the catalog replaces that read: only its own result shows."""
    page = browser.new_page()
    problems = watch(page, site)
    held = []
    page.route("**/catalog.json", held.append)
    page.goto(site)
    started(page)
    real_paste(page, json.dumps(STOLEN))
    menu(page).select_option("stripe error")
    for _ in range(250):
        if held:
            break
        page.wait_for_timeout(20)
    for route in held:
        route.continue_()
    settled(page)
    scope = page.locator(".receipt .ticket span")
    expect(scope).to_have_text("error")
    expect(page.locator(".inspector-status")).to_have_text("Lost or stolen · Retire card stolen_card")
    expect(menu(page)).to_have_value("stripe error")
    # The choice was made to read this response, so its result comes into view.
    still(page)
    hidden = outside(page, "outcome", page.locator(".receipt .outcome :is(h2, h3)"))
    assert not hidden, hidden
    assert not problems, problems
    page.close()


def check_offline_retries_on_reconnect(browser, site):
    """A response pasted offline before the catalog loaded says so, and is read once the connection is back."""
    context = browser.new_context()
    page = context.new_page()
    problems = watch(page, site, "Failed to load resource", "catalog.json")
    # No idle warm-up: the catalog loads only for the box.
    page.add_init_script("window.requestIdleCallback = () => 0;")
    page.route("**/catalog.json", lambda route: route.abort())
    page.goto(site)
    started(page)
    status = page.locator(".inspector-status")
    # Focus loads the reading code. The catalog fails, as it does offline.
    box(page).focus()
    for _ in range(250):
        if page.evaluate("performance.getEntriesByType('resource').some((entry) => /assets\\/run-/.test(entry.name))"):
            break
        page.wait_for_timeout(20)
    context.set_offline(True)
    real_paste(page, json.dumps(STOLEN))
    expect(status).to_have_text("You are offline. The catalog loads when you reconnect.")
    expect(status).to_be_visible()
    expect(page.get_by_role("button", name="Try again")).to_be_visible()
    page.unroute("**/catalog.json")
    context.set_offline(False)
    expect(page.locator(".receipt .outcome :is(h2, h3)")).to_have_text("Lost or stolen")
    expect(box(page)).to_have_value(json.dumps(STOLEN))
    assert not problems, problems
    context.close()


def check_first_load_stays_light(browser, site):
    """The homepage loads the catalog and the reading code only when idle, or when the box is used."""
    page = browser.new_page()
    problems = watch(page, site)
    page.add_init_script("window.requestIdleCallback = () => 0;")
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    page.goto(site)
    started(page)
    page.wait_for_timeout(2000)
    assert not [url for url in requests if HEAVY.search(url)], [url for url in requests if HEAVY.search(url)]
    with page.expect_request(re.compile(r"/catalog\.json$")), page.expect_request(re.compile(r"/assets/run-[\w-]{8}\.js$")):
        box(page).focus()
    assert not problems, problems
    page.close()


def check_empty_inspect_says_what_to_do(browser, site):
    """Inspect with nothing in the box says what to put there."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    page.get_by_role("button", name="Clear").click()
    expect(box(page)).to_have_value("")
    page.get_by_role("button", name="Inspect", exact=True).click()
    status = page.locator(".inspector-status")
    expect(status).to_have_text("Paste a response or type a code.")
    expect(status).to_be_visible()
    expect(page.locator(".receipt")).to_have_count(0)
    assert not problems, problems
    page.close()


def check_try_again_resends_what_failed(browser, site):
    """Text typed before the page's scripts ran, read while the catalog fails, is read again by Try again."""
    page = browser.new_page()
    problems = watch(page, site, "503", "Failed to load resource")
    held = []
    page.route("**/assets/entry.client-*.js", held.append)
    page.route("**/catalog.json", lambda route: route.fulfill(status=503), times=1)
    page.goto(site, wait_until="commit")
    text = json.dumps(STRIPE)
    box(page).fill(text)
    for _ in range(250):
        if held:
            break
        page.wait_for_timeout(20)
    for route in held:
        route.continue_()
    started(page)
    status = page.locator(".inspector-status")
    expect(status).to_have_text("The catalog could not be loaded. Check your connection and try again.")
    page.get_by_role("button", name="Try again").click()
    expect(page.locator(".receipt .outcome :is(h2, h3)")).to_have_text("Insufficient funds")
    expect(page.locator(".receipt .ticket span")).to_have_text("Detected · error")
    expect(box(page)).to_have_value(text)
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
            for check in (check_result_comes_into_view, check_status_not_red, check_examples_announce_their_outcome,
                          check_reveal_only_when_out_of_view, check_paste_reveals_on_phones, check_typing_never_scrolls,
                          check_operation_change_while_reading, check_offline_retries_on_reconnect,
                          check_first_load_stays_light, check_empty_inspect_says_what_to_do,
                          check_try_again_resends_what_failed):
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
