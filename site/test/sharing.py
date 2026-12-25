"""What a receipt gives away: the Code tab's call, in the language Install shows, written with a response's own codes only
when they decide as the response did, Copy link, whose link holds field names and catalog codes only and opens the same
receipt, and Copy note, which writes the receipt and its link as a note. The page's address never changes. In a browser
against the built site."""

from html import unescape
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from threading import Thread
import traceback

from playwright.sync_api import expect, sync_playwright

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from browser import BASE, BUILD, CLIPBOARD, ENGINE, launch, Pages, started  # noqa: E402
from inspector import BRAINTREE, clipboard, literals_of, paste, response_literals, settled, show, watch  # noqa: E402
from leaks import leaks, RESPONSES, unfold  # noqa: E402
from receipt import ATTEMPTS, real_paste  # noqa: E402

KEPT = "JSON.stringify([{...localStorage}, {...sessionStorage}, document.cookie])"
EMPTY = '[{},{},""]'
WAITING = "CLI and MCP snippets show here once the published package can run decide."
LANGUAGES = ("JavaScript", "Python", "PHP")
# How each language's call passes a response it does not write out: the caller's own variable.
BODY = {"JavaScript": "response: body,", "Python": '"response": body,', "PHP": "'response' => $body,"}
# The strings every snippet holds whatever it decides: the package, the call's own keys and PHP's autoloader.
TEMPLATE = {"@pwngh/decline", "processor", "operation", "response", "/vendor/autoload.php", "\\n"}
# A Braintree decline whose three fields are catalog codes, beside a customer's email address.
CODES = {"status": "processor_declined", "processorResponseCode": "2001", "merchantAdviceCode": "21"}
EMAIL = "ada.quillfeather@example.com"


def kept(choice):
    """What storage holds once a visitor has picked a language, and nothing else."""
    return '[{"decline:language":"%s"},{},""]' % choice


def install_tab(page):
    """The language the homepage's install tabs show."""
    return page.locator("#install .radio-tabs > input:checked + label")


def languages(page):
    return page.locator(".receipt-panel").get_by_role("group", name="Language")


def code_of(page, language):
    """The Code tab's snippet in a language, once its button is pressed."""
    languages(page).get_by_role("button", name=language).click()
    expect(languages(page).get_by_role("button", name=language)).to_have_attribute("aria-pressed", "true")
    return page.locator(".receipt-panel pre code").text_content()


def homepage(browser, site, address="", **options):
    context = browser.new_context(**options)
    page = context.new_page()
    problems = watch(page, site)
    page.goto(site + address)
    started(page)
    return context, page, problems


def check_code_tab_follows_install(browser, site):
    """The Code tab shows the language Install shows, and a press in it checks Install's radio. CLI and MCP have no
    snippet yet, so the Code tab keeps the last of JavaScript, Python and PHP and says why. Nothing is kept before a
    pick, and a pick keeps only the language: never CLI or MCP, which the homepage shows without keeping."""
    context, page, problems = homepage(browser, site)
    show(page, "Code")
    pressed = languages(page).locator("[aria-pressed=true]")
    waiting = page.locator(".receipt-panel").get_by_text(WAITING, exact=True)
    expect(pressed).to_have_text("JavaScript")
    expect(waiting).to_have_count(0)
    assert page.evaluate(KEPT) == EMPTY

    page.locator("#install label", has_text="Python").click()
    expect(pressed).to_have_text("Python")
    assert page.evaluate(KEPT) == kept("Python")

    languages(page).get_by_role("button", name="PHP").click()
    expect(install_tab(page)).to_have_text("PHP")
    expect(page.locator("#install .radio-panel:visible")).to_contain_text("composer require pwngh/decline")
    assert page.evaluate(KEPT) == kept("PHP")

    for choice in ("CLI", "MCP"):
        page.locator("#install label", has_text=choice).click()
        expect(install_tab(page)).to_have_text(choice)
        expect(pressed).to_have_text("PHP")
        expect(waiting).to_be_visible()
        assert page.evaluate(KEPT) == kept("PHP")
    buttons = languages(page).get_by_role("button")
    expect(buttons).to_have_text(list(LANGUAGES))
    for button, on in zip(buttons.all(), ("false", "false", "true")):
        expect(button).to_have_attribute("aria-pressed", on)

    # A press in the Code tab picks for Install too, and the line goes.
    languages(page).get_by_role("button", name="JavaScript").click()
    expect(install_tab(page)).to_have_text("JavaScript")
    expect(waiting).to_have_count(0)
    assert page.evaluate(KEPT) == kept("JavaScript")

    # MCP was shown and never kept, so the next visit opens on the last pick.
    page.locator("#install label", has_text="MCP").click()
    expect(install_tab(page)).to_have_text("MCP")
    page.reload()
    started(page)
    expect(install_tab(page)).to_have_text("JavaScript")
    assert page.evaluate(KEPT) == kept("JavaScript")
    assert context.cookies() == []
    assert not problems, problems
    context.close()


def check_reproduction_fallback(browser, site):
    """A response whose codes decide as it did is written into the call. A form, XML, and a response with a value the
    library does not accept are not: the call reads the caller's own body."""
    context, page, problems = homepage(browser, site)
    paste(page, json.dumps(CODES, indent=2), "braintree transaction")
    show(page, "Code")
    for language in LANGUAGES:
        code = code_of(page, language)
        assert "body" not in code and "2001" in code, code
    for text, operation in (("response=3&responsetext=Stop+Recurring&response_code=262", "nmi payment"),
                            ("<txn><ssl_result>1</ssl_result></txn>", "elavon sale"),
                            # Its cvvResponseCode is no code the library accepts, so no smaller response decides the same.
                            (json.dumps(BRAINTREE, indent=2), "braintree transaction")):
        paste(page, text, operation)
        show(page, "Code")
        for language in LANGUAGES:
            code = code_of(page, language)
            assert BODY[language] in code, (operation, code)
            assert not response_literals(code, language), code
    assert not problems, problems
    context.close()


def check_reproduction_leaves_out_identifiers(browser, site):
    """A token where a code belongs, or a name where a status belongs, is never written into the call, so the call
    reads the caller's own body. With a code in its place, the same response is written out."""
    context, page, problems = homepage(browser, site)
    for private, plain, operation, secret in (
            ({"error": {"type": "card_error", "code": "tok_private_test", "decline_code": "lost_card"}},
             {"error": {"type": "card_error", "code": "card_declined", "decline_code": "lost_card"}}, "stripe error",
             "tok_private_test"),
            ({"approved": False, "status": "Ada Quillfeather", "response_code": "20051"},
             {"approved": False, "status": "Declined", "response_code": "20051"}, "checkout.com payment", "Quillfeather")):
        paste(page, json.dumps(plain, indent=2), operation)
        show(page, "Code")
        for language in LANGUAGES:
            code = code_of(page, language)
            assert "body" not in code and response_literals(code, language), code
        paste(page, json.dumps(private, indent=2), operation)
        show(page, "Code")
        for language in LANGUAGES:
            code = code_of(page, language)
            assert BODY[language] in code, code
            assert secret.lower() not in code.lower(), code
        assert secret.lower() not in page.locator(".receipt-panel").inner_text().lower()
    assert not problems, problems
    context.close()


def check_code_tab_inlines_only_codes(browser, site):
    """A Braintree decline beside a customer's email address: each language's call holds the decline's three fields and
    their codes, every other string in it is a field name, processor, operation or code from the JSON tab's result,
    and the email address is in none of them."""
    context, page, problems = homepage(browser, site, **CLIPBOARD)
    paste(page, json.dumps({**CODES, "customer": {"email": EMAIL}}, indent=2), "braintree transaction")
    show(page, "JSON")
    page.get_by_role("radio", name="Raw").check()
    allowed = literals_of(json.loads(page.locator(".receipt-panel pre code").inner_text()))
    show(page, "Code")
    panel = page.locator(".receipt-panel")
    for language in LANGUAGES:
        code_of(page, language)
        panel.get_by_role("button", name=f"Copy {language}").click()
        expect(panel.get_by_text(f"{language} copied.", exact=True)).to_be_visible()
        copied = clipboard(page)
        assert sorted(response_literals(copied, language)) == sorted(sum(CODES.items(), ())), copied
        quote = "'" if language == "PHP" else '"'
        strings = {text[1:-1] for text in re.findall(rf"{quote}(?:[^{quote}\\\n]|\\.)*{quote}", copied)}
        assert strings - TEMPLATE <= allowed, (strings - TEMPLATE - allowed, copied)
        assert "quillfeather" not in copied.lower() and "customer" not in copied, copied
    assert not problems, problems
    context.close()


def check_code_tab_names_the_release(browser, site):
    """Under a call that reads a field added in a later release, the Code tab names that release. The first example
    reads none."""
    context, page, problems = homepage(browser, site)
    version = page.locator(".receipt-panel .receipt-version")
    show(page, "Code")
    expect(page.locator(".receipt-panel .receipt-warning")).to_be_visible()
    expect(version).to_have_count(0)
    paste(page, json.dumps({"approved": False, "status": "Declined", "response_code": "20051",
                            "processing": {"recommendation_code": "03"}}, indent=2), "checkout.com payment")
    show(page, "Code")
    expect(version).to_have_text("This advice requires decline 0.74.0 or later. Check the installed dataVersion.")
    show(page, "Summary")
    expect(version).to_have_count(0)
    assert not problems, problems
    context.close()


# A receipt's link (8.1 of the homepage spec): the provider, then an operation with its fields or an API with its rows,
# each field with a catalog code, then the tab and the catalog's version. encodeURIComponent leaves letters, digits and
# -_.!~*'() as they are.
ITEM = r"[\w.!~*'()%-]+:[\w.!~*'()%-]+(?::\d{1,3})?"
LINK = re.compile(rf"#receipt=1&p=[\w.%-]+&(?:o=\w+(?:&f={ITEM})+|a=[\w.%-]+(?:&r={ITEM})+(?:&u=1)?)&t=(?:summary|json|code)"
                  r"&c=[A-Za-z0-9.-]{1,16}")
COPIED = "Link copied. It holds field names and catalog codes only."
NO_LINK = "Nothing in this receipt has a catalog code to link to."
BAD = "This link could not be read. It may be cut off or belong to another catalog."
NEWER = "This link needs a newer version of this page."
VERSION = json.loads((BUILD / "catalog.json").read_text(encoding="utf-8"))["dataVersion"]
# The first example's link, and its codes as the box shows them.
EXAMPLE = f"#receipt=1&p=braintree&o=transaction&f=processorResponseCode:2001&f=merchantAdviceCode:21&t=summary&c={VERSION}"
EXAMPLE_TEXT = json.dumps({"processorResponseCode": "2001", "merchantAdviceCode": "21"}, indent=2)
WEBHOOK = (Path(__file__).resolve().parent / "fixtures/braintree-webhook.json").read_text(encoding="utf-8")
# The webhook's link: the transaction its subject holds, by its seven codes, the primary first, then the stop, then the
# rest. And its codes as the box shows them.
WEBHOOK_ITEMS = (("processorResponseCode", "2001"), ("merchantAdviceCode", "21"), ("status", "processor_declined"),
                 ("processorResponseType", "soft_declined"), ("avsPostalCodeResponseCode", "M"),
                 ("avsStreetAddressResponseCode", "M"), ("cvvResponseCode", "M"))
WEBHOOK_LINK = ("#receipt=1&p=braintree&o=transaction" + "".join(f"&f={field}:{code}" for field, code in WEBHOOK_ITEMS)
                + f"&t=summary&c={VERSION}")
WEBHOOK_TEXT = json.dumps(dict(WEBHOOK_ITEMS), indent=2)
# What would say where a read sat in the text: the keys around it, a path or an index, a line or a column.
PLACES = re.compile(r"subject|subscription|transactions|customer|attempts|\$|%24|\[|%5B|\bline\b|\bcolumn\b", re.I)
# What would say where a read sat in a note, whose catalog text has words of its own: the receipt's line on where it was
# read, a path or an index, a line or a column.
NOTE_PLACES = re.compile(r"Read from|\$\.|\[\d|\bline \d|\bcolumn \d")
ADDRESS = "[location.href, history.length, document.title]"


def receipt(scope):
    return scope.locator(".receipt")


def box(scope):
    return scope.get_by_role("textbox", name="Response, field or code")


def notice(page):
    return page.locator(".inspector-output > .copy-notice")


def copy_link(page):
    """Press Copy link and return what it copied. A notice says it was copied, so the last one must go first: a notice
    shows once the link is on the clipboard."""
    expect(notice(page)).to_have_text("", timeout=5000)
    receipt(page).get_by_role("button", name="Copy link").click()
    expect(notice(page)).to_contain_text(COPIED)
    return clipboard(page)


NOTED = "Note copied."


def copy_note(page):
    """Press Copy note and return the text it copied, once the last notice has gone."""
    expect(notice(page)).to_have_text("", timeout=5000)
    receipt(page).get_by_role("button", name="Copy note").click()
    expect(notice(page)).to_have_text(NOTED)
    return clipboard(page)


def note_html(page):
    """The HTML beside the text Copy note wrote, where the browser lets the page read it back, or nothing."""
    return page.evaluate("""async () => {
        try {
            for (const item of await navigator.clipboard.read()) {
                if (item.types.includes("text/html")) return await (await item.getType("text/html")).text();
            }
        } catch {}
        return "";
    }""")


def html_text(html):
    """The text of HTML read back from the clipboard, without its markup, its head or the spaces a browser adds."""
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]*>", "", re.sub(r"<head>.*?</head>", "", html, flags=re.S)))).strip()


def detect(page):
    """Put the operation menu back on detecting, after an example or a list of operations set it."""
    menu = page.get_by_role("combobox", name="Provider and operation")
    if menu.input_value():
        menu.select_option("")


def first_reading(page):
    """Wait for the reading. A response that fits more than one operation is read with the first, and a list of fields
    gives the first field's decision."""
    settled(page)
    for choices in (page.locator(".operations button"), page.locator(".matches li button")):
        if not receipt(page).count() and choices.count():
            choices.first.click()
            settled(page)
    expect(receipt(page)).to_be_visible()


def pick_braintree_21(page):
    """Type 21 and pick Braintree's merchantAdviceCode."""
    detect(page)
    paste(page, "21")
    page.locator(".matches li").filter(has_text="Braintree").filter(has_text="merchantAdviceCode").get_by_role("button").click()
    settled(page)


def shown_leaks(page):
    """The personal details in the output with all of it shown, in any status, in any link's address or in the title."""
    output = page.locator(".inspector-output")
    unfold(output)
    shown = [output.inner_text(), *page.get_by_role("status").all_inner_texts(), page.title(),
             *page.locator("[href]").evaluate_all("links => links.map((link) => link.href)")]
    return leaks(" ".join(shown))


def scrub(page, on):
    """Turn Scrub PII on or off. It shows once the box holds the person's own text."""
    switch = page.get_by_role("switch", name="Scrub PII")
    if switch.get_attribute("aria-checked") != on:
        switch.click()
    expect(switch).to_have_attribute("aria-checked", on)


def check_copy_link_codes_only(browser, site):
    """Copy link holds the provider, the operation or API, field names with their catalog codes, the tab and the
    catalog version, and nothing else pasted: not for any response with personal details, an email used as a key or a
    name used as a plan, with Scrub PII on or off. The webhook links the transaction its subject holds by its codes, and
    not where it sat. A typed code and the field picked for it give a link to that row. The link names the tab open at
    the press, and the notice says what it holds."""
    # Without smooth scrolling, the scroll that brings each new result into view cannot move a button under a click.
    context, page, problems = homepage(browser, site, reduced_motion="reduce", **CLIPBOARD)
    texts = {**{what: json.dumps(response, indent=2) for what, response in RESPONSES.items()},
             "An email as a key": json.dumps({**CODES, "subscribers": {EMAIL: {"plan": "quillfeather"}}}, indent=2)}
    for on in ("true", "false"):
        for what, text in texts.items():
            detect(page)
            real_paste(page, text)
            first_reading(page)
            scrub(page, on)
            link = copy_link(page)
            assert link.startswith(site) and LINK.fullmatch(link[len(site):]), (what, on, link)
            assert not leaks(link) and "quillfeather" not in link.lower(), (what, on, link)
            expect(notice(page)).to_have_text(re.compile("^" + re.escape(COPIED) + r"( \d+ fields? without a catalog entry (is|are) left out\.)?$"))
    detect(page)
    real_paste(page, WEBHOOK)
    settled(page)
    assert copy_link(page) == site + WEBHOOK_LINK

    # A receipt with no catalog code has nothing to link to.
    paste(page, '{"processorResponseCode": "zq7v"}', "braintree transaction")
    button = receipt(page).get_by_role("button", name="Copy link")
    expect(button).to_be_disabled()
    expect(button).to_have_attribute("title", NO_LINK)

    pick_braintree_21(page)
    assert copy_link(page) == f"{site}#receipt=1&p=braintree&a=node&r=merchantAdviceCode:21&t=summary&c={VERSION}"
    expect(notice(page)).to_have_text(COPIED)
    show(page, "JSON")
    assert copy_link(page) == f"{site}#receipt=1&p=braintree&a=node&r=merchantAdviceCode:21&t=json&c={VERSION}"

    # The first example decides from its two codes alone, so its link names the operation.
    page.get_by_role("group", name="Examples").get_by_role("button").filter(has_text="Braintree").click()
    show(page, "Summary")
    assert copy_link(page) == site + EXAMPLE
    assert not problems, problems
    context.close()


def check_copy_note(browser, site):
    """Copy note writes the first example as the note the spec gives, word for word, with the next step the receipt
    shows and the link Copy link writes, and as HTML that quotes its band and marks its codes. A typed code's picked field
    gives a note headed by that field's outcome, whose link names the row and the tab open at the press."""
    context, page, problems = homepage(browser, site, **CLIPBOARD)
    expect(receipt(page).get_by_role("button", name="Copy note")).to_have_attribute("title", "Copy as Markdown or Slack note")
    step = receipt(page).locator(".next > p").inner_text()
    assert step == "Contact the customer about the payment or authorization.", step
    note = copy_note(page)
    assert note == "\n".join([
        "Insufficient funds · `2001` · Braintree / transaction",
        "> STOP_RECURRING · `21` (adds to `2001`, from `merchantAdviceCode`): Stop the recurring payment covered by this "
        "Mastercard instruction. Identify the corresponding billing arrangement before changing its scheduled payments.",
        f"Next step: {step}",
        "Read: `processorResponseCode` 2001 (insufficient_funds), `merchantAdviceCode` 21 (payment_stopped)",
        f"decline {VERSION} · {site}{EXAMPLE}",
    ]), note
    # A browser can restyle HTML it reads back, so its text is compared, with each code marked and the band quoted.
    # Firefox may not let a page read HTML back.
    html = note_html(page)
    assert html or ENGINE == "firefox", "Copy note wrote no HTML"
    if html:
        assert re.search(r"<blockquote[\s>]", html) and len(re.findall(r"<code[\s>]", html)) == 6, html
        assert html_text(html) == re.sub(r"\s+", " ", "".join(line.removeprefix("> ") for line in note.split("\n")).replace("`", "")), html

    pick_braintree_21(page)
    lines = copy_note(page).split("\n")
    assert lines[0] == "Payment stopped · `21` · Braintree · node / merchantAdviceCode", lines
    assert lines[-1] == f"decline {VERSION} · {site}#receipt=1&p=braintree&a=node&r=merchantAdviceCode:21&t=summary&c={VERSION}", lines
    show(page, "Code")
    assert copy_note(page).endswith(f"&r=merchantAdviceCode:21&t=code&c={VERSION}")
    assert not problems, problems
    context.close()


def check_note_holds_no_secrets(browser, site):
    """Copy note holds catalog text, field names and catalog codes only. For the webhook and every response with personal
    details, with Scrub PII on or off, neither its text nor its HTML holds any of them, and a field read without a
    catalog code is named without its value."""
    context, page, problems = homepage(browser, site, reduced_motion="reduce", **CLIPBOARD)
    texts = {"Braintree webhook": WEBHOOK, **{what: json.dumps(response, indent=2) for what, response in RESPONSES.items()}}
    for on in ("true", "false"):
        for what, text in texts.items():
            detect(page)
            real_paste(page, text)
            first_reading(page)
            scrub(page, on)
            note = copy_note(page)
            html = note_html(page)
            assert not leaks(note) and not leaks(html), (what, on, note, html)
            if what == "Stripe code holding a token":
                assert "`error.code` (a value not in the catalog)" in note, note
    assert not problems, problems
    context.close()


def check_receipt_link_loads(browser, site):
    """A fresh page opened from the first example's link shows the example's heading and bands, as a shared link, on
    the link's tab, with the link's codes in the box and the receipt focused. A link made with another catalog says so.
    A link to a catalog row reads that row with its code in the box, and one to several rows lists them with the first
    read and the box empty."""
    context, page, problems = homepage(browser, site)
    heading = receipt(page).locator(".outcome :is(h2, h3)").inner_text()
    bands = receipt(page).locator(".alert b").all_inner_texts()
    assert heading and bands, (heading, bands)
    context.close()
    for tab in ("Summary", "JSON", "Code"):
        context, page, problems = homepage(browser, site, EXAMPLE.replace("t=summary", f"t={tab.lower()}"))
        expect(receipt(page).locator(".ticket span")).to_have_text("Shared link")
        expect(receipt(page).locator(".outcome :is(h2, h3)")).to_have_text(heading)
        expect(receipt(page).locator(".alert b")).to_have_text(bands)
        expect(receipt(page).get_by_role("tab", selected=True)).to_have_text(tab)
        expect(box(page)).to_have_value(EXAMPLE_TEXT)
        expect(page.locator(".inspector-status")).to_have_text(re.compile(r"^Shared link\. "))
        expect(receipt(page).locator(".receipt-note")).to_have_count(0)
        expect(receipt(page)).to_be_focused()
        assert page.evaluate(ADDRESS)[0] == site + EXAMPLE.replace("t=summary", f"t={tab.lower()}")
        assert not problems, problems
        context.close()
    context, page, problems = homepage(browser, site, EXAMPLE.replace(f"c={VERSION}", "c=0.1.0"))
    expect(receipt(page).locator(".receipt-note")).to_have_text("Made with catalog 0.1.0; read here with this page's catalog.")
    assert not problems, problems
    context.close()
    # A link to a row reads that row with its code in the box, and a link to several rows lists them with the first read.
    context, page, problems = homepage(browser, site, f"#receipt=1&p=braintree&a=node&r=merchantAdviceCode:21&c={VERSION}")
    expect(receipt(page).locator(".ticket span")).to_have_text("Shared link")
    expect(page.locator(".matched")).to_contain_text("merchantAdviceCode 21")
    expect(box(page)).to_have_value("21")
    context.close()
    rows = f"#receipt=1&p=braintree&a=node&r=processorResponseCode:2001&r=merchantAdviceCode:21&c={VERSION}"
    context, page, problems = homepage(browser, site, rows)
    expect(page.locator(".matches li button")).to_have_count(2)
    expect(page.locator(".matches li button").first).to_have_attribute("aria-pressed", "true")
    expect(receipt(page).locator(".ticket span")).to_have_text("node / processorResponseCode")
    expect(box(page)).to_have_value("")
    assert not problems, problems
    context.close()


def check_receipt_link_rejects_junk(browser, site):
    """A field no binding names, a code the catalog lacks, a link longer than 2,048 characters and a newer link each
    say why, and nothing from them reaches the box, which keeps the first example."""
    links = (("#receipt=1&p=braintree&o=transaction&f=cardholderName:Ada&t=summary", BAD),
             ("#receipt=1&p=braintree&o=transaction&f=processorResponseCode:9999&t=summary", BAD),
             ("#receipt=1&p=braintree&o=transaction&f=processorResponseCode:2001&x=" + "a" * 2048, BAD),
             ("#receipt=2&p=braintree&o=transaction&f=processorResponseCode:2001", NEWER))
    for link, message in links:
        context, page, problems = homepage(browser, site, link)
        expect(page.locator(".inspector-status")).to_have_text(message)
        expect(receipt(page)).to_have_count(0)
        expect(box(page)).to_have_value(EXAMPLE_TEXT)
        assert not problems, problems
        context.close()


def check_address_never_changes(browser, site):
    """With Scrub PII off, pasting, typing, picking, closing brackets, switching tabs and copying a link or a note change
    neither the address, the history nor the title, and keep nothing in storage or cookies. Nor do the switch and the
    box's view radios."""
    context, page, problems = homepage(browser, site, **CLIPBOARD)
    start = page.evaluate(ADDRESS)
    assert start[0] == site, start

    def unchanged(after):
        assert page.evaluate(ADDRESS) == start, after
        assert page.evaluate(KEPT) == EMPTY, after
        assert context.cookies() == [], after

    real_paste(page, json.dumps(RESPONSES["Braintree sale result"], indent=2))
    settled(page)
    unchanged("paste")
    scrub(page, "false")
    unchanged("scrub off")
    page.get_by_role("radio", name="Full payload").check()
    unchanged("full payload")
    box(page).press("End")
    page.keyboard.type(" ")
    settled(page)
    unchanged("type")
    pick_braintree_21(page)
    unchanged("pick")
    paste(page, '{\n  "status": "processor_declined",\n  "processorResponseCode": "2001",\n  "customer": {"email": "%s"' % EMAIL)
    page.get_by_role("button", name="Close 2 brackets and read").click()
    settled(page)
    expect(receipt(page)).to_be_visible()
    unchanged("close")
    for tab in ("JSON", "Code", "Summary"):
        show(page, tab)
        unchanged(tab)
    copy_link(page)
    unchanged("copy link")
    copy_note(page)
    unchanged("copy note")
    assert not problems, problems
    context.close()


def check_receipt_link_elsewhere_opens_the_dialog(browser, site):
    """Off the homepage, a receipt's link opens search's inspector with the shared receipt and its codes in the box."""
    context, page, problems = homepage(browser, site, "docs/" + EXAMPLE)
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading", name="Inspect a response")).to_be_visible()
    expect(receipt(dialog).locator(".ticket span")).to_have_text("Shared link")
    expect(receipt(dialog).locator(".outcome :is(h2, h3)")).to_have_text("Insufficient funds")
    expect(box(dialog)).to_have_value(EXAMPLE_TEXT)
    assert page.evaluate(ADDRESS)[0] == site + "docs/" + EXAMPLE
    assert not problems, problems
    context.close()


def check_receipt_link_after_back_forward(browser, site):
    """A page opened from a link and left shows the link's receipt again when it comes back, and not a response pasted
    before leaving. Under Playwright only Chromium keeps the page in the back-forward cache, and the others load it again."""
    context, page, problems = homepage(browser, site, EXAMPLE)
    scope = receipt(page).locator(".ticket span")
    expect(scope).to_have_text("Shared link")
    real_paste(page, json.dumps(RESPONSES["Checkout.com decline"], indent=2))
    settled(page)
    expect(scope).not_to_have_text("Shared link")
    page.evaluate("window.keptInCache = true")
    # Leave by a link, as a visitor does. Left with the box focused, as page.goto leaves it, Chromium sometimes drops
    # the page from the cache on the way out (IgnoreEventAndEvict).
    page.get_by_role("navigation", name="Main").get_by_role("link", name="Docs").click()
    page.wait_for_url(site + "docs/")
    started(page)
    # A page from the back-forward cache fires no load event.
    page.go_back(wait_until="commit")
    expect(page).to_have_url(site + EXAMPLE)
    if ENGINE == "chromium":
        assert page.evaluate("window.keptInCache === true"), "The page did not come back from the back-forward cache"
    started(page)
    expect(scope).to_have_text("Shared link")
    expect(box(page)).to_have_value(EXAMPLE_TEXT)
    assert not problems, problems
    context.close()


def check_shown_holds_no_secrets(browser, site):
    """For every response with personal details, pasted as a browser pastes, then with every panel open and every "more"
    pressed, and again on the page its link opens: no detail in the output, any status, any link's address or the
    title. A phone's width cuts bands short, so their "more" shows."""
    context, page, problems = homepage(browser, site, viewport={"width": 390, "height": 844}, **CLIPBOARD)
    unresolved = []
    for what, response in RESPONSES.items():
        detect(page)
        real_paste(page, json.dumps(response, indent=2))
        first_reading(page)
        found = shown_leaks(page)
        assert not found, (what, found)
        if receipt(page).get_by_role("button", name="Copy link").is_disabled():
            continue
        opened = context.new_page()
        seen = watch(opened, site)
        opened.goto(copy_link(page))
        started(opened)
        # The link's receipt, or the first of its rows, takes the example's place. A response with no resolved outcome
        # opens as its rows, with none picked.
        if "&u=1&" in opened.url:
            expect(opened.locator(".matches > p")).to_have_text(re.compile("^The shared response had no resolved outcome"))
            expect(receipt(opened)).to_have_count(0)
            expect(opened.locator(".matches [aria-pressed=true]")).to_have_count(0)
            unresolved.append(what)
        else:
            expect(receipt(opened).locator(".ticket span")).to_have_text(re.compile(r"^(Shared link|.+ / .+)$"))
        settled(opened)
        found = shown_leaks(opened)
        assert not found, (what, "opened from its link", found)
        assert not seen, seen
        opened.close()
    assert unresolved, "no response here was unresolved"
    assert not problems, problems
    context.close()


def check_webhook_link_opens_its_transaction(browser, site):
    """The webhook's link opens the receipt of the transaction its subject holds: the same decide() result, as a shared
    link, with the transaction's codes in the box and nothing else from the webhook, not even where the transaction
    sat."""
    context, page, problems = homepage(browser, site, **CLIPBOARD)
    real_paste(page, WEBHOOK)
    settled(page)
    expect(receipt(page).locator(".ticket span")).to_have_text("Detected · transaction")
    link = copy_link(page)
    assert link == site + WEBHOOK_LINK and not PLACES.search(link), link
    show(page, "JSON")
    page.get_by_role("radio", name="Raw").check()
    result = page.locator(".receipt-panel pre code").inner_text()
    assert '"merchantAdviceCode"' in result, result
    opened = context.new_page()
    seen = watch(opened, site)
    opened.goto(link)
    started(opened)
    expect(receipt(opened).locator(".ticket span")).to_have_text("Shared link")
    expect(receipt(opened).locator(".outcome :is(h2, h3)")).to_have_text("Insufficient funds")
    expect(receipt(opened).locator(".alert b")).to_have_text(["STOP_RECURRING · 21"])
    expect(receipt(opened).locator(".receipt-note")).to_have_count(0)
    expect(box(opened)).to_have_value(WEBHOOK_TEXT)
    show(opened, "JSON")
    opened.get_by_role("radio", name="Raw").check()
    assert opened.locator(".receipt-panel pre code").inner_text() == result
    shown = " ".join((opened.locator(".inspector-output").inner_text(), *opened.get_by_role("status").all_inner_texts()))
    for word in ("subject", "subscription", "transactions", "Marisol", "brindlewick", "sub_9qk2"):
        assert word not in shown, (word, shown)
    assert not seen, seen
    assert not problems, problems
    context.close()


def check_copy_link_on_events_and_parts(browser, site):
    """Copy link on an event links the event shown, and on a part the object read, each by that decision's codes alone:
    no other event's, and not the path, line or column it was read from."""
    context, page, problems = homepage(browser, site, **CLIPBOARD)

    def braintree(code, stop=""):
        return (f"{site}#receipt=1&p=braintree&o=transaction&f=processorResponseCode:{code}{stop}"
                f"&f=status:processor_declined&t=summary&c={VERSION}")

    links = [braintree("2001", "&f=merchantAdviceCode:21"), braintree("2000"), braintree("2046"), braintree("2001")]
    radios = receipt(page).get_by_role("radiogroup", name="Events").get_by_role("radio")

    def copied(event):
        radios.nth(event).click()
        expect(radios.nth(event)).to_have_attribute("aria-checked", "true")
        link = copy_link(page)
        assert not PLACES.search(link), link
        return link

    detect(page)
    paste(page, json.dumps(ATTEMPTS, indent=2))
    expect(radios).to_have_count(4)
    assert [copied(event) for event in (1, 3, 0)] == [links[1], links[3], links[0]]

    record = json.dumps({"customer": {"email": EMAIL}, "attempts": ATTEMPTS}, indent=2)
    offers = page.locator(".nested-offer").get_by_role("button")
    paste(page, record)
    expect(offers.last).to_have_text("Read all 4 as events")
    offers.nth(1).click()
    settled(page)
    expect(receipt(page).locator(".ticket span")).to_have_text("Part · transaction")
    link = copy_link(page)
    assert link == links[1] and not PLACES.search(link), link

    paste(page, "")
    paste(page, record)
    offers.last.click()
    settled(page)
    expect(radios).to_have_count(4)
    assert [copied(event) for event in (2, 0)] == [links[2], links[0]]
    assert not problems, problems
    context.close()


def check_copy_note_on_events_and_parts(browser, site):
    """Copy note on an event writes the note of the event shown, and on a part or the webhook the note of the object
    read: the note each has when pasted alone, whose link is the one Copy link writes for it, and nothing that says
    where it was read from, no path, line or column. An event with no catalog code has its note too, without a link."""
    context, page, problems = homepage(browser, site, **CLIPBOARD)
    attempts = [ATTEMPTS[0], ATTEMPTS[1], {"processorResponseCode": "zq7v"}]
    alone = []
    for attempt in attempts:
        paste(page, json.dumps(attempt, indent=2), "braintree transaction")
        alone.append(copy_note(page))
    assert alone[2] == "\n".join(["Invalid for this field · Braintree / transaction",
                                  "Read: `processorResponseCode` (a value the library does not accept)",
                                  f"decline {VERSION}"]), alone

    radios = receipt(page).get_by_role("radiogroup", name="Events").get_by_role("radio")
    paste(page, json.dumps(attempts, indent=2), "braintree transaction")
    expect(radios).to_have_count(3)
    for event in (1, 2, 0):
        radios.nth(event).click()
        expect(radios.nth(event)).to_have_attribute("aria-checked", "true")
        note = copy_note(page)
        assert note == alone[event] and not NOTE_PLACES.search(note), (event, note)
        if event != 2:
            assert note.endswith(f"decline {VERSION} · {copy_link(page)}"), (event, note)

    detect(page)
    paste(page, json.dumps({"customer": {"email": EMAIL}, "attempts": ATTEMPTS}, indent=2))
    page.locator(".nested-offer").get_by_role("button").nth(1).click()
    settled(page)
    expect(receipt(page).locator(".ticket span")).to_have_text("Part · transaction")
    note = copy_note(page)
    assert note == alone[1] and not NOTE_PLACES.search(note), note

    paste(page, WEBHOOK_TEXT, "braintree transaction")
    transaction = copy_note(page)
    detect(page)
    real_paste(page, WEBHOOK)
    settled(page)
    expect(receipt(page).locator(".ticket span")).to_have_text("Detected · transaction")
    note = copy_note(page)
    assert note == transaction and note.endswith(f"decline {VERSION} · {site}{WEBHOOK_LINK}"), note
    assert not NOTE_PLACES.search(note), note
    assert not problems, problems
    context.close()


CHECKS = (check_code_tab_follows_install, check_reproduction_fallback, check_reproduction_leaves_out_identifiers,
          check_code_tab_inlines_only_codes, check_code_tab_names_the_release, check_copy_link_codes_only,
          check_webhook_link_opens_its_transaction, check_copy_link_on_events_and_parts,
          check_copy_note_on_events_and_parts, check_copy_note, check_note_holds_no_secrets, check_receipt_link_loads,
          check_receipt_link_rejects_junk, check_address_never_changes, check_receipt_link_elsewhere_opens_the_dialog,
          check_receipt_link_after_back_forward, check_shown_holds_no_secrets)


def main():
    ThreadingHTTPServer.request_queue_size = 128
    failed = []
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        with sync_playwright() as driver:
            # Playwright turns off the back-forward cache, which a page opened from a link must come back from. Chromium's
            # headless shell restores no page from that cache, so this runs the full browser, as search.py does.
            full = {"channel": "chromium", "ignore_default_args": ["--disable-back-forward-cache"]}
            browser = launch(driver, **(full if ENGINE == "chromium" else {}))
            for check in CHECKS:
                name = check.__name__.replace("_", " ")
                try:
                    check(browser, site)
                except Exception:
                    traceback.print_exc()
                    print(name, "failed")
                    failed.append(name)
                else:
                    print(name, "passed")
            browser.close()
        server.shutdown()
    if failed:
        sys.exit(f"{len(failed)} of {len(CHECKS)} checks failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
