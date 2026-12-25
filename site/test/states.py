"""How the inspector reads, announces and shows a result: its status, scrolling, focus, loading and the layout that
keeps the outcome and its stops in view, in a browser against the built site."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from threading import Thread
import time

from playwright.sync_api import expect, sync_playwright

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from browser import BASE, ENGINE, launch, Pages, problem, started, XML_ERRORS  # noqa: E402

BRAINTREE = {"status": "processor_declined", "processorResponseCode": "2001", "merchantAdviceCode": "21"}
STOLEN = {"error": {"type": "card_error", "code": "card_declined", "decline_code": "stolen_card",
                    "advice_code": "confirm_card_data"}}
STRIPE = {"error": {"type": "card_error", "code": "card_declined", "decline_code": "insufficient_funds"}}
# Advice fields added in 0.74.0: a Stripe advice code that stops, Checkout.com codes that stop, and Stripe advice that
# does not. Stripe reads advice_code only for a card error whose code is card_declined.
ADVICE = {"object": "payment_intent", "last_payment_error": {
    "type": "card_error", "code": "card_declined", "decline_code": "insufficient_funds", "advice_code": "do_not_try_again"}}
CHECKOUT = {"response_code": "20051", "approved": False, "status": "Declined",
            "processing": {"recommendation_code": "03", "partner_merchant_advice_code": "21"}}
TRY_LATER = {"error": {**STRIPE["error"], "advice_code": "try_again_later"}}
VERSION_NOTE = "This advice requires decline 0.74.0 or later. Check the installed dataVersion."
# A whole Braintree webhook, 251 lines, with made-up personal details.
WEBHOOK = (Path(__file__).resolve().parent / "fixtures/braintree-webhook.json").read_text(encoding="utf-8")
# Firefox has no mobile mode. The phone checks there keep the phone's size.
PHONE = {"is_mobile": True, "has_touch": True} if ENGINE != "firefox" else {}
# Files the homepage needs only to read a response, which wait for idle time, focus or a paste. The receipt's JSON and
# Code tabs come with them.
HEAVY = re.compile(r"/(catalog\.json|assets/(engine|run|marks|tree|panels)-[\w-]{8}\.js)$")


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


def paste(scope, text, operation=None):
    """Replace the box's text and wait for the reading. An operation is chosen first, if given."""
    if operation is not None:
        menu(scope).select_option(operation)
    box(scope).fill(text)
    settled(scope)


def show(scope, tab):
    button = scope.get_by_role("tab", name=tab)
    button.click()
    expect(button).to_have_attribute("aria-selected", "true")


def phone(width):
    """A phone's settings for a narrow window."""
    return PHONE if width < 500 else {}


# A band paragraph's height in lines.
LINES = "node => Math.round(node.clientHeight / parseFloat(getComputedStyle(node).lineHeight))"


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
    expect(status).to_have_text("This JSON does not parse at line 1, column 27: expected a value, found a symbol.")
    expect(status).to_be_visible()
    colors["status"] = status.evaluate("node => getComputedStyle(node).color")
    menu(page).select_option("stripe error")
    box(page).fill(str({"error": {"decline_code": "lost_card", "code": "tok_private_test"}}))
    settled(page)
    notice = page.locator(".receipt .notice")
    expect(notice).to_have_text("1 field has no catalog entry for the value sent.")
    colors["notice"] = notice.evaluate("node => getComputedStyle(node).color")
    note = page.locator(".receipt .receipt-note")
    expect(note).to_have_text("Read leniently: single quotes.")
    colors["note"] = note.evaluate("node => getComputedStyle(node).color")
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
    # Focus loads the reading code. The catalog fails, as it does offline. The connection drops only once the page has
    # asked for nothing for 300 ms. In WebKit, when it dropped while the /inspect route's code was still loading, no
    # read worked after reconnecting, Try again included, until the page reloaded.
    asked = [time.monotonic()]
    page.on("request", lambda request: asked.append(time.monotonic()))
    box(page).focus()
    for _ in range(250):
        if time.monotonic() - asked[-1] > 0.3 and page.evaluate(
                "performance.getEntriesByType('resource').some((entry) => /assets\\/run-/.test(entry.name))"):
            break
        page.wait_for_timeout(20)
    context.set_offline(True)
    real_paste(page, json.dumps(STOLEN))
    expect(status).to_have_text("You are offline. The catalog loads when you reconnect.")
    expect(status).to_be_visible()
    expect(page.get_by_role("button", name="Try again")).to_be_visible()
    page.unroute("**/catalog.json")
    context.set_offline(False)
    try:
        expect(page.locator(".receipt .outcome :is(h2, h3)")).to_have_text("Lost or stolen")
    except AssertionError as error:
        raise AssertionError(f"Not read once back online. The status says {status.text_content()!r}") from error
    expect(box(page)).to_have_value(json.dumps(STOLEN))
    assert not problems, problems
    context.close()


def check_each_reading_file_can_fail_once(browser, site):
    """Whichever file the box loads fails once, Try again reads what was pasted once the file can load. WebKit keeps
    a module failed until the page reloads when a file it imports fails, so each file has to load before its importers."""
    def opened():
        page = browser.new_page()
        # No idle warm-up: the files load only for the box.
        page.add_init_script("window.requestIdleCallback = () => 0;")
        page.goto(site)
        started(page)
        return page

    page, files = opened(), []
    page.on("request", lambda request: files.append(request.url))
    real_paste(page, json.dumps(STOLEN))
    outcome = ".receipt .outcome :is(h2, h3)"
    expect(page.locator(outcome)).to_have_text("Lost or stolen")
    page.wait_for_load_state("networkidle")
    page.close()
    files = sorted({url for url in files if "/assets/" in url and url.endswith(".js")})
    assert any("/engine-" in url for url in files) and len(files) > 5, files

    stuck = []
    for url in files:
        page = opened()
        page.route(url, lambda route: route.abort())
        with page.expect_event("requestfailed", lambda request, url=url: request.url == url):
            real_paste(page, json.dumps(STOLEN))
        again = page.get_by_role("button", name="Try again")
        # A file reading can do without, such as the JSON tab's tree, leaves nothing to try again.
        expect(again.or_(page.locator(outcome).filter(has_text="Lost or stolen")).first).to_be_visible()
        page.unroute(url)
        if again.is_visible():
            again.click()
        try:
            expect(page.locator(outcome)).to_have_text("Lost or stolen", timeout=3000)
            expect(box(page)).to_have_value(json.dumps(STOLEN))
        except AssertionError:
            stuck.append(url.rsplit("/", 1)[-1])
        page.close()
    assert not stuck, f"Still not read after Try again, once these could load: {', '.join(stuck)}"


def check_tabs_can_fail_to_load(browser, site):
    """The JSON and Code tabs' file failing to load leaves the receipt as it is. The tab says so, and a press on it once
    the file loads again shows it."""
    page = browser.new_page()
    page.route("**/assets/panels-*.js", lambda route: route.abort())
    page.goto(site)
    started(page)
    box(page).fill(json.dumps(STOLEN))
    outcome = page.locator(".receipt .outcome").filter(has_text="Lost or stolen")
    expect(outcome).to_be_visible()
    code = page.get_by_role("tab", name="Code")
    panel = page.locator(".receipt-panel")
    code.click()
    expect(panel).to_have_text("This tab could not be loaded. Check your connection, then press it again.")
    expect(outcome).to_be_visible()
    page.unroute("**/assets/panels-*.js")
    code.click()
    expect(panel.locator("pre")).to_contain_text("stolen_card")
    page.close()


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


def check_first_stop_in_view(browser, site):
    """The first example's stop shows without scrolling, as on the published homepage at these sizes."""
    hidden = []
    for width, height in ((1440, 900), (390, 844)):
        page = browser.new_page(viewport={"width": width, "height": height}, **phone(width))
        problems = watch(page, site)
        page.goto(site)
        started(page)
        stop = page.locator(".receipt .alert")
        expect(stop).to_contain_text("STOP_RECURRING · 21")
        hidden += [f"{width}x{height}: {place}" for place in outside(page, "stop", stop)]
        assert not problems, problems
        page.close()
    assert not hidden, hidden


def check_verdict_and_stop_in_view(browser, site):
    """The outcome, then its first stop under it, both show without scrolling on a laptop and on a phone."""
    hidden = []
    for width, height in ((1440, 900), (390, 844)):
        page = browser.new_page(viewport={"width": width, "height": height}, **phone(width))
        problems = watch(page, site)
        page.goto(site)
        started(page)
        heading, stop = page.locator(".receipt .outcome :is(h2, h3)"), page.locator(".receipt .alert").first
        expect(heading).to_have_text("Insufficient funds")
        expect(stop).to_contain_text("STOP_RECURRING · 21")
        places = outside(page, "outcome", heading) + outside(page, "stop", stop)
        hidden += [f"{width}x{height}: {place}" for place in places]
        top, bottom = heading.bounding_box(), stop.bounding_box()
        if top["y"] + top["height"] > bottom["y"]:
            hidden.append(f"{width}x{height}: the outcome ends at {top['y'] + top['height']:.0f}px, under the stop at "
                          f"{bottom['y']:.0f}px")
        assert not problems, problems
        page.close()
    assert not hidden, hidden


def check_advice_names_its_version(browser, site):
    """Advice fields added in 0.74.0 say so in the result, as their provider pages do and the published debugger did."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    receipt = page.locator(".receipt")
    paste(page, json.dumps(BRAINTREE))
    expect(receipt.locator(".alert b")).to_have_text(["STOP_RECURRING · 21"])
    expect(receipt).not_to_contain_text("0.74.0")
    unnoted = []
    for response, stops in ((ADVICE, ["STOP · do_not_try_again"]), (CHECKOUT, ["STOP · 03", "STOP · 21"])):
        paste(page, json.dumps(response))
        expect(receipt.locator(".alert b")).to_have_text(stops)
        if "This advice requires decline 0.74.0 or later" not in receipt.inner_text():
            unnoted.append(page.locator(".matched").inner_text())
    assert not unnoted, f"No 0.74.0 note for: {unnoted}"
    # Advice that is no stop says so under its own signal, once.
    paste(page, json.dumps(TRY_LATER))
    expect(receipt.locator(".alert")).to_have_count(0)
    signal = receipt.locator(".signal").filter(has_text="try_again_later")
    expect(signal.locator("p.signal-version")).to_have_text(VERSION_NOTE)
    assert receipt.inner_text().count("0.74.0") == 1, receipt.inner_text()
    assert not problems, problems
    page.close()


def check_box_fits_short_pastes(browser, site):
    """The box grows with a short paste, so all of it shows, and stops growing at ten lines, then scrolls."""
    def lines(count):
        return "{\n" + ",\n".join(f'  "field{i}": "{i}"' for i in range(count - 2)) + "\n}"

    sizes = {}
    for width, height in ((1440, 900), (390, 844)):
        page = browser.new_page(viewport={"width": width, "height": height}, **phone(width))
        problems = watch(page, site)
        page.goto(site)
        started(page)
        for name, text in (("10 lines", lines(10)), ("11 lines", lines(11)), ("the webhook", WEBHOOK)):
            real_paste(page, text)
            expect(box(page)).to_have_value(text)
            settled(page)
            sizes[width, name] = box(page).evaluate(
                "node => ({scroll: node.scrollHeight, client: node.clientHeight, "
                "height: node.getBoundingClientRect().height})")
        assert not problems, problems
        page.close()
    assert sizes[1440, "10 lines"]["scroll"] <= sizes[1440, "10 lines"]["client"] + 1, sizes
    assert sizes[1440, "11 lines"]["scroll"] > sizes[1440, "11 lines"]["client"] + 1, sizes
    assert not [key for key, size in sizes.items() if size["height"] > 263], sizes


def check_stop_band_on_every_tab(browser, site):
    """The outcome and each stop's label show on every tab of the receipt. The stop's advice shows on Summary."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    receipt = page.locator(".receipt")
    for tab in ("Summary", "JSON", "Code"):
        show(page, tab)
        expect(receipt.locator(".outcome :is(h2, h3)")).to_be_visible()
        expect(receipt.locator(".alert b")).to_be_visible()
    for tab in ("Summary", "JSON", "Code"):
        show(page, tab)
        advice = receipt.locator(".alert .band-text")
        if tab == "Summary":
            expect(advice).to_be_visible()
        else:
            expect(advice).to_be_hidden()
    assert not problems, problems
    page.close()


def check_band_more(browser, site):
    """On a phone a band shows three lines of its advice, and "more" shows the rest. The page holds all of it."""
    page = browser.new_page(viewport={"width": 390, "height": 844}, **PHONE)
    problems = watch(page, site)
    page.goto(site)
    started(page)
    show(page, "JSON")
    page.get_by_role("radio", name="Raw").check()
    result = json.loads(page.locator(".receipt-panel pre code").inner_text())
    show(page, "Summary")
    advice = next(signal["result"]["processorText"] for signal in result["report"]["signals"]
                  if signal["field"] == "merchantAdviceCode")
    text = page.locator(".receipt .alert .band-text")
    expect(text).to_have_text(advice)
    more = page.locator(".receipt .alert .band-more")
    expect(more).to_have_text("more")
    expect(more).to_have_attribute("aria-expanded", "false")
    assert text.evaluate(LINES) == 3, text.evaluate(LINES)
    more.click()
    expect(more).to_have_attribute("aria-expanded", "true")
    assert text.evaluate("node => node.scrollHeight <= node.clientHeight + 1"), text.evaluate(LINES)
    assert text.evaluate(LINES) > 3, text.evaluate(LINES)
    expect(text).to_have_text(advice)
    assert not problems, problems
    page.close()


def check_band_unclamped_without_scripts(browser, site):
    """Without scripts nothing could show the rest of a band's advice, so all of it shows."""
    context = browser.new_context(java_script_enabled=False, viewport={"width": 390, "height": 844}, **PHONE)
    page = context.new_page()
    page.goto(site)
    text = page.locator(".receipt .alert .band-text")
    expect(text).to_be_visible()
    assert text.evaluate("node => node.clientHeight === node.scrollHeight"), text.evaluate(LINES)
    expect(page.locator(".band-more")).to_have_count(0)
    context.close()


def check_selected_example_contrast(browser, site):
    """The chosen example is underlined in mint, and red marks no control: not an example, tab or label."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    examples = page.get_by_role("group", name="Examples").get_by_role("button")
    pressed = page.get_by_role("group", name="Examples").locator("[aria-pressed='true']")
    expect(pressed).to_have_text("Braintree")
    expect(pressed).to_have_css("text-decoration-color", "rgb(197, 242, 211)")
    styles = "node => ['color', 'border-top-color', 'border-right-color', 'border-bottom-color', 'border-left-color']" \
        ".map((name) => getComputedStyle(node).getPropertyValue(name))"
    colors = {}

    def look(name, control):
        page.mouse.move(0, 0)
        colors[name] = control.evaluate(styles)
        control.hover()
        colors[f"{name}, hovered"] = control.evaluate(styles)

    for i in range(examples.count()):
        look(f"example {examples.nth(i).inner_text()}", examples.nth(i))
    look("selected tab", page.locator(".receipt-tabs [aria-selected='true']"))
    show(page, "Code")
    look("pressed language", page.locator(".receipt-languages [aria-pressed='true']"))
    show(page, "Summary")
    look("checked Side by side label", page.locator("#compare .radio-tabs > input:checked + label"))
    look("checked Install label", page.locator("#install .radio-tabs > input:checked + label"))
    reds = {name: values for name, values in colors.items() if any(red(value) for value in values)}
    assert not reds, reds
    assert not problems, problems
    page.close()


def check_band_wording_by_kind(browser, site):
    """A band says what it does. Only a stop that is not the primary outcome names the code it adds a stop to."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    bands = page.locator(".receipt .alert")
    expect(bands.locator("b")).to_have_text(["STOP_RECURRING · 21"])
    expect(bands.locator(".band-adds")).to_have_text(["adds to 2001"])
    lost = {**BRAINTREE, "processorResponseCode": "2012", "processorResponseType": "hard_declined"}
    paste(page, json.dumps(lost), "braintree transaction")
    expect(bands.locator("b")).to_have_text(["STOP · 2012", "STOP · hard_declined", "STOP_RECURRING · 21"])
    expect(bands.nth(0).locator(".band-adds")).to_have_count(0)
    expect(bands.locator(".band-adds")).to_have_text(["adds to 2012", "adds to 2012"])
    for operation, response, label in (
            ("dwolla event", {"topic": "customer_suspended"}, "PAUSE_CUSTOMER_TRANSFERS · customer_suspended"),
            ("square error", {"errors": [{"code": "CARD_DECLINED"}, {"code": "CARD_EXPIRED"}]},
             "RETIRE CARD · CARD_EXPIRED · Item 2")):
        paste(page, json.dumps(response), operation)
        expect(bands.locator("b")).to_have_text([label])
        expect(bands.locator(".band-adds")).to_have_count(0)
    assert not problems, problems
    page.close()


def check_auto_detected_pill(browser, site):
    """A response whose operation the library detected says so beside the menu, whose value stays on Detect. New
    text, a chosen operation, Clear and a read that detects nothing each take it away."""
    page = browser.new_page(viewport={"width": 1280, "height": 900})
    page.goto(site)
    started(page)
    pill = page.locator(".inspector-head .auto-pill")
    detect = menu(page).locator("option[value='']")
    expect(detect).to_have_text("Detect the provider")
    expect(pill).to_have_count(0)

    box(page).fill(json.dumps(STRIPE, indent=2))
    settled(page)
    expect(pill).to_have_text("Auto-detected")
    expect(detect).to_have_text("Detected: Stripe / error")
    expect(menu(page)).to_have_value("")
    assert menu(page).get_attribute("aria-describedby") == pill.get_attribute("id"), pill.get_attribute("id")
    # New text takes it away at once, until it is read.
    box(page).press("End")
    page.keyboard.type(" ")
    expect(pill).to_have_count(0)
    expect(detect).to_have_text("Detect the provider")
    settled(page)
    expect(pill).to_have_text("Auto-detected")

    # A chosen operation has no pill, and Clear keeps the choice without one.
    menu(page).select_option("stripe error")
    settled(page)
    expect(pill).to_have_count(0)
    expect(detect).to_have_text("Detect the provider")
    page.get_by_role("button", name="Clear").click()
    expect(menu(page)).to_have_value("stripe error")
    expect(pill).to_have_count(0)

    menu(page).select_option("")
    box(page).fill(json.dumps(STRIPE))
    settled(page)
    expect(pill).to_be_visible()
    page.get_by_role("button", name="Clear").click()
    expect(pill).to_have_count(0)
    expect(detect).to_have_text("Detect the provider")
    expect(menu(page)).to_have_value("")

    # A read that detects nothing.
    box(page).fill(json.dumps(STRIPE))
    settled(page)
    expect(pill).to_be_visible()
    box(page).fill(json.dumps({"unread": {"note": "nothing here"}}))
    settled(page)
    expect(page.locator(".inspector-status")).to_have_text(
        "No catalog match. Choose the provider and operation, or check the response.")
    expect(pill).to_have_count(0)
    expect(detect).to_have_text("Detect the provider")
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
                          check_tabs_can_fail_to_load, check_each_reading_file_can_fail_once, check_first_load_stays_light, check_empty_inspect_says_what_to_do,
                          check_try_again_resends_what_failed, check_first_stop_in_view, check_verdict_and_stop_in_view,
                          check_advice_names_its_version, check_box_fits_short_pastes, check_stop_band_on_every_tab,
                          check_band_more, check_band_unclamped_without_scripts, check_selected_example_contrast,
                          check_band_wording_by_kind, check_auto_detected_pill):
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
