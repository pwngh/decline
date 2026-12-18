"""Code search as a command bar: suggestions beside the results, Shift+Enter to read a row in the inspector, did you
mean, turning off the / shortcut, and the first Esc in an inspector closing what its receipt opened. In a browser
against the built site."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from browser import BASE, BUILD, launch, Pages, problem, started, TAB, XML_ERRORS  # noqa: E402

INDEX = json.loads((BUILD / "search-index.json").read_text(encoding="utf-8"))
BRAINTREE = {"status": "processor_declined", "processorResponseCode": "2001", "merchantAdviceCode": "21"}
# Eight fields the library reads, so the receipt shows five chips and "+3 more".
MANY = {"status": "processor_declined", "processorResponseCode": "2001", "processorResponseType": "soft_declined",
        "merchantAdviceCode": "21", "avsPostalCodeResponseCode": "N", "avsStreetAddressResponseCode": "N",
        "avsErrorResponseCode": "E", "cvvResponseCode": "N"}


def codes(**match):
    """How many rows of the search index have these values."""
    names = ("code", "reason", "meaning", "action", "audience", "kind", "card")
    return sum(all(dict(zip(names, row))[key] == value for key, value in match.items())
               for rows in INDEX["entriesByScope"].values() for row in rows)


def processor_codes(processor):
    return sum(len(rows) for scope, rows in INDEX["entriesByScope"].items() if scope.split("|")[0] == processor)


def watch(page, site):
    """Collect console errors and warnings, page errors and requests to other servers."""
    problems = []
    page.on("console", lambda message: problems.append(message.text) if problem(message)
            and not any(text in message.text for text in XML_ERRORS) else None)
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("request", lambda request: None if request.url.startswith((site, "data:"))
            else problems.append(request.url))
    return problems


def visit(browser, url, width=1440, height=900):
    page = browser.new_page(viewport={"width": width, "height": height})
    problems = watch(page, url.split(BASE)[0] + BASE)
    page.goto(url)
    started(page)
    # The button shows once its effects have run, the shortcuts' among them.
    expect(page.locator(".search-trigger[data-ready]").first).to_be_attached()
    return page, problems


def open_search(page, query=""):
    """Open search with /, wait for its codes, and type a query."""
    page.keyboard.press("/")
    # Its name follows its heading, which says "Inspect a response" in its inspect mode.
    dialog = page.get_by_role("dialog")
    count = dialog.locator(".search-count")
    expect(count).to_be_attached()
    expect(count).not_to_have_text("Loading codes…")
    if query:
        dialog.get_by_role("combobox", name="Code or meaning").fill(query)
    return dialog


def box(scope):
    return scope.get_by_role("textbox", name="Response, field or code")


def settled(scope):
    expect(scope.locator(".inspector-output")).to_have_attribute("aria-busy", "false")


def suggestions(dialog):
    return dialog.get_by_role("group", name="Suggestions").get_by_role("button")


def choose_row(dialog, name, field):
    """Select the result for a provider's field by clicking it."""
    option = dialog.get_by_role("option").filter(has_text=name).filter(has_text=field)
    option.click()
    expect(option).to_have_attribute("aria-selected", "true")


def check_palette_instructions(browser, site):
    """A query that spells an instruction or a provider, typos and all, offers a filter for it. A code that matches
    nothing offers the code one letter away. Suggestions are buttons beside the list, never options in it."""
    page, problems = visit(browser, site + "docs/")
    dialog = open_search(page, "stop recurring")
    query = dialog.get_by_role("combobox", name="Code or meaning")
    count = codes(action="stop_recurring")
    expect(suggestions(dialog)).to_have_text([f"Filter by STOP_RECURRING · {count} codes"])
    expect(dialog.locator("#code-results .search-suggestions, [role=option] button")).to_have_count(0)
    options = dialog.get_by_role("option").count()
    expect(dialog.locator("[aria-posinset]")).to_have_count(options)
    # Tab reaches the suggestions after the search box and Filters, before any result.
    page.keyboard.press(TAB)
    expect(dialog.get_by_role("button", name="Filters")).to_be_focused()
    page.keyboard.press(TAB)
    expect(suggestions(dialog).first).to_be_focused()
    page.keyboard.press("Enter")
    expect(query).to_have_value("baseAction:stop_recurring")
    expect(query).to_be_focused()
    expect(dialog.locator(".search-count")).to_have_text(f"{count} results")
    expect(dialog.get_by_role("option")).to_have_count(count)
    # A query with a filter already chosen gets no suggestions.
    expect(dialog.locator(".search-suggestions")).to_have_count(0)
    query.fill("STOP_RECURING")
    expect(suggestions(dialog)).to_have_text([f"Filter by STOP_RECURRING · {count} codes"])
    query.fill("nacha")
    expect(suggestions(dialog)).to_have_text([f"Filter by Nacha ACH · {processor_codes('nacha')} codes"])
    suggestions(dialog).first.click()
    expect(query).to_have_value("processor:nacha")
    expect(dialog.get_by_role("option")).to_have_count(min(processor_codes("nacha"), 30))
    # Off the homepage there is no box to set, so no Read as.
    query.fill("braintre")
    expect(suggestions(dialog)).to_have_text([f"Filter by Braintree · {processor_codes('braintree')} codes"])
    query.fill("20O1")
    expect(dialog.locator(".search-count")).to_have_text("No matching codes.")
    expect(suggestions(dialog)).to_have_text(["Did you mean 2001?"])
    suggestions(dialog).first.click()
    expect(query).to_have_value("2001")
    expect(dialog.locator(".search-count")).to_have_text(f"{codes(code='2001')} results")
    expect(dialog.locator(".search-suggestions")).to_have_count(0)
    assert not problems, problems
    page.close()


def check_palette_read_as(browser, site):
    """On the homepage a provider's name offers its operations for the box: choosing one closes search, sets the menu
    and puts focus in the box, ready for a paste."""
    page, problems = visit(browser, site)
    url = page.url
    dialog = open_search(page, "braintre")
    read_as = dialog.get_by_role("button", name="Read as Braintree / transaction")
    expect(read_as).to_have_text("Read as Braintree / transaction ↑")
    expect(suggestions(dialog)).to_have_text([f"Filter by Braintree · {processor_codes('braintree')} codes",
                                               "Read as Braintree / transaction ↑"])
    read_as.click()
    expect(dialog).to_have_count(0)
    expect(page.get_by_role("combobox", name="Provider and operation")).to_have_value("braintree transaction")
    expect(box(page)).to_be_focused()
    assert page.url == url, page.url
    assert not problems, problems
    page.close()


def check_palette_inspects_into_the_hero(browser, site):
    """Shift+Enter on a result in search reads it in the homepage's inspector: search closes, the box holds a response
    that reproduces the row, and the receipt says it was loaded. The address and history stay as they were."""
    page, problems = visit(browser, site)
    url, title = page.url, page.title()
    history = page.evaluate("history.length")
    dialog = open_search(page, "2001")
    expect(dialog.get_by_role("button", name="Inspect", exact=True)).to_have_text("Inspect ↑")
    expect(dialog.get_by_role("button", name="Inspect", exact=True)).to_have_attribute("aria-keyshortcuts", "Shift+Enter")
    choose_row(dialog, "Braintree", "node / processorResponseCode")
    dialog.get_by_role("combobox", name="Code or meaning").press("Shift+Enter")
    expect(dialog).to_have_count(0)
    receipt = page.locator(".receipt")
    expect(receipt.locator(".outcome :is(h2, h3)")).to_have_text("Insufficient funds")
    expect(box(page)).to_have_value(json.dumps({"processorResponseCode": "2001"}, indent=2))
    assert json.loads(box(page).input_value()) == {"processorResponseCode": "2001"}
    expect(receipt.locator(".ticket span")).to_have_text("Loaded · node / processorResponseCode")
    expect(page.locator(".inspector-status")).to_have_text("Loaded Braintree processorResponseCode 2001. Insufficient funds")
    expect(page.get_by_role("combobox", name="Provider and operation")).to_have_value("braintree transaction")
    expect(receipt).to_be_focused()
    expect(receipt.locator(".receipt-fields .chip")).to_have_text(["$.processorResponseCode → 2001 · L2"])
    assert page.url == url and page.evaluate("history.length") == history, page.url
    assert page.title() == title, page.title()

    # A row no response reproduces loads as its field's decision, with its code in the box.
    dialog = open_search(page, "126")
    choose_row(dialog, "PayPal", "payflow-gateway / RESULT")
    dialog.get_by_role("button", name="Inspect", exact=True).click()
    expect(dialog).to_have_count(0)
    expect(receipt.locator(".outcome :is(h2, h3)")).to_have_text("Held for review")
    expect(box(page)).to_have_value("126")
    expect(page.locator(".inspector-status")).to_have_text("Loaded PayPal RESULT 126. Held for review")
    expect(receipt.locator(".ticket span")).to_have_text("Loaded · payflow-gateway / RESULT")
    assert page.url == url, page.url
    assert not problems, problems
    page.close()


def check_palette_inspects_in_place_elsewhere(browser, site):
    """On other pages Shift+Enter reads the row in search's own inspector, and the address stays as it was."""
    page, problems = visit(browser, site + "docs/")
    url = page.url
    history = page.evaluate("history.length")
    dialog = open_search(page, "2001")
    inspect = dialog.get_by_role("button", name="Inspect", exact=True)
    expect(inspect).to_have_text("Inspect")
    choose_row(dialog, "Braintree", "node / processorResponseCode")
    dialog.get_by_role("combobox", name="Code or meaning").press("Shift+Enter")
    expect(dialog.get_by_role("heading", name="Inspect a response")).to_be_visible()
    receipt = dialog.locator(".receipt")
    expect(receipt.locator(".outcome :is(h2, h3)")).to_have_text("Insufficient funds")
    expect(box(dialog)).to_have_value(json.dumps({"processorResponseCode": "2001"}, indent=2))
    expect(receipt.locator(".ticket span")).to_have_text("Loaded · node / processorResponseCode")
    expect(receipt).to_be_focused()
    assert page.url == url and page.evaluate("history.length") == history, page.url
    # Back to search keeps the query, and the Inspect button reads the row the same way.
    dialog.get_by_role("button", name="Back to search").click()
    query = dialog.get_by_role("combobox", name="Code or meaning")
    expect(query).to_have_value("2001")
    choose_row(dialog, "Braintree", "node / processorResponseCode")
    dialog.get_by_role("button", name="Inspect", exact=True).click()
    expect(dialog.locator(".receipt .outcome :is(h2, h3)")).to_have_text("Insufficient funds")
    assert page.url == url, page.url
    assert not problems, problems
    page.close()


def check_turn_off_slash(browser, site):
    """Search's footer turns off the / shortcut for this tab. The button and its label stop offering it, ⌘K and Ctrl+K
    still open search, and nothing is stored: a new page load has / again."""
    page, problems = visit(browser, site + "docs/")
    trigger = page.get_by_role("button", name="Search codes", exact=True)
    expect(trigger).to_have_attribute("aria-keyshortcuts", "Control+K Meta+K /")
    expect(trigger.locator("kbd")).to_have_text("/")
    dialog = open_search(page, "2001")
    keys = dialog.locator(".search-keys")
    expect(dialog.locator(".search-tip")).to_have_text("Search runs in this tab.")
    expect(keys).to_contain_text("Esc Close")
    off = keys.get_by_role("button", name="Turn off /")
    off.click()
    expect(keys.get_by_role("button", name="Turn on /")).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(trigger).to_have_attribute("aria-keyshortcuts", "Control+K Meta+K")
    expect(trigger.locator("kbd")).to_have_count(0)
    page.evaluate("document.activeElement.blur()")
    page.keyboard.press("/")
    page.wait_for_timeout(300)
    expect(dialog).to_have_count(0)
    page.keyboard.press("ControlOrMeta+k")
    expect(dialog).to_be_visible()
    expect(dialog.get_by_role("button", name="Turn on /")).to_be_visible()
    page.keyboard.press("Escape")
    assert page.evaluate("localStorage.length + sessionStorage.length") == 0
    # The choice is kept in memory only, so a new load starts with / on.
    page.reload()
    started(page)
    expect(page.locator(".search-trigger[data-ready]").first).to_be_attached()
    expect(trigger).to_have_attribute("aria-keyshortcuts", "Control+K Meta+K /")
    page.keyboard.press("/")
    expect(dialog).to_be_visible()
    dialog.get_by_role("button", name="Turn off /").click()
    dialog.get_by_role("button", name="Turn on /").click()
    page.keyboard.press("Escape")
    expect(trigger).to_have_attribute("aria-keyshortcuts", "Control+K Meta+K /")
    page.evaluate("document.activeElement.blur()")
    page.keyboard.press("/")
    expect(dialog).to_be_visible()
    assert not problems, problems
    page.close()


# How many lines the buttons take. Buttons on one line are centered, so a taller one starts higher than the rest of
# its line: a line starts with the first button below the bottom of every button before it.
LINES = """buttons => buttons.map((button) => button.getBoundingClientRect())
    .sort((a, b) => a.top - b.top)
    .reduce((lines, box) => {
        if (lines.length && box.top < lines.at(-1)) lines[lines.length - 1] = Math.max(lines.at(-1), box.bottom);
        else lines.push(box.bottom);
        return lines;
    }, []).length"""

# Words in the buttons' labels that a line break splits.
SPLIT_WORDS = r"""node => [...node.querySelectorAll("button")].flatMap((button) => {
    const split = [];
    const walker = document.createTreeWalker(button, NodeFilter.SHOW_TEXT);
    for (let text = walker.nextNode(); text; text = walker.nextNode()) {
        for (const word of text.data.matchAll(/\S+/g)) {
            const range = document.createRange();
            range.setStart(text, word.index);
            range.setEnd(text, word.index + word[0].length);
            if (new Set([...range.getClientRects()].map((box) => Math.round(box.top))).size > 1) split.push(word[0]);
        }
    }
    return split;
})"""


def check_palette_actions_fit(browser, site):
    """With Inspect added, the action buttons fit narrow phones: none is wider than its row, the dialog does not
    scroll sideways, every button is at least 24 px tall, the row takes at most two lines, and labels wrap only
    between words."""
    for width, height in ((320, 700), (390, 844)):
        page, problems = visit(browser, site, width, height)
        dialog = open_search(page, "2001")
        actions = dialog.locator(".search-actions")
        expect(actions.get_by_role("button")).to_have_count(4)
        row = actions.bounding_box()
        for button in actions.get_by_role("button").all():
            area = button.bounding_box()
            assert area["width"] <= row["width"] + 0.5, (width, button.inner_text(), area, row)
        lines = actions.get_by_role("button").evaluate_all(LINES)
        assert lines <= 2, (width, lines)
        # With wide fonts a label that broke inside its words narrowed Copy summary to a column of letters.
        split = actions.evaluate(SPLIT_WORDS)
        assert not split, (width, split)
        for button in dialog.get_by_role("button").all():
            if button.is_visible():
                assert button.bounding_box()["height"] >= 24, (width, button.inner_text(), button.bounding_box())
        assert dialog.evaluate("node => node.scrollWidth <= node.clientWidth")
        assert dialog.locator(".search-layout").evaluate("node => node.scrollWidth <= node.clientWidth")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        assert not problems, (width, problems)
        page.close()


def check_dialog_escape_undoes_first(browser, site):
    """In search's inspector the first Esc closes a Why panel and leaves search open. The next Esc closes search. After
    Show in response, the first Esc returns focus to the chip."""
    page, problems = visit(browser, site + "docs/")
    dialog = page.get_by_role("dialog")

    def read_braintree():
        open_search(page)
        dialog.get_by_role("button", name="Paste response").click()
        expect(box(dialog)).to_be_focused()
        box(dialog).fill(json.dumps(BRAINTREE, indent=2))
        box(dialog).press("ControlOrMeta+Enter")
        expect(dialog.locator(".receipt .alert b")).to_have_text(["STOP_RECURRING · 21"])
        settled(dialog)

    read_braintree()
    summary = dialog.locator(".alert details.band-why > summary").first
    summary.focus()
    page.keyboard.press("Enter")
    why = dialog.locator(".alert .why").first
    expect(why).to_be_visible()
    page.keyboard.press("Escape")
    expect(why).to_be_hidden()
    expect(dialog).to_be_visible()
    expect(summary).to_be_focused()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)

    read_braintree()
    # Sources and Why panels close together, and focus inside a panel goes to its summary.
    sources = dialog.locator("details.receipt-cited")
    sources.locator("summary").click()
    expect(sources).to_have_attribute("open", "")
    summary.focus()
    page.keyboard.press("Enter")
    why.get_by_role("link", name="Braintree row").focus()
    page.keyboard.press("Escape")
    expect(why).to_be_hidden()
    expect(sources).not_to_have_attribute("open", "")
    expect(summary).to_be_focused()
    expect(dialog).to_be_visible()

    # After Show in response, Esc in the box goes back to the chip and search stays open.
    chip = dialog.get_by_role("toolbar", name="Fields read").get_by_role("button").nth(1)
    chip.focus()
    page.keyboard.press("Enter")
    expect(box(dialog)).to_be_focused()
    page.keyboard.press("Escape")
    expect(chip).to_be_focused()
    expect(dialog).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    assert not problems, problems
    page.close()


def check_escape_closes_what_the_receipt_opened(browser, site):
    """On the homepage the first Esc in the inspector closes every open Why panel, Sources, a band's "more" and
    "+n more". Focus stays, or moves to "+n more" when the chip it was on hides."""
    page, problems = visit(browser, site, 320, 800)
    receipt = page.locator(".receipt")
    box(page).fill(json.dumps(MANY, indent=2))
    settled(page)
    more = receipt.get_by_role("button", name="+3 more")
    more.focus()
    page.keyboard.press("Enter")
    chips = receipt.get_by_role("toolbar", name="Fields read").get_by_role("button")
    expect(chips).to_have_count(8)
    expect(chips.nth(5)).to_be_focused()
    band = receipt.locator(".alert").first
    clamp = band.locator(".band-more")
    expect(clamp).to_have_text("more")
    clamp.focus()
    page.keyboard.press("Enter")
    expect(clamp).to_have_attribute("aria-expanded", "true")
    band.locator("details.band-why > summary").focus()
    page.keyboard.press("Enter")
    expect(band.locator(".why")).to_be_visible()
    chips.nth(6).focus()
    page.keyboard.press("Escape")
    expect(band.locator(".why")).to_be_hidden()
    expect(clamp).to_have_attribute("aria-expanded", "false")
    expect(chips).to_have_count(6)
    expect(more).to_be_focused()
    # With nothing open, Esc changes nothing.
    page.keyboard.press("Escape")
    expect(more).to_be_focused()
    expect(chips).to_have_count(6)
    assert not problems, problems
    page.close()


CHECKS = (check_palette_instructions, check_palette_read_as, check_palette_inspects_into_the_hero,
          check_palette_inspects_in_place_elsewhere, check_turn_off_slash, check_palette_actions_fit,
          check_dialog_escape_undoes_first, check_escape_closes_what_the_receipt_opened)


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
