"""Where a receipt's decision came from: the chips naming each field read, the Why panels under each band and the
next step, and the box marking each value, both ways. Then values the catalog does not have: the codes nearest them,
the code a typed one may have meant, and the catalog fields left unread, named without their values. Then the barcode
on the homepage's ticket and the JSON tab's tree. In a browser against the built site."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from browser import BASE, CLIPBOARD, launch, Pages, problem, read_clipboard, started, TAB, XML_ERRORS  # noqa: E402
from inspector import clipboard, show  # noqa: E402
import decline  # noqa: E402  The library's own decision, which inspector.py puts within reach.
from leaks import CARD, NAME, TOKEN, unfold  # noqa: E402

BRAINTREE = {"status": "processor_declined", "processorResponseCode": "2001", "merchantAdviceCode": "21"}
# The value is no catalog code, and could be a private token. The receipt names its field, never the value.
PRIVATE = {"error": {"code": "tok_private_test", "decline_code": "lost_card"}}
MINT = "rgb(197, 242, 211)"
# A response of 123 lines whose decision comes from lines 60 and 61, below what the box shows at first.
LONG = json.dumps({"transaction": {**{f"note{i:03}": f"line {i}" for i in range(1, 58)}, "status": "processor_declined",
                                   "processorResponseCode": "2001", **{f"note{i:03}": f"line {i}" for i in range(58, 118)}}},
                  indent=2)
RED = "rgb(173, 43, 25)"
# A Braintree subscription webhook, whose subject holds the transaction that failed.
WEBHOOK = (Path(__file__).resolve().parent / "fixtures" / "braintree-webhook.json").read_text("utf-8")
# Four Braintree attempts: the first with a stop, then three without.
ATTEMPTS = [BRAINTREE, {"status": "processor_declined", "processorResponseCode": "2000"},
            {"status": "processor_declined", "processorResponseCode": "2046"},
            {"status": "processor_declined", "processorResponseCode": "2001"}]
# A list keyed by email: no key outside the vocabulary may show, as it can be personal.
SUBSCRIBERS = {"subscribers": {"ada.quillfeather@example.com": {"error": {"decline_code": "lost_card"}}}}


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


def homepage(browser, site, width=1440, height=900, **options):
    page = browser.new_page(viewport={"width": width, "height": height}, **options)
    problems = watch(page, site)
    page.goto(site)
    started(page)
    return page, problems


def line_shown(page, line):
    """How far a line of the box is from the top of what the box shows, and the most that still shows it."""
    return box(page).evaluate("""(node, index) => {
        const style = getComputedStyle(node), height = parseFloat(style.lineHeight);
        const mirror = node.parentElement.querySelector(".editor-mirror");
        const top = mirror ? mirror.children[index].offsetTop : index * height + parseFloat(style.paddingTop);
        return [top - node.scrollTop, node.clientHeight - height];
    }""", line - 1)


def selected(page):
    return box(page).evaluate("node => node.value.slice(node.selectionStart, node.selectionEnd)")


def chips(scope):
    return scope.locator(".receipt-fields .chip")


def status(scope):
    return scope.locator(".inspector-status")


def line_of(text, needle):
    """The line of `text` that first holds `needle`, from 1."""
    return next(i for i, line in enumerate(text.split("\n"), 1) if needle in line)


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
    paste(page, json.dumps(BRAINTREE, indent=2), "braintree transaction")
    expect(marks(page)).to_have_count(3)
    chip = chips(page).filter(has_text="merchantAdviceCode")
    chip.hover()
    expect(chip).to_have_class(re.compile(r"\bis-active\b"))
    active = page.locator(".editor-mark.is-active")
    expect(active).to_have_count(1)
    line = page.locator(".editor-line").nth(3)
    expect(line.locator(".editor-mark")).to_have_class(re.compile(r"\bis-active\b"))
    page.mouse.move(5, 5)
    expect(page.locator(".is-active")).to_have_count(0)
    # The value's place in the box, from the mark the box draws under it. Where the window is too short for the box
    # and the chips together, hovering the chip scrolled the box out of view.
    box(page).scroll_into_view_if_needed()
    place = line.locator(".editor-mark").bounding_box()
    page.mouse.move(place["x"] + place["width"] / 2, place["y"] + place["height"] / 2)
    expect(chip).to_have_class(re.compile(r"\bis-active\b"))
    expect(page.locator(".receipt-fields .chip.is-active")).to_have_count(1)
    page.mouse.move(5, 5)
    expect(page.locator(".is-active")).to_have_count(0)
    assert not problems, problems
    page.close()


def check_box_scrolls_to_the_first_match(browser, site):
    """After a paste is read, the box shows the first line a decision came from, wherever the caret is."""
    lines = LONG.split("\n")
    assert lines[59].strip().startswith('"status"') and len(lines) == 123, (lines[59], len(lines))
    page, problems = homepage(browser, site)
    real_paste(page, LONG)
    settled(page)
    expect(page.locator(".receipt .ticket span")).to_have_text("Detected · transaction")
    page.wait_for_timeout(300)
    shown = line_shown(page, 60)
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


def check_copy_icon_on_hover(browser, site):
    """A mouse over a chip shows an icon at its end that copies the field's path. Keys copy with Shift+Enter, so the
    icon is no Tab stop."""
    page, problems = homepage(browser, site, **CLIPBOARD)
    toolbar = page.get_by_role("toolbar", name="Fields read")
    chip = toolbar.get_by_role("button", name=re.compile(r"^merchantAdviceCode 21"))
    icon = toolbar.get_by_role("button", name="Copy path")
    expect(chip).to_be_visible()
    expect(icon).to_have_count(0)
    chip.hover()
    expect(icon).to_have_count(1)
    expect(icon).to_be_visible()
    assert icon.get_attribute("tabindex") == "-1", icon.get_attribute("tabindex")
    icon.click()
    expect(page.locator(".inspector-output > .copy-notice")).to_have_text("Path copied.")
    assert page.evaluate("navigator.clipboard.readText()") == "$.merchantAdviceCode"
    page.mouse.move(5, 5)
    expect(icon).to_have_count(0)
    assert not problems, problems
    page.close()


def check_arrow_to_a_value_out_of_view(browser, site):
    """A mouse on a chip whose value is scrolled out of the box puts an arrow on the box's edge, toward the value. The
    arrow is drawn for the eye only."""
    # Tall enough that the chip shows without scrolling the page. With the page scrolled, WebKit on Linux scrolls it
    # back to the box's caret when the box scrolls, and the mouse is no longer on the chip.
    page, problems = homepage(browser, site, height=1300)
    real_paste(page, LONG)
    settled(page)
    expect(marks(page)).to_have_count(2)
    arrow = page.locator(".editor-arrow")
    box(page).evaluate("node => { node.scrollTop = 0; }")
    chips(page).filter(has_text="processorResponseCode").hover()
    expect(arrow).to_be_visible()
    expect(arrow).to_have_attribute("aria-hidden", "true")
    frame, at = box(page).bounding_box(), arrow.bounding_box()
    assert at["y"] > frame["y"] + frame["height"] / 2, (frame, at)
    box(page).evaluate("node => { node.scrollTop = node.scrollHeight; }")
    expect(arrow).to_have_class(re.compile(r"\bis-up\b"))
    frame, at = box(page).bounding_box(), arrow.bounding_box()
    assert at["y"] + at["height"] < frame["y"] + frame["height"] / 2, (frame, at)
    box(page).evaluate("node => { node.scrollTop = node.parentElement.querySelector('.editor-mirror').children[60].offsetTop - 50; }")
    expect(arrow).to_have_count(0)
    page.mouse.move(5, 5)
    expect(arrow).to_have_count(0)
    assert not problems, problems
    page.close()


def check_open_why_marks_its_line(browser, site):
    """While a band's or the next step's Why panel is open, the box marks the line its code came from, with no pointer
    on either. Without a finger, a Why panel offers no Edit at line."""
    page, problems = homepage(browser, site)
    expect(marks(page)).to_have_count(2)
    receipt = page.locator(".receipt")
    lines = page.locator(".editor-line")
    lit = page.locator(".editor-line.is-active")
    band = receipt.locator("details.band-why > summary")
    band.focus()
    page.keyboard.press("Enter")
    expect(lit).to_have_count(1)
    expect(lines.nth(2)).to_have_class(re.compile(r"\bis-active\b"))
    expect(lines.nth(2).locator(".editor-mark")).to_have_class(re.compile(r"\bis-active\b"))
    step = receipt.locator("details.next-why > summary")
    step.focus()
    page.keyboard.press("Enter")
    expect(lit).to_have_count(2)
    expect(lines.nth(1).locator(".editor-mark")).to_have_class(re.compile(r"\bis-active\b"))
    expect(receipt.get_by_role("button", name=re.compile(r"^Edit at line"))).to_have_count(0)
    band.focus()
    page.keyboard.press("Enter")
    expect(lit).to_have_count(1)
    expect(lines.nth(2).locator(".editor-mark")).not_to_have_class(re.compile(r"\bis-active\b"))
    # The next step's panel goes with the Summary tab, and its line with it.
    page.get_by_role("tab", name="JSON").click()
    expect(page.locator(".editor-mark.is-active")).to_have_count(0)
    expect(lit).to_have_count(0)
    assert not problems, problems
    page.close()


def touch_page(browser, site):
    """A tablet-sized page, wide enough for the box's marks, used with a finger, with LONG read."""
    page = browser.new_page(viewport={"width": 1024, "height": 768}, has_touch=True)
    problems = watch(page, site)
    page.goto(site)
    started(page)
    real_paste(page, LONG)
    settled(page)
    expect(marks(page)).to_have_count(2)
    box(page).evaluate("node => { node.blur(); node.scrollTop = 0; }")
    return page, problems


def check_tap_keeps_the_keyboard_closed(browser, site):
    """A finger on a chip marks its value and scrolls the box to it without focusing the box, so a phone keeps its
    keyboard closed."""
    page, problems = touch_page(browser, site)
    chips(page).filter(has_text="processorResponseCode").tap()
    expect(page.locator(".editor-line").nth(60).locator(".editor-mark")).to_have_class(re.compile(r"\bis-active\b"))
    expect(box(page)).not_to_be_focused()
    shown = line_shown(page, 61)
    assert 0 <= shown[0] <= shown[1], shown
    assert not problems, problems
    page.close()


def check_edit_at_line(browser, site):
    """After a finger, a Why panel offers Edit at line N, which focuses the box with the caret after the value."""
    page, problems = touch_page(browser, site)
    chips(page).filter(has_text="processorResponseCode").tap()
    step = page.locator(".receipt details.next-why")
    step.locator("summary").tap()
    edit = step.get_by_role("button", name="Edit at line 61")
    expect(edit).to_be_visible()
    edit.tap()
    expect(box(page)).to_be_focused()
    end = LONG.index('"2001"') + 5
    assert box(page).evaluate("node => [node.selectionStart, node.selectionEnd]") == [end, end]
    shown = line_shown(page, 61)
    assert 0 <= shown[0] <= shown[1], shown
    assert not problems, problems
    page.close()


def check_webhook_reads_nested_transaction(browser, site):
    """A Braintree webhook is read from the transaction its subject holds, where Braintree documents one, and the
    receipt and the status say where it was read from. Its fields count from the transaction."""
    page, problems = homepage(browser, site)
    real_paste(page, WEBHOOK)
    settled(page)
    receipt = page.locator(".receipt")
    expect(receipt.locator(".outcome :is(h2, h3)")).to_have_text("Insufficient funds")
    expect(receipt.locator(".alert b")).to_have_text(["STOP_RECURRING · 21"])
    expect(receipt.locator(".ticket span")).to_have_text("Detected · transaction")
    expect(receipt.locator(".receipt-note")).to_have_text(["Read from subject.subscription.transactions[0]."])
    expect(status(page)).to_have_text(re.compile(r"^Read from transactions\[0\]\. Insufficient funds · Stop recurring 21$"))
    expect(page.get_by_role("combobox", name="Provider and operation").locator("option[value='']")).to_have_text(
        "Detected: Braintree / transaction")
    line = line_of(WEBHOOK, '"processorResponseCode": "2001"')
    expect(chips(page).filter(has_text="processorResponseCode")).to_have_text(f"$.processorResponseCode → 2001 · L{line}")
    expect(page.locator(".nested-offer")).to_have_count(0)
    # The box marks the transaction's code, and its first value is in view.
    expect(marks(page).first).to_be_attached()
    expect(page.locator(".editor-line").nth(line - 1).locator(".editor-mark")).to_have_count(1)
    first = line_of(WEBHOOK, '"status": "processor_declined"')
    shown = line_shown(page, first)
    assert 0 <= shown[0] <= shown[1], shown
    for text in (page.locator(".inspector-output").inner_text(), status(page).inner_text()):
        assert "Marisol" not in text and "brindlewick" not in text, text
    assert not problems, problems
    page.close()


def check_two_nested_hits_become_events(browser, site):
    """A response the library does not recognize offers each object inside it that reads as a response, by its line,
    above what it read without them, and never reads one on its own. Objects side by side in a list are offered all at
    once as events."""
    page, problems = homepage(browser, site)
    crm = json.dumps({"contact": {"name": "Ada Quillfeather", "email": "ada.quillfeather@example.com", "plan": "studio-monthly"},
                      "lastPayment": {"id": "k3n9x2vq", "status": "processor_declined", "amount": "49.00",
                                      "processorResponseCode": "2001", "processorResponseText": "Insufficient Funds",
                                      "merchantAdviceCode": "21"}}, indent=2)
    paste(page, crm)
    offer = page.locator(".nested-offer")
    expect(offer.locator("p")).to_have_text("Found inside this response:")
    line = line_of(crm, "lastPayment")
    expect(offer.get_by_role("button")).to_have_text([f"Read the object at line {line} as Braintree / transaction"])
    expect(page.locator(".receipt")).to_have_count(0)
    expect(page.locator(".matches li")).not_to_have_count(0)
    expect(page.locator(".matches .nested-offer")).to_have_count(0)
    expect(status(page)).to_have_text(re.compile(r"^\d+ matching fields\. Choose one\.$"))
    offer.get_by_role("button").click()
    receipt = page.locator(".receipt")
    expect(receipt).to_be_focused()
    expect(receipt.locator(".ticket span")).to_have_text("Part · transaction")
    expect(receipt.locator(".receipt-note")).to_have_text([f"Read from the object at line {line}."])
    expect(status(page)).to_have_text(f"Read from the object at line {line}. Insufficient funds · Stop recurring 21")
    expect(offer).to_have_count(0)
    expect(chips(page).filter(has_text="processorResponseCode")).to_have_text(
        f"$.processorResponseCode → 2001 · L{line_of(crm, 'processorResponseCode')}")

    # The engine track's Braintree verification keeps its list, with the offer outside it.
    verification = json.dumps({"success": False, "message": "Do Not Honor", "verification": {
        "status": "processor_declined", "processorResponseCode": "2000", "processorResponseText": "Do Not Honor",
        "cvvResponseCode": "M"}}, indent=2)
    paste(page, verification)
    expect(offer.get_by_role("button")).to_have_text(["Read the object at line 4 as Braintree / transaction"])
    expect(page.locator(".matches li strong")).to_have_text(["Braintree"] * 3)
    expect(page.locator(".matches .nested-offer")).to_have_count(0)

    two = json.dumps({"contact": {"name": "Ada Quillfeather"}, "payments": ATTEMPTS[1:3]}, indent=2)
    paste(page, two)
    expect(offer.get_by_role("button")).to_have_text(["Read the object at line 6 as Braintree / transaction",
                                                      "Read the object at line 10 as Braintree / transaction",
                                                      "Read all 2 as events"])
    expect(page.locator(".receipt")).to_have_count(0)
    offer.get_by_role("button", name="Read all 2 as events").click()
    expect(receipt).to_be_focused()
    strip = receipt.get_by_role("radiogroup", name="Events")
    expect(strip.get_by_role("radio")).to_have_count(2)
    expect(strip.get_by_role("radio", checked=True)).to_have_accessible_name("Event 1 of 2 · 2000")
    expect(status(page)).to_have_text("2 events. Event 1: Do not honor")
    expect(receipt.locator(".outcome :is(h2, h3)")).to_have_text("Do not honor")
    assert not problems, problems
    page.close()


def check_batch_switcher(browser, site):
    """A list of attempts is read as events. The strip in the receipt names the event shown, the arrows and Home and End
    choose another, a red dot marks each event with a stop, and the box scrolls to the event without moving the page."""
    page, problems = homepage(browser, site, height=700)
    filler = {f"note{i:02}": f"line {i}" for i in range(1, 31)}
    text = json.dumps([{**filler, **attempt} for attempt in ATTEMPTS], indent=2)
    starts = [i for i, line in enumerate(text.split("\n"), 1) if line == "  {"]
    paste(page, text)
    receipt = page.locator(".receipt")
    strip = receipt.get_by_role("radiogroup", name="Events")
    radios = strip.get_by_role("radio")
    expect(radios).to_have_count(4)
    expect(strip).to_contain_text("Event 1 of 4 · 2001")
    expect(radios.first).to_have_attribute("aria-checked", "true")
    expect(radios.first).to_have_accessible_name("Event 1 of 4 · 2001")
    expect(status(page)).to_have_text("4 events. Event 1: Insufficient funds · Stop recurring 21")
    expect(receipt.locator(".alert b")).to_have_text(["STOP_RECURRING · 21"])
    dots = radios.evaluate_all("""radios => radios.map((radio) => {
        const dot = getComputedStyle(radio, "::after");
        return dot.content === "none" ? null : dot.backgroundColor;
    })""")
    assert dots == [RED, None, None, None], dots
    # The events come after the provider's link.
    receipt.locator(".ticket a").focus()
    page.keyboard.press(TAB)
    expect(radios.first).to_be_focused()
    page.evaluate("scrollTo(0, 200)")
    top = page.evaluate("scrollY")
    page.keyboard.press("ArrowRight")
    expect(radios.nth(1)).to_be_focused()
    expect(radios.nth(1)).to_have_attribute("aria-checked", "true")
    expect(strip).to_contain_text("Event 2 of 4 · 2000")
    expect(status(page)).to_have_text("Event 2 of 4: Do not honor")
    expect(receipt.locator(".outcome :is(h2, h3)")).to_have_text("Do not honor")
    expect(receipt.locator(".alert")).to_have_count(0)
    expect(chips(page).filter(has_text="processorResponseCode")).to_have_text(
        f"$.processorResponseCode → 2000 · L{starts[1] + 32}")
    page.keyboard.press("End")
    expect(radios.nth(3)).to_be_focused()
    expect(status(page)).to_have_text("Event 4 of 4: Insufficient funds")
    shown = line_shown(page, starts[3])
    assert 0 <= shown[0] <= shown[1], shown
    assert box(page).evaluate("node => node.scrollTop") > 0
    page.keyboard.press("ArrowRight")
    expect(radios.first).to_be_focused()
    expect(status(page)).to_have_text("Event 1 of 4: Insufficient funds · Stop recurring 21")
    assert box(page).evaluate("node => node.scrollTop") == 0
    page.keyboard.press("ArrowLeft")
    expect(radios.nth(3)).to_be_focused()
    page.keyboard.press("Home")
    expect(radios.first).to_be_focused()
    assert page.evaluate("scrollY") == top, (page.evaluate("scrollY"), top)
    # A pointer chooses an event too.
    radios.nth(2).click()
    expect(radios.nth(2)).to_have_attribute("aria-checked", "true")
    expect(status(page)).to_have_text("Event 3 of 4: Payment declined")

    # An event the library cannot read says so in its place.
    paste(page, json.dumps([{"note": "hello"}, ATTEMPTS[1]], indent=2))
    expect(status(page)).to_have_text(
        "2 events. Event 1: No catalog match. Choose the provider and operation, or check the response.")
    expect(radios.first).to_have_accessible_name("Event 1 of 2 · not read")
    expect(receipt).to_contain_text("No catalog match.")
    radios.nth(1).click()
    expect(receipt.locator(".outcome :is(h2, h3)")).to_have_text("Do not honor")

    # More than 50 shows the first 50 and says so.
    paste(page, json.dumps([ATTEMPTS[1]] * 73))
    expect(radios).to_have_count(50)
    expect(receipt.locator(".receipt-note")).to_have_text(["Showing 50 of 73 events."])
    assert not problems, problems
    page.close()


def check_ndjson(browser, site):
    """Lines that each hold a response are read as events, each from its own line."""
    page, problems = homepage(browser, site)
    text = "\n".join(json.dumps(attempt) for attempt in ATTEMPTS) + "\n"
    paste(page, text)
    strip = page.get_by_role("radiogroup", name="Events")
    expect(strip.get_by_role("radio")).to_have_count(4)
    expect(strip).to_contain_text("Event 1 of 4 · 2001")
    expect(status(page)).to_have_text("4 events. Event 1: Insufficient funds · Stop recurring 21")
    expect(chips(page).filter(has_text="Code")).to_have_text(["$.processorResponseCode → 2001 · L1",
                                                                "$.merchantAdviceCode → 21 · L1"])
    strip.get_by_role("radio", name="Event 3 of 4 · 2046").click()
    expect(status(page)).to_have_text("Event 3 of 4: Payment declined")
    expect(chips(page).filter(has_text="processorResponseCode")).to_have_text("$.processorResponseCode → 2046 · L3")
    # Show in response selects the event's own code.
    chips(page).filter(has_text="processorResponseCode").click()
    expect(box(page)).to_be_focused()
    assert selected(page) == "2046", selected(page)
    # A line that is no whole object leaves the text unread, as any JSON that does not parse.
    paste(page, text + '{"status":')
    expect(strip).to_have_count(0)
    expect(page.locator(".receipt")).to_have_count(0)
    expect(page.locator(".read-notice")).to_be_visible()
    assert not problems, problems
    page.close()


def check_display_paths_hide_unknown_keys(browser, site):
    """An object inside a list keyed by email is offered by its line and read on its own. Its paths show only words
    from the vocabulary, so neither the list's name nor the email shows, in the result, the status or any copy."""
    context = browser.new_context(**CLIPBOARD)
    page = context.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    words = ("subscribers", "ada.quillfeather", "example.com")

    def hidden(where, text):
        assert text and not [word for word in words if word in text], (where, text)

    paste(page, json.dumps(SUBSCRIBERS, indent=2))
    output = page.locator(".inspector-output")
    offer = page.locator(".nested-offer")
    expect(offer.get_by_role("button")).to_have_text(["Read the object at line 3 as Stripe / error"])
    hidden("offer", output.evaluate("node => node.innerHTML"))
    offer.get_by_role("button").click()
    receipt = page.locator(".receipt")
    expect(receipt).to_be_focused()
    expect(receipt.locator(".receipt-note")).to_have_text(["Read from the object at line 3."])
    expect(receipt.locator(".ticket span")).to_have_text("Part · error")
    expect(chips(page)).to_have_text(["$.error.decline_code → lost_card · L5"])
    expect(status(page)).to_have_text(re.compile(r"^Read from the object at line 3\. "))
    receipt.locator(".next details.next-why > summary").click()
    why = receipt.locator(".next .why")
    expect(why).to_contain_text("$.error.decline_code → lost_card · line 5")
    why.get_by_role("button", name="Copy path").click()
    expect(page.get_by_text("Path copied.", exact=True)).to_be_visible()
    assert page.evaluate("navigator.clipboard.readText()") == "$.*.*.error.decline_code"
    copied = set()
    for tab in receipt.get_by_role("tab").all():
        tab.click()
        hidden(tab.inner_text(), output.evaluate("node => node.innerHTML"))
        for button in receipt.get_by_role("button", name=re.compile("^Copy")).all():
            if button.is_visible():
                name = button.get_attribute("aria-label") or button.inner_text()
                button.click()
                copied.add(name)
                hidden(name, read_clipboard(page))
    assert {"Copy path", "Copy decide() result", "Copy JavaScript"} <= copied, copied
    hidden("status", status(page).inner_text())
    hidden("title", page.title())
    assert not problems, problems
    page.close()

    # Search's paste mode reads the same, and Copy summary, for a search row, holds none of it either.
    page = context.new_page()
    problems = watch(page, site)
    page.goto(site + "docs/")
    started(page)
    expect(page.locator(".search-trigger[data-ready]")).to_be_visible()
    page.keyboard.press("/")
    dialog = page.get_by_role("dialog")
    dialog.get_by_role("button", name="Paste response").click()
    box(dialog).fill(json.dumps(SUBSCRIBERS, indent=2))
    settled(dialog)
    dialog.get_by_role("button", name="Read the object at line 3 as Stripe / error").click()
    expect(dialog.locator(".receipt-note")).to_have_text(["Read from the object at line 3."])
    hidden("dialog", dialog.locator(".inspector-output").evaluate("node => node.innerHTML"))
    dialog.get_by_role("button", name="Back to search").click()
    dialog.get_by_role("combobox", name="Code or meaning").fill("lost_card")
    expect(dialog.locator("[role=option]").first).to_be_visible()
    dialog.get_by_role("button", name="Copy summary").click()
    expect(dialog.get_by_text("Ticket summary copied.", exact=True)).to_be_visible()
    hidden("Copy summary", page.evaluate("navigator.clipboard.readText()"))
    assert not problems, problems
    context.close()


# Values where codes belong that the catalog does not have for their fields: a code no field has, a misspelt one, and
# one beside catalog fields no signal reads, which hold a value and a name.
UNKNOWN = {"processorResponseCode": "3001"}
TYPO = {"error": {"type": "card_error", "code": "card_declined", "decline_code": "insuficient_funds"}}
NOT_READ = {"status": "processor_declined", "processorResponseCode": "3001",
            "history": [{"processorResponseCode": "2046", "merchantAdviceCode": "", "cardholderName": NAME}]}
# Responses that carry a token, a name and a card number where codes belong, with the field the library reads as
# unknown, if any. The library refuses the card number as invalid, so that field is not in the block.
ECHOES = (({"error": {"code": TOKEN, "decline_code": "lost_card"}}, "error.code"),
          ({"response_code": "20051", "status": NAME}, "status"),
          ({"processorResponseCode": CARD, "merchantAdviceCode": "21"}, None))


def not_in_catalog(scope):
    return scope.locator(".receipt .not-in-catalog")


def check_unknown_code_nearest(browser, site):
    """A code the catalog does not have for its field is named by the field and its line, never shown, with the
    nearest catalog codes, what each means and a link to its row."""
    page, problems = homepage(browser, site)
    paste(page, json.dumps(UNKNOWN, indent=2))
    expect(page.locator(".receipt .notice")).to_have_text(["1 field has no catalog entry for the value sent."])
    block = not_in_catalog(page)
    expect(block.locator("p")).to_have_text(["Not in the catalog", "processorResponseCode · line 2",
                                             "This value is not in the catalog for Braintree node / processorResponseCode.",
                                             "Nearest catalog codes:"])
    nearest = block.locator("li")
    expect(nearest).to_have_count(3)
    expect(nearest.first).to_have_text("3000 Processing error → Check status first Braintree row ↗")
    row = nearest.first.get_by_role("link", name="Braintree row", exact=True)
    expect(row).to_have_attribute("href", re.compile(r"/providers/braintree/#code:braintree:node:processorResponseCode:3000$"))
    assert "3001" not in page.locator(".inspector-output").inner_text()
    row.click()
    expect(page.locator('[id="code:braintree:node:processorResponseCode:3000"]')).to_be_attached()
    assert not problems, problems
    page.close()


def check_typo_nearest(browser, site):
    """A misspelt code's nearest catalog code is the one it misspells."""
    page, problems = homepage(browser, site)
    paste(page, json.dumps(TYPO, indent=2))
    block = not_in_catalog(page)
    expect(block).to_contain_text("This value is not in the catalog for Stripe v1 / error.decline_code.")
    expect(block.locator("li code").first).to_have_text("insufficient_funds")
    assert "insuficient" not in page.locator(".inspector-output").inner_text()
    assert not problems, problems
    page.close()


def check_unknown_code_offline(browser, site):
    """Offline after the first reading, a code the catalog does not have is still read and named by its field and line,
    and a code typed one edit from a catalog code still offers a search. Only the nearest codes and the offer to try
    one, whose code is not loaded yet, are left out."""
    page, problems = homepage(browser, site)
    paste(page, json.dumps({"processorResponseCode": "2001"}, indent=2))
    expect(page.locator(".receipt")).to_be_visible()
    assert not problems, problems
    page.context.set_offline(True)
    paste(page, json.dumps(UNKNOWN, indent=2))
    expect(page.locator(".receipt .notice")).to_have_text(["1 field has no catalog entry for the value sent."])
    expect(not_in_catalog(page).locator("p")).to_have_text(["Not in the catalog", "processorResponseCode · line 2",
                                                            "This value is not in the catalog for Braintree node / processorResponseCode."])
    expect(not_in_catalog(page).locator("li")).to_have_count(0)
    paste(page, "20O1")
    expect(page.get_by_role("button", name="Search codes and meanings for “20O1”")).to_be_visible()
    expect(page.get_by_role("button", name=re.compile("^Try "))).to_have_count(0)
    page.context.set_offline(False)
    # The browser reports each load of that code that failed, and nothing else.
    assert all(text.startswith("Failed to load resource:") for text in problems), problems
    page.close()


def check_did_you_mean(browser, site):
    """A typed code one edit from a catalog code offers that code, with how many fields have it. The offer writes it
    into the box as the box's own edit, which reads it, with focus in the box, and ⌘/Ctrl+Z brings back what was
    typed."""
    page, problems = homepage(browser, site)
    # A paste is no edit the box can undo, so ⌘/Ctrl+Z undoes only the offer's.
    real_paste(page, "20O1")
    settled(page)
    expect(page.locator(".inspector-status")).to_have_text("No field has this exact code. Search codes and meanings instead.")
    offer = page.get_by_role("button", name="Try 2001 · 3 fields")
    offer.click()
    expect(box(page)).to_have_value("2001")
    expect(box(page)).to_be_focused()
    expect(page.locator(".matches li")).to_have_count(3)
    box(page).press("ControlOrMeta+z")
    expect(box(page)).to_have_value("20O1")
    expect(offer).to_be_visible()
    # A word no code is one edit from gets no offer.
    paste(page, "qqqqq")
    expect(page.locator(".inspector-status")).to_have_text("No field has this exact code. Search codes and meanings instead.")
    expect(page.get_by_role("button", name=re.compile("^Try "))).to_have_count(0)
    assert not problems, problems
    page.close()


def check_unknown_values_never_echo(browser, site):
    """A token, a name and a card number where codes belong are named by their fields and never shown: not in the
    receipt's Summary, its chips, the status, the note or the link."""
    context = browser.new_context(viewport={"width": 1440, "height": 900}, **CLIPBOARD)
    page = context.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    receipt = page.locator(".receipt")
    for response, field in ECHOES:
        paste(page, json.dumps(response, indent=2))
        if field:
            expect(not_in_catalog(page).locator("p").nth(1)).to_have_text(re.compile(rf"^{re.escape(field)} · line \d+$"))
        unfold(receipt)
        shown = [receipt.inner_text(), receipt.locator(".receipt-fields").text_content(), page.locator(".inspector-status").text_content()]
        for button, done in (("Copy note", "Note copied."), ("Copy link", "Link copied.")):
            receipt.get_by_role("button", name=button).click()
            expect(page.locator(".inspector-output > .copy-notice")).to_contain_text(done)
            shown.append(page.evaluate("navigator.clipboard.readText()"))
            expect(page.locator(".inspector-output > .copy-notice")).to_have_text("", timeout=5000)
        for text in shown:
            assert not [secret for secret in (TOKEN, NAME, CARD) if secret in text], (response, text)
    assert not problems, problems
    context.close()


def check_unknown_values_in_events_never_show(browser, site):
    """The same responses as a list and as lines of NDJSON: each event that holds such a value names its field and its
    line in the whole text, and never the value: not in the events, the status, the receipt, the note or the link."""
    context = browser.new_context(viewport={"width": 1440, "height": 900}, **CLIPBOARD)
    page = context.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    receipt = page.locator(".receipt")
    events = page.get_by_role("radiogroup", name="Events")
    responses = [response for response, _ in ECHOES]
    for text in (json.dumps(responses, indent=2), "\n".join(json.dumps(response) for response in responses) + "\n"):
        paste(page, text)
        expect(events.get_by_role("radio")).to_have_count(len(ECHOES))
        for i, (response, field) in enumerate(ECHOES):
            events.get_by_role("radio").nth(i).click()
            expect(page.locator(".inspector-status")).to_contain_text(f"Event {i + 1} of {len(ECHOES)}")
            if field:
                value = response
                for key in field.split("."):
                    value = value[key]
                line = next(n for n, row in enumerate(text.split("\n"), 1) if json.dumps(value) in row)
                expect(not_in_catalog(page).locator("p").nth(1)).to_have_text(f"{field} · line {line}")
            unfold(receipt)
            shown = [events.inner_text(), receipt.inner_text(), receipt.locator(".receipt-fields").text_content(),
                     page.locator(".inspector-status").text_content()]
            for button, done in (("Copy note", "Note copied."), ("Copy link", "Link copied.")):
                receipt.get_by_role("button", name=button).click()
                expect(page.locator(".inspector-output > .copy-notice")).to_contain_text(done)
                shown.append(page.evaluate("navigator.clipboard.readText()"))
                expect(page.locator(".inspector-output > .copy-notice")).to_have_text("", timeout=5000)
            for shows in shown:
                assert not [secret for secret in (TOKEN, NAME, CARD) if secret in shows], (i, shows)
    assert not problems, problems
    context.close()


def check_unmapped_keys_are_catalog_names(browser, site):
    """Beside a value the catalog does not have, the catalog fields that hold a value no signal was read from are named
    by their keys and lines, which are catalog names: never their values, an empty one or another key."""
    page, problems = homepage(browser, site)
    paste(page, json.dumps(NOT_READ, indent=2))
    block = not_in_catalog(page)
    expect(block.locator("p").last).to_have_text("Not read: processorResponseCode · line 6")
    text = block.inner_text()
    assert not [word for word in ("2046", "merchantAdviceCode", "cardholderName", "Quillfeather", "history") if word in text], text
    assert not problems, problems
    page.close()



def bars(seed):
    """The barcode's bar and gap widths for a seed, as section 7.9 of the homepage spec works them out."""
    hash = 0x811C9DC5
    for character in seed:
        hash = (hash ^ ord(character)) * 0x01000193 & 0xFFFFFFFF
    widths, x = [1, 1, 1, 1], hash or 1
    for _ in range(28):
        x ^= x << 13 & 0xFFFFFFFF
        x ^= x >> 17
        x ^= x << 5 & 0xFFFFFFFF
        widths += [1 + (x & 3) % 3, 1 + (x >> 2 & 1)]
    return widths + [1, 1, 1]


def barcode(scope):
    return scope.locator(".receipt .ticket svg.barcode")


def expect_bars(scope, seed):
    """The ticket's barcode draws the seed's bars: one line, dashed with each bar and each gap in turn."""
    widths = bars(seed)
    expect(barcode(scope)).to_have_attribute("viewBox", f"0 0 {sum(widths)} 24")
    expect(barcode(scope).locator("path")).to_have_attribute("stroke-dasharray", " ".join(map(str, widths)))


def check_barcode_deterministic(browser, site):
    """The homepage's receipt prints a barcode drawn from its processor and primary code: in the page as served,
    before any script runs, and the same once the page runs and after a reload. Another code prints other bars, and a
    batch prints the bars of the event it shows. The page is served without a style attribute."""
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    served = page.goto(site).text()
    assert not re.search(r"<[^>]*\sstyle=", served), re.search(r"<[^>]*\sstyle=[^>]*>", served).group(0)
    expect(page.locator(".receipt .outcome code")).to_have_text("2001")
    expect_bars(page, "braintree|2001")
    expect(barcode(page)).to_have_attribute("aria-hidden", "true")
    expect(barcode(page).locator("path")).to_have_count(1)
    context.close()

    page, problems = homepage(browser, site)
    expect_bars(page, "braintree|2001")
    expect(barcode(page)).to_be_visible()
    page.reload()
    started(page)
    expect_bars(page, "braintree|2001")
    page.get_by_role("group", name="Examples").get_by_role("button").filter(has_text="Authorize.net").click()
    expect(page.locator(".receipt .outcome code")).to_have_text("4")
    expect_bars(page, "authorize.net|4")
    assert bars("authorize.net|4") != bars("braintree|2001")
    paste(page, json.dumps(ATTEMPTS, indent=2))
    events = page.get_by_role("radiogroup", name="Events").get_by_role("radio")
    for i, code in ((1, "2000"), (2, "2046"), (0, "2001")):
        events.nth(i).click()
        expect(page.locator(".receipt .outcome code")).to_have_text(code)
        expect_bars(page, f"braintree|{code}")
    assert not problems, problems
    page.close()


# The code that gives the outcome, a stop, and the status, with one field the catalog has a value for and one it has
# not. The tree opens the signals of the first two, and Matched only leaves out the last.
TREE = {"status": "processor_declined", "processorResponseCode": "2001", "merchantAdviceCode": "21", "cvvResponseCode": "N",
        "avsPostalCodeResponseCode": "Q"}
# The signals of a tree: each a branch at the third level, under report and signals.
SIGNAL_ROWS = """rows => rows
    .filter(row => row.getAttribute("aria-level") === "3" && row.dataset.signal && row.hasAttribute("aria-expanded"))
    .map(row => [Number(row.dataset.signal), row.getAttribute("aria-expanded"), row.getAttribute("aria-setsize")])"""


def check_json_tree(browser, site):
    """The JSON tab opens on decide()'s result as a tree. Each item has its level, its place among its siblings and,
    for an object or an array, whether it is open. The signals that set neither the outcome nor a stop start folded,
    and so does every list of sources. Matched only leaves out the signal the catalog has no entry for. The arrow keys,
    Home, End and * move through the tree after the WAI-ARIA pattern, ⌘/Ctrl+C copies the focused item's path and a
    pointer's Copy path copies its own, and Esc puts the tree back as it first was. Raw shows the JSON as the library
    returned it, for this result and the next."""
    context = browser.new_context(viewport={"width": 1440, "height": 900}, **CLIPBOARD)
    page = context.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    paste(page, json.dumps(TREE, indent=2))
    result = decline.decide({"processor": "braintree", "operation": "transaction", "response": TREE})
    signals, primary = result["report"]["signals"], result["report"]["primary"]
    deciding = {next(i for i, signal in enumerate(signals) if signal["field"] == primary["field"]),
                *(stop["signalIndex"] for stop in result["stops"])}
    known = [i for i, signal in enumerate(signals) if "sources" in signal["result"]]
    assert len(deciding) == 2 and len(known) == len(signals) - 1, (deciding, known)
    show(page, "JSON")
    expect(page.get_by_role("radiogroup", name="JSON view").get_by_role("radio")).to_have_count(2)
    expect(page.get_by_role("radio", name="Tree")).to_be_checked()
    expect(page.locator(".receipt-panel pre code")).to_have_count(0)
    tree = page.get_by_role("tree", name="decide() result")
    items = tree.get_by_role("treeitem")
    top = tree.locator('[aria-level="1"]')
    expect(top.locator(".tree-key")).to_have_text(["primaryDecision", "stops", "report"])
    for i in range(3):
        expect(top.nth(i)).to_have_attribute("aria-posinset", str(i + 1))
        expect(top.nth(i)).to_have_attribute("aria-setsize", "3")
        expect(top.nth(i)).to_have_attribute("aria-expanded", "true")
    folded = [[i, str(i in deciding).lower(), str(len(signals))] for i in range(len(signals))]
    assert items.evaluate_all(SIGNAL_ROWS) == folded, items.evaluate_all(SIGNAL_ROWS)
    sources = items.evaluate_all("rows => rows.filter(row => row.querySelector('.tree-key').textContent === 'sources')"
                                 ".map(row => row.getAttribute('aria-expanded'))")
    assert len(sources) > 2 and set(sources) == {"false"}, sources
    # A stop's leaves, with their types.
    signal_index = tree.locator('[aria-level="3"]', has=page.locator(".tree-key", has_text="signalIndex"))
    action = tree.locator('[aria-level="3"]', has=page.locator(".tree-key", has_text=re.compile("^action$")))
    expect(signal_index.locator(".tree-type")).to_have_text("number")
    expect(action.locator(".tok-string")).to_have_text('"stop_recurring"')
    expect(action.locator(".tree-type")).to_have_text("string")

    # The keys, from a leaf of the stop.
    signal_index.click()
    expect(signal_index).to_be_focused()
    page.keyboard.press("ArrowDown")
    expect(action).to_be_focused()
    page.keyboard.press("ControlOrMeta+c")
    expect(page.locator(".receipt-panel .copy-notice")).to_have_text("Path copied.")
    assert clipboard(page) == "$.stops[0].action"
    stop = tree.locator('[aria-level="2"]', has=page.locator(".tree-key", has_text=re.compile("^0$")))
    page.keyboard.press("ArrowLeft")
    expect(stop).to_be_focused()
    page.keyboard.press("ArrowLeft")
    expect(stop).to_have_attribute("aria-expanded", "false")
    expect(action).to_have_count(0)
    page.keyboard.press("ArrowRight")
    expect(stop).to_have_attribute("aria-expanded", "true")
    page.keyboard.press("ArrowRight")
    expect(signal_index).to_be_focused()
    page.keyboard.press("Home")
    expect(top.first).to_be_focused()
    page.keyboard.press("End")
    expect(items.last).to_be_focused()
    # * opens every signal, and Esc folds them again and leaves focus in the tree.
    first_signal = tree.locator('[aria-level="3"][data-signal="0"]')
    first_signal.focus()
    page.keyboard.press("*")
    opened = tree.locator('[aria-level="3"][data-signal][aria-expanded="true"]')
    expect(opened).to_have_count(len(signals))
    assert items.evaluate_all(SIGNAL_ROWS) == [[i, "true", str(len(signals))] for i in range(len(signals))]
    page.keyboard.press("Escape")
    expect(opened).to_have_count(len(deciding))
    assert items.evaluate_all(SIGNAL_ROWS) == folded, items.evaluate_all(SIGNAL_ROWS)
    expect(first_signal).to_be_focused()

    # Matched only, and Esc after it.
    only = page.get_by_role("button", name="Matched only")
    only.click()
    expect(only).to_have_attribute("aria-pressed", "true")
    expect(tree.locator('[aria-level="3"][data-signal][aria-expanded]')).to_have_count(len(known))
    assert [row[0] for row in items.evaluate_all(SIGNAL_ROWS)] == known
    assert {row[2] for row in items.evaluate_all(SIGNAL_ROWS)} == {str(len(known))}
    first_signal.press("Escape")
    expect(only).to_have_attribute("aria-pressed", "false")
    assert items.evaluate_all(SIGNAL_ROWS) == folded

    # A pointer's Copy path.
    expect(page.locator(".receipt-panel .copy-notice")).to_have_text("", timeout=5000)
    action.hover()
    action.locator(".tree-copy").click()
    expect(page.locator(".receipt-panel .copy-notice")).to_have_text("Path copied.")
    assert clipboard(page) == "$.stops[0].action"

    # Raw, which the next result opens on too.
    page.get_by_role("radio", name="Raw").check()
    expect(tree).to_have_count(0)
    assert json.loads(page.locator(".receipt-panel pre code").inner_text()) == result
    paste(page, json.dumps(BRAINTREE, indent=2))
    show(page, "JSON")
    expect(page.get_by_role("radio", name="Raw")).to_be_checked()
    assert json.loads(page.locator(".receipt-panel pre code").inner_text()) == decline.decide(
        {"processor": "braintree", "operation": "transaction", "response": BRAINTREE})
    assert not problems, problems
    context.close()


def check_json_tab_after_a_failed_load(browser, site):
    """The JSON tab's view loads with the reading code. When its stylesheet cannot load, a read still shows with no
    error, and the tab asks again when it shows, which brings the tree."""
    page = browser.new_page(viewport={"width": 1440, "height": 900})
    problems = watch(page, site)
    failing = [True]
    page.route("**/assets/tree-*.css", lambda route: route.abort() if failing[0] else route.continue_())
    with page.expect_event("requestfailed", lambda request: "/assets/tree-" in request.url):
        page.goto(site)
        started(page)
        paste(page, json.dumps(BRAINTREE, indent=2))
    expect(page.locator(".receipt")).to_be_visible()
    failing[0] = False
    show(page, "JSON")
    expect(page.get_by_role("tree", name="decide() result")).to_be_visible()
    # The browser reports the stylesheet it could not load, and nothing else.
    assert all(text.startswith("Failed to load resource:") for text in problems), problems
    page.close()


CHECKS = (check_band_why, check_chip_goes_to_source, check_hover_highlights_both_ways, check_box_scrolls_to_the_first_match,
          check_edited_since_this_read, check_marks_are_solid, check_copy_icon_on_hover, check_arrow_to_a_value_out_of_view,
          check_open_why_marks_its_line, check_tap_keeps_the_keyboard_closed, check_edit_at_line,
          check_webhook_reads_nested_transaction, check_two_nested_hits_become_events, check_batch_switcher, check_ndjson,
          check_display_paths_hide_unknown_keys, check_unknown_code_nearest, check_typo_nearest,
          check_unknown_code_offline, check_did_you_mean, check_unknown_values_never_echo,
          check_unknown_values_in_events_never_show, check_unmapped_keys_are_catalog_names, check_barcode_deterministic,
          check_json_tree, check_json_tab_after_a_failed_load)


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
