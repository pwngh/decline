"""Where a receipt's decision came from: the chips naming each field read, the Why panels under each band and the
next step, and the box marking each value, both ways. In a browser against the built site."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from browser import BASE, launch, Pages, problem, started, XML_ERRORS  # noqa: E402

BRAINTREE = {"status": "processor_declined", "processorResponseCode": "2001", "merchantAdviceCode": "21"}
# The value is no catalog code, and could be a private token. The receipt names its field, never the value.
PRIVATE = {"error": {"code": "tok_private_test", "decline_code": "lost_card"}}
MINT = "rgb(197, 242, 211)"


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


def settled(scope):
    expect(scope.locator(".inspector-output")).to_have_attribute("aria-busy", "false")


def paste(scope, text, operation=None):
    """Replace the box's text and wait for the reading. An operation is chosen first, if given."""
    if operation is not None:
        scope.get_by_role("combobox", name="Provider and operation").select_option(operation)
    box(scope).fill(text)
    settled(scope)


def real_paste(page, text):
    """Paste into the box as the browser does: a paste event, the text with the caret and the view at its end, then
    an input event that says it was a paste."""
    box(page).focus()
    page.evaluate("""text => {
        const box = document.activeElement;
        box.select();
        const data = new DataTransfer();
        data.setData("text/plain", text);
        const event = new ClipboardEvent("paste", {clipboardData: data, bubbles: true, cancelable: true});
        if (box.dispatchEvent(event)) box.setRangeText(text, 0, box.value.length, "end");
        box.scrollTop = box.scrollHeight;
        box.dispatchEvent(new InputEvent("input", {bubbles: true, inputType: "insertFromPaste"}));
    }""", text)


def homepage(browser, site, width=1440, height=900):
    page = browser.new_page(viewport={"width": width, "height": height})
    problems = watch(page, site)
    page.goto(site)
    started(page)
    return page, problems


def selected(page):
    return box(page).evaluate("node => node.value.slice(node.selectionStart, node.selectionEnd)")


def chips(scope):
    return scope.locator(".receipt-fields .chip")


def marks(page):
    """The box marks the values once its line numbers have loaded."""
    expect(page.locator(".editor-mark").first).to_be_attached()
    return page.locator(".editor-mark")


def check_band_why(browser, site):
    """A band's Why panel says where its code was read, the catalog rule and row behind it, and how it adds to the
    outcome. Show in response selects the code in the box."""
    page, problems = homepage(browser, site)
    receipt = page.locator(".receipt")
    band = receipt.locator(".alert").first
    summary = band.locator("details.band-why > summary")
    expect(summary.locator("b")).to_have_text("STOP_RECURRING · 21")
    summary.focus()
    page.keyboard.press("Enter")
    why = band.locator(".why")
    expect(why).to_be_visible()
    expect(why).to_contain_text("$.merchantAdviceCode → 21 · line 3")
    expect(why).to_contain_text("Braintree node / merchantAdviceCode 21 → payment_stopped · stop_recurring")
    expect(why).to_contain_text("merchantAdviceCode 21 adds this stop. The outcome comes from processorResponseCode 2001.")
    row = why.get_by_role("link", name="Braintree row")
    expect(row).to_have_attribute("href", re.compile(r"/providers/braintree/#code:braintree:node:merchantAdviceCode:21$"))
    for words in ("applies before", "overrides"):
        assert words not in receipt.inner_text() and words not in receipt.text_content(), words
    why.get_by_role("button", name="Show in response").click()
    expect(box(page)).to_be_focused()
    assert selected(page) == "21", selected(page)
    # Enter closes the panel again.
    summary.focus()
    page.keyboard.press("Enter")
    expect(why).to_be_hidden()
    # The next step has its own Why, for the field the outcome comes from.
    step = receipt.locator(".next details.next-why > summary")
    expect(step).to_have_text("Next step")
    step.click()
    expect(receipt.locator(".next .why")).to_contain_text("$.processorResponseCode → 2001 · line 2")
    # With no primary outcome, a stop still says what it does.
    paste(page, json.dumps({"processorResponseCode": "PRIVATE", "merchantAdviceCode": "21"}, indent=2), "braintree transaction")
    expect(receipt.locator(".outcome :is(h2, h3)")).to_have_text("Outcome unresolved")
    band.locator("details.band-why > summary").click()
    expect(band.locator(".why")).to_contain_text("merchantAdviceCode 21 adds this stop. No field gives the outcome.")
    assert not problems, problems
    page.close()


def check_chip_goes_to_source(browser, site):
    """Each field read is a chip. Enter on one selects its value in the box, and Esc comes back to the chip. A value
    the catalog does not know is named by its field and line, never shown."""
    page, problems = homepage(browser, site)
    toolbar = page.get_by_role("toolbar", name="Fields read")
    expect(toolbar.get_by_role("button")).to_have_text(["$.processorResponseCode → 2001 · L2", "$.merchantAdviceCode → 21 · L3"])
    chip = toolbar.get_by_role("button").nth(1)
    expect(chip).to_have_accessible_name("merchantAdviceCode 21, line 3, adds a stop. Show in response")
    toolbar.get_by_role("button").first.focus()
    page.keyboard.press("ArrowRight")
    expect(chip).to_be_focused()
    page.keyboard.press("Enter")
    expect(box(page)).to_be_focused()
    assert selected(page) == "21", selected(page)
    page.keyboard.press("Escape")
    expect(chip).to_be_focused()

    paste(page, json.dumps(PRIVATE, indent=2), "stripe error")
    fields = page.locator(".receipt-fields")
    expect(chips(page)).to_have_text(["error.code · not in the catalog · L3", "$.error.decline_code → lost_card · L4"])
    for text in (fields.inner_text(), fields.text_content(), page.locator(".inspector-output").inner_text()):
        assert "tok_private_test" not in text, text
    assert not problems, problems
    page.close()


def check_hover_highlights_both_ways(browser, site):
    """With a mouse, a chip over its field marks the value in the box, and the value in the box marks its chip."""
    page, problems = homepage(browser, site)
    # The last pointer events the page saw, with their pointer type, to report with a failure.
    page.evaluate("""() => {
        window.pointers = [];
        for (const type of ["pointerover", "pointerleave", "pointermove"])
            document.addEventListener(type, ({pointerType, target, clientX, clientY}) => {
                window.pointers = [...window.pointers.slice(-11), [type, pointerType, target.className, clientX, clientY]];
            }, true);
    }""")
    step = "paste"
    try:
        paste(page, json.dumps(BRAINTREE, indent=2), "braintree transaction")
        expect(marks(page)).to_have_count(3)
        step = "chip hovered"
        chip = chips(page).filter(has_text="merchantAdviceCode")
        chip.hover()
        expect(chip).to_have_class(re.compile(r"\bis-active\b"))
        active = page.locator(".editor-mark.is-active")
        expect(active).to_have_count(1)
        line = page.locator(".editor-line").nth(3)
        expect(line.locator(".editor-mark")).to_have_class(re.compile(r"\bis-active\b"))
        step = "mouse away from the chip"
        page.mouse.move(5, 5)
        expect(page.locator(".is-active")).to_have_count(0)
        step = "value in the box hovered"
        # The value's place in the box, from the mark the box draws under it.
        place = line.locator(".editor-mark").bounding_box()
        page.mouse.move(place["x"] + place["width"] / 2, place["y"] + place["height"] / 2)
        expect(chip).to_have_class(re.compile(r"\bis-active\b"))
        expect(page.locator(".receipt-fields .chip.is-active")).to_have_count(1)
        step = "mouse away from the box"
        page.mouse.move(5, 5)
        expect(page.locator(".is-active")).to_have_count(0)
    except AssertionError as error:
        seen = page.evaluate("() => [window.pointers, document.querySelector('.editor-mirror')?.className]")
        raise AssertionError(f"{step}: {error} {seen}") from None
    assert not problems, problems
    page.close()


def check_box_scrolls_to_the_first_match(browser, site):
    """After a paste is read, the box shows the first line a decision came from, wherever the caret is."""
    before = {f"note{i:03}": f"line {i}" for i in range(1, 58)}
    after = {f"note{i:03}": f"line {i}" for i in range(58, 118)}
    text = json.dumps({"transaction": {**before, "status": "processor_declined", "processorResponseCode": "2001", **after}},
                      indent=2)
    lines = text.split("\n")
    assert lines[59].strip().startswith('"status"') and len(lines) == 123, (lines[59], len(lines))
    page, problems = homepage(browser, site)
    real_paste(page, text)
    settled(page)
    expect(page.locator(".receipt .ticket span")).to_have_text("Detected · transaction")
    page.wait_for_timeout(300)
    shown = box(page).evaluate("""node => {
        const style = getComputedStyle(node), height = parseFloat(style.lineHeight);
        const mirror = node.parentElement.querySelector(".editor-mirror");
        const top = mirror ? mirror.children[59].offsetTop : 59 * height + parseFloat(style.paddingTop);
        return [top - node.scrollTop, node.clientHeight - height];
    }""")
    assert 0 <= shown[0] <= shown[1], shown
    # The caret stays where the paste left it.
    assert box(page).evaluate("node => node.selectionStart === node.value.length")
    assert not problems, problems
    page.close()


def check_edited_since_this_read(browser, site):
    """While the box holds text other than the text a receipt read, the receipt says so, until it is read again."""
    page, problems = homepage(browser, site)
    paste(page, json.dumps(BRAINTREE, indent=2), "braintree transaction")
    edited = page.locator(".receipt-fields .edited")
    expect(edited).to_have_count(0)
    box(page).press("End")
    page.keyboard.type(" ")
    expect(edited).to_have_text("Edited since this read")
    settled(page)
    expect(edited).to_have_count(0)
    assert not problems, problems
    page.close()


def check_marks_are_solid(browser, site):
    """The box underlines each value read in solid mint, and a stop's value twice, with no transparency."""
    page, problems = homepage(browser, site)
    paste(page, json.dumps(BRAINTREE, indent=2), "braintree transaction")
    expect(marks(page)).to_have_count(3)
    styles = marks(page).evaluate_all("""marks => marks.map((mark) => {
        const style = getComputedStyle(mark);
        return [mark.className, style.borderBottomStyle, style.borderBottomColor, style.borderBottomWidth];
    })""")
    for name, style, color, _ in styles:
        assert style in ("solid", "double") and color == MINT, (name, style, color)
    assert [style for name, style, _, _ in styles if "is-stop" in name] == ["double"], styles
    assert not problems, problems
    page.close()


CHECKS = (check_band_why, check_chip_goes_to_source, check_hover_highlights_both_ways, check_box_scrolls_to_the_first_match,
          check_edited_since_this_read, check_marks_are_solid)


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
