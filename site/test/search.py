"""Use code search on the built site in a browser. The published search, docs/search.js, sets what it must do."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from threading import Thread
import traceback
from urllib.parse import parse_qs, parse_qsl, quote, urlencode, urlsplit

from playwright.sync_api import expect, sync_playwright

# Run directly or through a launcher script, this file imports the helpers beside it and the library's Python client.
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2] / "clients/python")]
from browser import BASE, BUILD, CLIPBOARD, ENGINE, launch, Pages, problem, started, TAB  # noqa: E402
import decline  # noqa: E402  The library's own answer for each code.

INDEX = json.loads((BUILD / "search-index.json").read_text(encoding="utf-8"))
MARKER = "PRIVATE_SEARCH_TEXT_381"
# Codes from three providers, as the published comparison test picked them.
PICKS = (
    ("braintree", "node", "processorResponseCode", "2000"),
    ("stripe", "v1", "error.decline_code", "do_not_honor"),
    ("iso8583", "iso8583tool-spec87ascii", "39", "05"),
)
EMPTY = "Enter a code or meaning to search the catalog."


def row_id(*key):
    """The id of a code's row: its catalog key, escaped as the pages escape it."""
    return "code:" + ":".join(quote(part, safe="-_.~").replace("%", "~") for part in key)


def indexed_rows():
    """Every code in the index, in its order, with the values that search filters on."""
    rows = []
    for scope, entries in INDEX["entriesByScope"].items():
        processor, api, field = scope.split("|")
        name, path = INDEX["scopes"][scope]
        for code, reason, meaning, action, audience, kind, card in entries:
            rows.append({"name": name, "path": path, "processor": processor, "api": api, "field": field, "code": code,
                         "reason": reason, "meaning": meaning, "baseaction": action, "audience": audience,
                         "errorkind": kind, "cardstatus": card})
    return rows


ROWS = indexed_rows()
FILTER = re.compile(r"(?:^|\s)(processor|api|field|reason|baseAction|audience|errorKind|cardStatus):"
                    r'(?:"([^"]+)"|(\S+))', re.IGNORECASE)


def words(text):
    return re.sub(r"[_\s-]+", " ", text.lower()).strip()


def published(query):
    """What docs/search.js listed for a query: the rows in order, the warning above them and the query a link shares."""
    filters = []

    def take(match):
        filters.append((match[1].lower(), (match[2] or match[3]).lower()))
        return " "

    text = re.sub(r"""^(["'])(.*)\1$""", r"\2", FILTER.sub(take, query.strip()).strip())
    needle = words(text)

    def rank(row):
        code = row["code"]
        if not text or code == text:
            return 0
        if re.fullmatch(r"[+-]?[0-9]+", text):
            return None
        if code.lower() == text.lower():
            return 1
        if needle in (words(code), words(row["reason"])):
            return 2
        if words(code).startswith(needle):
            return 3
        if needle in words(row["reason"]) or needle in words(row["meaning"]):
            return 4
        return None

    ranked = []
    if filters or needle:
        for row in ROWS:
            if all(row[key].lower() == value for key, value in filters) and (position := rank(row)) is not None:
                ranked.append((position, row))
    ranked.sort(key=lambda pair: pair[0])
    found = [row for _, row in ranked]
    exact = [row for position, row in ranked if position < 2] if text else []
    warning = ""
    if len({row["reason"] for row in exact}) > 1:
        warning = "Meaning depends on the processor, API and field."
    elif len({row["baseaction"] for row in exact}) > 1:
        warning = "Same reason, different next steps."
    shared = ""
    sample = next((row for row in found if not text or needle in (words(row["code"]), words(row["reason"]))), None)
    if sample and not re.search(r"[\r\n\t]", text):
        terms = [f'{key}:"{sample[key]}"' if re.search(r"\s", sample[key]) else f"{key}:{sample[key]}"
                 for key, _ in filters]
        if text:
            terms.append(sample["code"] if words(sample["code"]) == needle else sample["reason"])
        shared = " ".join(terms)
    return found, warning, shared


def option_text(row):
    """A result's provider, API / field and code, as its option reads."""
    return f"{row['name']}{row['api']} / {row['field']}{row['code']}"


def provider(key):
    """The name and page of the provider whose catalog key this is."""
    return INDEX["scopes"]["|".join(key[:3])]


def chip(key):
    """A picked code's label when no other pick has the same provider and code."""
    return f"{provider(key)[0]} {key[3]} ×"


def counted(found):
    return f"{len(found)} result{'' if len(found) == 1 else 's'}" if found else "No matching codes."


def summary(site, processor, api, field, code):
    """The ticket line for a code: catalog values from the library, then the address of its row."""
    name, path = provider((processor, api, field))
    entry = decline.lookup({"processor": processor, "api": api, "field": field, "code": code})
    terms = [name, api, f"{field}={json.dumps(code, ensure_ascii=False)}", entry["reason"],
             f"Next step: {entry['baseAction']}", f"Error kind: {entry['errorKind']}"]
    if entry["cardStatus"] != "unknown":
        terms.append(f"Card status: {entry['cardStatus']}")
    return " · ".join([*terms, f"{site}{path}#{row_id(processor, api, field, code)}"])


def ready(page):
    """Wait until React runs the page and its effects have added the search shortcuts."""
    started(page)
    # The button shows once its effects have run, the shortcuts' among them.
    expect(page.locator(".search-trigger[data-ready]").first).to_be_attached()


def visit(page, url):
    page.goto(url)
    ready(page)


def loaded(page):
    """Wait until open search has its codes. In WebKit, a fill that lands as they arrive can be lost."""
    count = page.locator(".search-dialog .search-count")
    expect(count).to_be_attached()
    expect(count).not_to_have_text("Loading codes…")


def watch(page, site, *expected):
    """Collect console errors and warnings, page errors and requests to other servers, except expected messages."""
    problems = []
    page.on("console", lambda message: problems.append(message.text) if problem(message)
            and not any(text in message.text for text in expected) else None)
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("request", lambda request: None if request.url.startswith((site, "data:"))
            else problems.append(request.url))
    return problems


def index_requests(page):
    """Each request this page makes for the search index."""
    requests = []
    page.on("request", lambda request: requests.append(request) if request.url.endswith("/search-index.json") else None)
    return requests


def clipboard(page):
    return page.evaluate("navigator.clipboard.readText()")


def check_opening(browser, site):
    """The button, / and Ctrl or Cmd + K open search, but not while someone types in a field. Closing returns focus."""
    page = browser.new_page()
    problems = watch(page, site)
    visit(page, site + "providers/stripe/")
    button = page.get_by_role("button", name="Search codes", exact=True)
    dialog = page.get_by_role("dialog", name="Search codes")
    query = dialog.get_by_role("combobox", name="Code or meaning")
    expect(button).to_have_attribute("aria-haspopup", "dialog")
    # Letter case in a shortcut is the author's; the keys are what count.
    expect(button).to_have_attribute("aria-keyshortcuts", re.compile(r"^Control\+K Meta\+K /$", re.IGNORECASE))

    button.click()
    expect(query).to_be_focused()
    expect(query).to_have_attribute("aria-expanded", "false")
    expect(query).to_have_attribute("aria-autocomplete", "list")
    expect(query).to_have_attribute("aria-controls", "code-results")
    expect(dialog.get_by_role("listbox", name="Matching codes")).to_have_attribute("id", "code-results")
    expect(dialog.get_by_role("button", name="Filters")).to_have_attribute("aria-controls", "search-help")
    expect(dialog.locator(".search-count")).to_have_text(EMPTY)
    samples = dialog.locator(".search-samples button")
    expect(samples).to_have_text(["4", "2001", "R10", "do_not_honor"])
    expect(dialog.locator(".search-tip")).to_have_text("Use + Compare to select two or three codes.")
    expect(dialog.get_by_role("button", name="Copy search link")).to_have_count(0)
    for sample in ("4", "2001", "R10", "do_not_honor"):
        dialog.get_by_role("button", name=sample, exact=True).click()
        expect(query).to_have_value(sample)
        expect(query).to_be_focused()
        expect(dialog.locator(".search-count")).to_have_text(counted(published(sample)[0]))
        expect(dialog.locator(".search-tip")).to_have_text("Search runs in this tab.")
        expect(samples).to_have_count(0)
        query.fill("")
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(button).to_be_focused()

    # Opened from the page itself, search returns focus to its button.
    page.evaluate("document.activeElement.blur()")
    page.keyboard.press("/")
    expect(query).to_be_focused()
    expect(query).to_have_value("")
    dialog.get_by_role("button", name="Close search").click()
    expect(dialog).to_have_count(0)
    expect(button).to_be_focused()

    link = page.locator("tr[id] .row-link").first
    for keys in ("Control+K", "Meta+K"):
        link.focus()
        page.keyboard.press(keys)
        expect(query).to_be_focused()
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        expect(link).to_be_focused()

    # Keys typed into the page's own fields stay there.
    page_filter = page.get_by_role("searchbox", name="Filter codes or meanings")
    page_filter.click()
    for keys in ("/", "Control+K", "Meta+K"):
        page_filter.press(keys)
    expect(page_filter).to_be_focused()
    expect(page_filter).to_have_value("/")
    field = page.get_by_role("combobox", name="Response field")
    field.focus()
    field.press("/")
    expect(field).to_be_focused()
    expect(dialog).to_have_count(0)

    # Focus moved while the browser still holds the dialog's close event stays where it went.
    button.click()
    expect(query).to_be_focused()
    page.evaluate("""() => new Promise(resolve => {
        const dialog = document.querySelector("dialog[open]");
        dialog.addEventListener("close", () => resolve(), {once: true});
        dialog.querySelector(".search-close").click();
        document.querySelector("#sections a").focus();
    })""")
    expect(page.locator("#sections a").first).to_be_focused()
    assert not problems, problems
    page.close()


def check_button_words(browser, site):
    """The search button in the wide menu keeps its words together, with its shortcut at the far end."""
    page = browser.new_page(viewport={"width": 1280, "height": 800})
    problems = watch(page, site)
    visit(page, site + "docs/")
    space, end = page.locator(".sidebar .search-trigger").evaluate("""button => {
        const more = button.querySelector('.search-more');
        const search = document.createRange();
        search.selectNodeContents(more.previousSibling);
        const codes = document.createRange();
        codes.setStart(more.firstChild, 1);
        codes.setEnd(more.firstChild, more.firstChild.length);
        return [codes.getBoundingClientRect().left - search.getBoundingClientRect().right,
                button.getBoundingClientRect().right - button.querySelector('kbd').getBoundingClientRect().right];
    }""")
    # One word space between the words, and the shortcut just inside the button's right edge.
    assert 0 < space < 8 and end < 16, (space, end)
    assert not problems, problems
    page.close()


def check_query_in_address(browser, site):
    """A link with ?q= opens search with its first 256 characters. Searching leaves the address alone."""
    page = browser.new_page()
    problems = watch(page, site)
    dialog = page.get_by_role("dialog", name="Search codes")
    query = dialog.get_by_role("combobox")
    for path, text in (("docs/", "lost_card"), ("providers/stripe/", "processor:stripe LOST_CARD"),
                       ("reference/", "lost_card " + "x" * 300)):
        address = f"{site}{path}?{urlencode({'q': text})}"
        visit(page, address)
        expect(query).to_have_value(text[:256])
        expect(query).to_be_focused()
        found = published(text[:256])[0]
        expect(dialog.locator(".search-count")).to_have_text(counted(found))
        expect(dialog.locator("[role=option] .search-scope")).to_have_text([option_text(row) for row in found[:30]])
        query.fill("do_not_honor")
        expect(dialog.locator("[role=option] .search-code").first).to_have_text("do_not_honor")
        query.fill("x" * 300)
        expect(query).to_have_value("x" * 256)
        expect(page).to_have_url(address)
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        expect(page.get_by_role("button", name="Search codes", exact=True)).to_be_focused()
        expect(page).to_have_url(address)
    assert not problems, problems
    page.close()


# Codes, words, quoted text and every filter, in mixed case.
QUERIES = (
    "4", "-2", "R10", "2001", "invalid_pin", "do_not_honor", "Do Not Honor", '"do-not-honor"', "LOST_CARD", "lost",
    "insufficient funds", "reason:insufficient_funds", "baseAction:stop_recurring", "BaseAction:Treat_As_Dispute 4",
    "audience:customer", "errorKind:ach_return R01", "ERRORKIND:issuer_referral", "cardStatus:reverify",
    "processor:stripe API:V1 CaRdStAtUs:ReTiRe", 'processor:authorize.net field:"reason code" 4',
    "processor:authorize.net field:payload.responseCode 1", "processor:paypal field:RESULT -2",
    "processor:stripe Lost Or Stolen", "api:ISO8583TOOL-SPEC87ASCII 04", "processor:nowhere 4", MARKER,
)


def check_ranking(browser, site):
    """Each query lists the codes docs/search.js listed, in its order, with its warning and its shared query."""
    context = browser.new_context(**CLIPBOARD)
    page = context.new_page()
    problems = watch(page, site)
    visit(page, site + "docs/")
    page.keyboard.press("/")
    dialog = page.get_by_role("dialog", name="Search codes")
    query = dialog.get_by_role("combobox")
    share = dialog.get_by_role("button", name="Copy search link")
    warnings = {published(text)[1] for text in QUERIES}
    assert warnings == {"", "Meaning depends on the processor, API and field.", "Same reason, different next steps."}
    loaded(page)
    for text in QUERIES:
        found, warning, shared = published(text)
        query.fill(text)
        expect(dialog.locator(".search-count")).to_have_text(counted(found))
        expect(dialog.locator("[role=option] .search-scope")).to_have_text([option_text(row) for row in found[:30]])
        steps = dialog.locator("[role=option] .search-action").evaluate_all("nodes => nodes.map(node => node.title)")
        assert steps == [f"{row['reason']} · Next step: {row['baseaction']}" for row in found[:30]], text
        if found:
            expect(dialog.locator('[aria-selected="true"] .search-meaning')).to_have_text(found[0]["meaning"])
        if warning:
            expect(dialog.locator(".search-warning")).to_have_text(warning)
        else:
            expect(dialog.locator(".search-warning")).to_be_hidden()
        if shared:
            share.click()
            expect(dialog.get_by_text("Search link copied.", exact=True)).to_be_visible()
            assert parse_qs(urlsplit(clipboard(page)).query) == {"q": [shared]}, text
        else:
            expect(share).to_be_disabled()
    assert not problems, problems
    context.close()


def check_shared_links(browser, site):
    """Search is forgiving, but a shared link holds only the catalog's own spellings."""
    context = browser.new_context(**CLIPBOARD)
    page = context.new_page()
    problems = watch(page, site)
    visit(page, site + "docs/")
    page.get_by_role("button", name="Search codes", exact=True).click()
    query = page.get_by_role("dialog").get_by_role("combobox")
    codes = page.locator("[role=option] .search-code")
    warning = page.locator(".search-warning")
    share = page.get_by_role("button", name="Copy search link")

    loaded(page)
    query.fill("processor:paypal field:RESULT -2")
    expect(page.get_by_text("No matching codes.", exact=True)).to_be_visible()
    expect(share).to_be_disabled()
    query.fill("processor:heartland -2")
    expect(codes.first).to_have_text("-2")
    assert set(codes.all_text_contents()) == {"-2"}

    query.fill("invalid_pin")
    expect(codes).to_have_text(["invalid_pin", "INVALID_PIN"])
    expect(warning).to_have_text("Same reason, different next steps.")
    query.fill("processor:stripe invalid_pin")
    expect(warning).to_be_hidden()

    def reopen(canonical):
        expect(share).to_be_enabled()
        share.click()
        expect(page.get_by_text("Search link copied.", exact=True)).to_be_visible()
        link = urlsplit(clipboard(page))
        assert link._replace(query="").geturl() == site and parse_qs(link.query) == {"q": [canonical]}, link
        # The link opens the homepage, which a later change adds. Every page opens search from the same query.
        visit(page, f"{site}docs/?{link.query}")
        expect(query).to_have_value(canonical)
        loaded(page)

    query.fill("processor:adyen field:resultCode AUTHORISED")
    expect(codes.first).to_have_text("Authorised")
    reopen("processor:adyen field:resultCode Authorised")
    query.fill("processor:stripe field:error.decline_code LOST--CARD")
    reopen("processor:stripe field:error.decline_code lost_card")
    query.fill("processor:stripe Lost Or Stolen")
    reopen("processor:stripe lost_or_stolen")
    query.fill('processor:authorize.net field:"reason code" 4')
    expect(codes).to_have_text(["4"])
    reopen('processor:authorize.net field:"Reason Code" 4')
    expect(codes).to_have_text(["4"])

    field = "processor:authorize.net field:payload.responseCode"
    query.fill(f"{field} 1")
    expect(warning).to_contain_text("processor, API and field")
    for api, reason in [("webhook-authcapture-created", "approved"),
                        ("webhook-fraud-approved", "fraud_review_approved")]:
        query.fill(f"{field} API:{api.upper()} 1")
        expect(codes).to_have_text(["1"])
        expect(warning).to_be_hidden()
        action = page.locator("[role=option] .search-action")
        expect(action).to_have_attribute("title", f"{reason} · Next step: check_status_first")
        expect(action).to_have_text(reason.replace("_", " ").capitalize() + " → Check status first")
        reopen(f"{field} api:{api} 1")
        expect(codes).to_have_text(["1"])
        expect(page.locator("[role=option] .search-scope")).to_contain_text(api)

    query.fill(f"{field} api:webhook-fraud-approved 01")
    expect(codes).to_have_count(0)
    expect(share).to_be_disabled()
    query.fill("api:ISO8583TOOL-SPEC87ASCII 04")
    expect(codes).to_have_text(["04"])
    reopen("api:iso8583tool-spec87ascii 04")
    expect(codes).to_have_text(["04"])

    query.fill("processor:stripe API:V1 CaRdStAtUs:ReTiRe")
    expect(codes).to_contain_text(["lost_card", "stolen_card"])
    before = codes.all_text_contents()
    reopen("processor:stripe api:v1 cardstatus:retire")
    expect(codes).to_have_text(before)
    query.fill("processor:stripe field:error.decline_code cardStatus:ReVerify incorrect_cvc")
    expect(codes).to_have_text(["incorrect_cvc"])
    for unmatched in ("processor:stripe cardStatus:retire incorrect_cvc",
                      "processor:stripe cardStatus:rever", f"{field} api:webhook-fraud 1"):
        query.fill(unmatched)
        expect(codes).to_have_count(0)
        expect(share).to_be_disabled()
    assert not problems, problems
    context.close()


def check_results(browser, site):
    """The filter help, samples, the selected result and picked codes fit narrow and short screens."""
    for width, height in ((320, 640), (390, 500), (320, 500), (1440, 900)):
        page = browser.new_page(viewport={"width": width, "height": height})
        problems = watch(page, site)
        visit(page, site + "docs/")
        page.keyboard.press("/")
        pane = page.get_by_role("dialog")
        query = pane.get_by_role("combobox")
        filters = pane.get_by_role("button", name="Filters")
        help_text = pane.locator("#search-help")
        expect(filters).to_have_attribute("aria-expanded", "false")
        expect(help_text).to_be_hidden()
        filters.click()
        # The open button keeps its colors while the pointer is still over it.
        expect(filters).to_have_css("background-color", "rgb(18, 89, 78)")
        expect(help_text.locator("code")).to_have_text(["processor:", "api:", "field:", "reason:", "baseAction:",
                                                        "cardStatus:", "audience:", "errorKind:"])
        pane.get_by_role("button", name="processor:stripe cardStatus:retire").click()
        expect(query).to_be_focused()
        expect(query).to_have_value("processor:stripe cardStatus:retire")
        expect(filters).to_have_attribute("aria-expanded", "false")
        expect(help_text).to_be_hidden()
        selected = pane.locator('[role=option][aria-selected="true"]')
        expect(selected.locator(".search-step")).to_contain_text("Retire card")
        expect(selected).to_have_class(re.compile(r"\bsearch-risk\b"))
        # Typing closes the filter help.
        filters.click()
        query.fill("")
        expect(filters).to_have_attribute("aria-expanded", "false")
        pane.get_by_role("button", name="4", exact=True).click()
        expect(query).to_be_focused()
        expect(selected.locator(".search-field")).to_have_text("json / transactionResponse.responseCode")
        expect(selected.locator(".search-action")).to_have_text("Held for review → Check status first")
        expect(selected).not_to_have_class(re.compile(r"\bsearch-risk\b"))
        expect(selected.locator(".search-meaning")).to_be_visible()
        expect(pane.locator(".search-meaning:visible")).to_have_count(1)
        add = pane.get_by_role("button", name="Compare", exact=True)
        add.click()
        query.press("ArrowDown")
        expect(selected.locator(".search-field")).to_have_text("json / transactionResponse.cavvResultCode")
        add.click()
        expect(pane.locator(".compare-chip")).to_have_text(["responseCode 4 ×", "cavvResultCode 4 ×"])
        expect(pane.get_by_role("button", name="Compare 2 codes")).to_be_in_viewport(ratio=1)
        assert pane.locator(".search-scroll").bounding_box()["height"] >= 120
        assert pane.evaluate("node => node.scrollWidth <= node.clientWidth")
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        query.fill("processor:braintree field:merchantAdviceCode 21")
        expect(selected.locator(".search-step")).to_contain_text("Stop affected recurring payments")
        expect(selected).to_have_class(re.compile(r"\bsearch-risk\b"))
        # The longest code, field and meaning in the catalog wrap inside the dialog.
        for longest in ("code", "field", "meaning"):
            row = max(ROWS, key=lambda candidate: len(candidate[longest]))
            query.fill(f'processor:{row["processor"]} api:{row["api"]} field:"{row["field"]}" {row["code"]}')
            expect(selected.locator(".search-meaning")).to_have_text(row["meaning"])
            assert pane.evaluate("node => node.scrollWidth <= node.clientWidth"), longest
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), longest
        assert not problems, (width, height, problems)
        page.close()


def check_more_results(browser, site):
    """Results come 30 at a time. Arrow keys move the selection past the end of a page, and the list follows it."""
    page = browser.new_page()
    problems = watch(page, site)
    visit(page, site + "docs/")
    page.keyboard.press("/")
    dialog = page.get_by_role("dialog", name="Search codes")
    query = dialog.get_by_role("combobox")
    options = dialog.get_by_role("option")
    more = dialog.get_by_role("button", name="Show more results")
    text = "baseAction:reverify_card"
    found = published(text)[0]
    assert 60 < len(found) < 90, len(found)
    loaded(page)

    def expect_selected(position):
        expect(query).to_have_attribute("aria-activedescendant", f"search-result-{position}")
        selected = dialog.locator('[role=option][aria-selected="true"]')
        expect(selected).to_have_attribute("id", f"search-result-{position}")
        expect(options.nth(position)).to_be_in_viewport()

    query.fill(text)
    expect(options).to_have_count(30)
    expect(dialog.locator("[role=option] .search-scope")).to_have_text([option_text(row) for row in found[:30]])
    expect(options.first).to_have_attribute("aria-posinset", "1")
    expect(options.last).to_have_attribute("aria-setsize", str(len(found)))
    expect(query).to_have_attribute("aria-expanded", "true")
    expect_selected(0)
    query.press("ArrowUp")
    expect_selected(0)
    for _ in range(29):
        query.press("ArrowDown")
    expect_selected(29)
    query.press("ArrowDown")
    expect(options).to_have_count(60)
    expect_selected(30)
    more.click()
    expect(options).to_have_count(len(found))
    expect(dialog.locator("[role=option] .search-scope")).to_have_text([option_text(row) for row in found])
    expect(more).to_have_count(0)
    expect_selected(60)
    expect(query).to_be_focused()
    for _ in range(len(found) - 60):
        query.press("ArrowDown")
    expect_selected(len(found) - 1)
    options.nth(2).click()
    expect_selected(2)
    expect(query).to_be_focused()
    query.press("ArrowUp")
    expect_selected(1)

    # A new query starts again at its first result and first page.
    query.fill("audience:customer")
    expect(options).to_have_count(30)
    expect(more).to_be_visible()
    expect_selected(0)
    more.click()
    expect(options).to_have_count(len(published("audience:customer")[0]))
    expect_selected(30)
    query.fill(MARKER)
    expect(dialog.locator(".search-count")).to_have_text("No matching codes.")
    expect(query).to_have_attribute("aria-expanded", "false")
    assert query.get_attribute("aria-activedescendant") is None
    query.press("ArrowDown")
    expect(options).to_have_count(0)
    expect(more).to_have_count(0)
    assert not problems, problems
    page.close()


def check_open_row(browser, site):
    """Enter and Open row go to the code's row, also a row the provider page's filter hid or the row already open."""
    page = browser.new_page()
    problems = watch(page, site)
    dialog = page.get_by_role("dialog", name="Search codes")
    query = dialog.get_by_role("combobox")
    codes = dialog.locator("[role=option] .search-code")
    target = page.locator("tr:target")

    visit(page, site + "docs/")
    page.keyboard.press("/")
    expect(query).to_be_focused()
    # Key by key, as a person types: in WebKit, a fill this soon after the dialog opens can be lost.
    query.press_sequentially("processor:stripe lost_card")
    expect(codes.first).to_have_text("lost_card")
    query.press("Enter")
    expect(page).to_have_url(f"{site}providers/stripe/#{row_id('stripe', 'v1', 'error.decline_code', 'lost_card')}")
    # The row is the target once the new page has loaded.
    page.wait_for_load_state()
    expect(target.locator(".key")).to_have_text("lost_card")
    expect(target).to_be_in_viewport()

    ready(page)
    page.keyboard.press("/")
    row = published("R01")[0][1]
    expect(query).to_be_focused()
    query.press_sequentially("R01")
    query.press("ArrowDown")
    dialog.get_by_role("button", name="Open row").click()
    expect(page).to_have_url(f"{site}{row['path']}#{row_id(row['processor'], row['api'], row['field'], row['code'])}")
    page.wait_for_load_state()
    expect(target.locator(".key")).to_have_text("R01")
    expect(target).to_be_in_viewport()

    provider = site + "providers/braintree/"
    advice = page.locator('tr[id="code:braintree:node:merchantAdviceCode:21"]')
    visit(page, provider)
    page_filter = page.get_by_role("searchbox", name="Filter codes or meanings")
    # The second time, the row is already in the address and the browser fires no hashchange.
    for open_row in (dialog.get_by_role("button", name="Open row").click, lambda: query.press("Enter")):
        page_filter.fill("2001")
        expect(advice).to_be_hidden()
        page.locator(".search-trigger").click()
        expect(query).to_be_focused()
        query.press_sequentially("processor:braintree field:merchantAdviceCode 21")
        expect(codes).to_have_text(["21"])
        open_row()
        expect(dialog).to_have_count(0)
        expect(page).to_have_url(provider + "#code:braintree:node:merchantAdviceCode:21")
        expect(advice).to_be_in_viewport()
        expect(advice.locator(".action code")).to_have_text("stop_recurring")
        expect(page_filter).to_have_value("")
    # Opening the row already in the address added no history entry.
    page.go_back()
    expect(page).to_have_url(provider)
    assert not problems, problems
    page.close()


def check_copy_summary(browser, site):
    """Ctrl or Cmd + Enter and Copy summary copy one line for a ticket. A refused clipboard offers the line to copy."""
    context = browser.new_context(**CLIPBOARD)
    page = context.new_page()
    problems = watch(page, site)
    visit(page, site + "docs/")
    page.keyboard.press("/")
    dialog = page.get_by_role("dialog", name="Search codes")
    query = dialog.get_by_role("combobox")
    feedback = dialog.locator(".search-feedback")
    expect(query).to_be_focused()
    query.press_sequentially("lost_card")
    copy = dialog.get_by_role("button", name="Copy summary")
    expect(copy).to_have_attribute("aria-keyshortcuts", "Control+Enter Meta+Enter")
    for keys, key in (("Control+Enter", ("stripe", "v1", "error.decline_code", "lost_card")),
                      ("Meta+Enter", ("braintree", "node", "merchantAdviceCode", "21")),
                      (None, ("authorize.net", "card-present-nvp", "Reason Code", "4"))):
        processor, api, field, code = key
        query.fill(f'processor:{processor} api:{api} field:"{field}" {code}')
        expect(dialog.locator("[role=option] .search-code")).to_have_text([code])
        if keys:
            query.press(keys)
        else:
            copy.click()
        expect(feedback).to_have_text("Ticket summary copied.")
        assert clipboard(page) == summary(site, *key), clipboard(page)
        expect(dialog).to_be_visible()
        expect(page).to_have_url(site + "docs/")

    page.evaluate("void (navigator.clipboard.writeText = () => Promise.reject(new Error()))")
    query.press("Control+Enter")
    manual = dialog.get_by_role("textbox", name="Text to copy")
    expect(feedback).to_contain_text("Clipboard unavailable. Select the text to copy it.")
    expect(manual).to_be_focused()
    expect(manual).to_have_value(summary(site, "authorize.net", "card-present-nvp", "Reason Code", "4"))
    assert manual.evaluate("node => node.selectionStart === 0 && node.selectionEnd === node.value.length")
    dialog.get_by_role("button", name="Copy search link").click()
    expect(manual).to_be_focused()
    shared = 'processor:authorize.net api:card-present-nvp field:"Reason Code" 4'
    expect(manual).to_have_value(f"{site}?{urlencode({'q': shared})}")
    assert not problems, problems
    context.close()


def check_comparison_picks(browser, site):
    """+ Compare picks two or three codes, named as briefly as tells them apart. Compare opens the comparison page."""
    page = browser.new_page()
    problems = watch(page, site)
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    visit(page, site + "docs/")
    # Only what choosing codes asks for. The page itself loads the labels module, catalog-*.js.
    requests.clear()
    page.keyboard.press("/")
    dialog = page.get_by_role("dialog", name="Search codes")
    query = dialog.get_by_role("combobox")
    codes = dialog.locator("[role=option] .search-code")
    add = dialog.get_by_role("button", name="Compare", exact=True)
    chips = dialog.locator(".compare-chip")
    feedback = dialog.locator(".search-feedback")

    loaded(page)
    query.fill(MARKER)
    expect(dialog.get_by_text("No matching codes.", exact=True)).to_be_visible()
    expect(add).to_have_count(0)
    for i, key in enumerate(PICKS):
        processor, _, field, code = key
        query.fill(f"processor:{processor} field:{field} {code}")
        expect(codes.first).to_have_text(code)
        add.focus()
        page.keyboard.press("Enter")
        expect(add).to_be_disabled()
        expect(query).to_be_focused()
        expect(feedback).to_have_text(f"{provider(key)[0]} {code} added to comparison.")
        if i == 0:
            expect(dialog.get_by_role("button", name="Compare 1 code")).to_be_disabled()
    expect(chips).to_have_text([chip(key) for key in PICKS])
    expect(chips.nth(1)).to_have_attribute("title", "Stripe v1 error.decline_code do_not_honor")

    # Three is the most.
    query.fill("processor:braintree field:processorResponseCode 2001")
    expect(codes.first).to_have_text("2001")
    expect(add).to_be_disabled()
    dialog.get_by_role("button", name="Remove Stripe do_not_honor").click()
    expect(feedback).to_have_text("Stripe do_not_honor removed from comparison.")
    expect(query).to_be_focused()
    expect(chips).to_have_count(2)
    expect(dialog.get_by_role("button", name="Compare 2 codes")).to_be_enabled()
    query.fill("processor:stripe field:error.decline_code do_not_honor")
    add.click()
    order = [PICKS[0], PICKS[2], PICKS[1]]
    expect(chips).to_have_text([chip(key) for key in order])
    # Choosing codes loads neither the comparison nor the catalog it reads.
    assert not [url for url in requests if "catalog" in url or "compare" in url], requests
    dialog.get_by_role("button", name="Compare 3 codes").click()
    expect(page).to_have_url(re.compile(re.escape(site + "compare/?")))
    assert parse_qsl(urlsplit(page.url).query) == [("compare", row_id(*key)) for key in order], page.url

    # The same field name or API in two picks names them by what differs.
    for text, labels in (("4", ["responseCode 4 ×", "cavvResultCode 4 ×"]),
                         ("processor:authorize.net field:payload.responseCode 1",
                          ["webhook-authcapture-created 1 ×", "webhook-fraud-approved 1 ×"])):
        visit(page, site + "docs/")
        page.keyboard.press("/")
        expect(query).to_be_focused()
        query.press_sequentially(text)
        add.click()
        query.press("ArrowDown")
        add.click()
        expect(chips).to_have_text(labels)

    # Search opened with picks from elsewhere keeps the ones this catalog lists, once each, three at most.
    fourth = ("authorize.net", "json", "transactionResponse.responseCode", "4")
    ids = [row_id(*PICKS[0]), "code:nowhere:x:y:z", row_id(*PICKS[2]), row_id(*PICKS[0]), row_id(*PICKS[1]),
           row_id(*fourth)]
    visit(page, site + "reference/")
    page.evaluate("""ids => document.dispatchEvent(
        new CustomEvent("decline:search", {detail: {query: "R01", picks: ids}}))""", ids)
    expect(query).to_have_value("R01")
    expect(query).to_be_focused()
    expect(chips).to_have_text([chip(key) for key in order])
    expect(add).to_be_disabled()
    chips.first.click()
    dialog.get_by_role("button", name="Compare 2 codes").click()
    expect(page).to_have_url(re.compile(re.escape(site + "compare/?")))
    assert parse_qsl(urlsplit(page.url).query) == [("compare", row_id(*key)) for key in order[1:]], page.url
    assert not problems, problems
    page.close()


def check_guides(browser, site):
    """A query of three or more letters without a filter also lists the documentation about it."""
    page = browser.new_page()
    problems = watch(page, site)
    visit(page, site + "providers/stripe/")
    page.keyboard.press("/")
    dialog = page.get_by_role("dialog", name="Search codes")
    query = dialog.get_by_role("combobox")
    guides = dialog.get_by_role("list", name="Matching documentation").get_by_role("link")
    loaded(page)
    for text, titles in (("sdk", ["API Reference", "Public Calls & Parameters"]), ("SD", []),
                         ("processor:stripe sdk", []), ("inspect_many", ["Public Calls & Parameters"]),
                         ("docker", ["Install"]), ("air-gapped", ["Install"]), ("api", ["API Reference", "Install"]),
                         ("CardStatus", ["Output Fields, Enums & Error Shapes"])):
        query.fill(text)
        expect(guides).to_have_text(titles)
        if titles == ["Install"]:
            expect(guides).to_have_attribute("href", BASE + "install/")
    expect(guides).to_have_attribute("href", BASE + "reference/#outputs")
    guides.click()
    expect(page).to_have_url(site + "reference/#outputs")
    expect(dialog).to_have_count(0)
    assert not problems, problems
    page.close()


def check_same_code_link(browser, site):
    """A code whose meaning depends on the field links to a search for it, which opens on the same page."""
    anchor = "code:authorize.net:json:transactionResponse.responseCode:4"
    for width in (390, 1280):
        page = browser.new_page(viewport={"width": width, "height": 844})
        problems = watch(page, site)
        visit(page, f"{site}providers/authorize-net/#{anchor}")
        row = page.locator("tr:target")
        current = page.locator('.sidebar [aria-current="page"]')
        if width == 390:
            expect(current).to_be_hidden()
            page.get_by_role("button", name="Menu").click()
        expect(current).to_be_in_viewport(ratio=1)
        search = page.locator(".search-trigger").bounding_box()
        assert current.bounding_box()["y"] >= search["y"] + search["height"]
        if width == 390:
            page.keyboard.press("Escape")
            expect(current).to_be_hidden()

        link = row.get_by_role("link", name="Compare next steps by field")
        expect(link).to_have_attribute("href", "?" + urlencode({"q": "processor:authorize.net 4"}))
        page.evaluate("window.searchedInPlace = true")
        link.click()
        dialog = page.get_by_role("dialog", name="Search codes")
        expect(dialog.get_by_role("combobox")).to_have_value("processor:authorize.net 4")
        expect(dialog.get_by_role("option")).to_have_count(8)
        expect(page.locator(".search-warning")).to_have_text("Meaning depends on the processor, API and field.")
        expect(page).to_have_url(f"{site}providers/authorize-net/#{anchor}")
        assert page.evaluate("window.searchedInPlace")
        page.keyboard.press("Escape")
        expect(link).to_be_focused()

        # Opened on its own, as in a new tab, the link opens search there.
        visit(page, f"{site}providers/authorize-net/{link.get_attribute('href')}")
        expect(dialog.get_by_role("combobox")).to_have_value("processor:authorize.net 4")
        expect(dialog.get_by_role("option")).to_have_count(8)
        assert not problems, problems
        page.close()


def check_closing(browser, site):
    """Search opens empty again after it closes, and after the page comes back from the back-forward cache."""
    page = browser.new_page()
    problems = watch(page, site)
    index = index_requests(page)
    visit(page, site + "docs/")
    button = page.get_by_role("button", name="Search codes", exact=True)
    dialog = page.get_by_role("dialog", name="Search codes")
    query = dialog.get_by_role("combobox")
    filters = dialog.get_by_role("button", name="Filters")

    def fill():
        query.fill("processor:stripe lost_card")
        dialog.get_by_role("button", name="Compare", exact=True).click()
        expect(dialog.locator(".compare-chip")).to_have_count(1)
        filters.click()
        expect(dialog.locator("#search-help")).to_be_visible()

    def expect_empty():
        expect(query).to_be_focused()
        expect(query).to_have_value("")
        expect(dialog.locator(".search-count")).to_have_text(EMPTY)
        expect(dialog.get_by_role("option")).to_have_count(0)
        expect(dialog.locator(".compare-chip")).to_have_count(0)
        expect(filters).to_have_attribute("aria-expanded", "false")
        expect(dialog.locator("#search-help")).to_be_hidden()
        expect(dialog.locator(".search-feedback")).to_be_empty()
        expect(dialog.get_by_role("button", name="2001", exact=True)).to_be_visible()

    button.click()
    loaded(page)
    fill()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)
    expect(button).to_be_focused()
    page.keyboard.press("/")
    expect_empty()
    fill()
    dialog.get_by_role("button", name="Close search").click()
    page.keyboard.press("Control+K")
    expect_empty()

    # Leave with search open and come back. Under Playwright, only Chromium keeps the page in the back-forward cache.
    if ENGINE == "chromium":
        fill()
        page.evaluate("window.keptInCache = true")
        visit(page, site + "reference/")
        page.go_back(wait_until="commit")
        expect(page).to_have_url(site + "docs/")
        assert page.evaluate("window.keptInCache === true"), "The page did not come back from the back-forward cache"
        expect(page.locator("dialog")).to_have_count(0)
        page.keyboard.press("/")
        expect_empty()
    assert [request.url for request in index] == [site + "search-index.json"], [request.url for request in index]
    assert not problems, problems
    page.close()


def check_failed_index(browser, site):
    """When the index cannot load, search says so and tries again only when asked."""
    page = browser.new_page()
    problems = watch(page, site, "the server responded with a status of 503")
    index = index_requests(page)
    held = []
    page.route("**/search-index.json", held.append)
    visit(page, site + "docs/")
    page.keyboard.press("/")
    dialog = page.get_by_role("dialog", name="Search codes")
    query = dialog.get_by_role("combobox")
    count = dialog.locator(".search-count")
    retry = dialog.get_by_role("button", name="Retry loading codes")
    expect(count).to_have_text("Loading codes…")
    query.fill("lost_card")
    expect(count).to_have_text("Loading codes…")
    expect(retry).to_have_count(0)
    held.pop().fulfill(status=503)
    expect(count).to_have_text("The search index could not be loaded.")
    expect(retry).to_be_visible()
    expect(dialog.locator(".search-samples")).to_have_count(0)
    # Typing does not ask again; only the button does.
    query.fill("lost")
    query.fill("lost_card")
    expect(count).to_have_text("The search index could not be loaded.")
    page.wait_for_timeout(1000)
    assert len(index) == 1, [request.url for request in index]

    page.unroute("**/search-index.json")
    page.route("**/search-index.json", lambda route: route.fulfill(status=503))
    with page.expect_request("**/search-index.json"):
        retry.click()
    expect(retry).to_be_visible()
    expect(count).to_have_text("The search index could not be loaded.")
    assert len(index) == 2, [request.url for request in index]
    page.unroute("**/search-index.json")
    with page.expect_request("**/search-index.json"):
        retry.click()
    found = published("lost_card")[0]
    expect(count).to_have_text(counted(found))
    expect(dialog.locator("[role=option] .search-code").first).to_have_text("lost_card")
    expect(retry).to_have_count(0)
    # The button that went away handed focus to the search box.
    expect(query).to_be_focused()
    expect(query).to_have_value("lost_card")
    page.wait_for_timeout(500)
    assert len(index) == 3, [request.url for request in index]
    assert not problems, problems
    page.close()


def check_privacy(browser, site):
    """What someone types stays in the tab: in no request, address, storage or cookie. The index loads once a page."""
    context = browser.new_context(**CLIPBOARD)
    page = context.new_page()
    problems = watch(page, site)
    requests = []
    page.on("request", requests.append)
    visit(page, site + "docs/")
    button = page.get_by_role("button", name="Search codes", exact=True)
    dialog = page.get_by_role("dialog", name="Search codes")
    query = dialog.get_by_role("combobox")
    share = dialog.get_by_role("button", name="Copy search link")

    def search_privately():
        query.press_sequentially(MARKER)
        expect(dialog.get_by_text("No matching codes.", exact=True)).to_be_visible()
        expect(share).to_be_disabled()
        for text in (f"processor:stripe {MARKER}", f'reason:"{MARKER}"', f"lost_card {MARKER.lower()}",
                     f"{MARKER}:lost_card", "lost_card"):
            query.fill(text)
        expect(dialog.locator("[role=option] .search-code").first).to_have_text("lost_card")
        share.click()
        expect(dialog.get_by_text("Search link copied.", exact=True)).to_be_visible()
        assert MARKER.lower() not in clipboard(page).lower()

    page.keyboard.press("/")
    search_privately()
    page.keyboard.press("Escape")
    page.keyboard.press("Control+K")
    search_privately()
    dialog.get_by_role("button", name="Close search").click()
    button.click()
    expect(query).to_be_focused()
    query.press_sequentially(f"processor:stripe {MARKER}")
    query.fill("processor:stripe lost_card")
    query.press("Enter")
    expect(page).to_have_url(re.compile(re.escape(site + "providers/stripe/#")))
    ready(page)
    page.keyboard.press("/")
    search_privately()
    page.keyboard.press("Escape")
    button.click()
    expect(query).to_be_focused()
    query.press_sequentially(MARKER)
    page.wait_for_timeout(500)

    sent = [request.url + (request.post_data or "") for request in requests]
    assert not [text for text in sent if MARKER.lower() in text.lower()], sent
    assert all(url.startswith(site) for url in sent), sent
    assert MARKER not in page.url
    # Each page asks for the index once, however often search opens, and says nothing of where it was asked from.
    loads = [request.url.removeprefix(site) for request in requests
             if request.resource_type == "document" or "search-index" in request.url]
    assert loads == ["docs/", "search-index.json", "providers/stripe/", "search-index.json"], loads
    referred = [request.url for request in requests
                if "/search" in request.url and request.all_headers().get("referer")]
    assert not referred, referred
    assert page.evaluate("JSON.stringify([{...localStorage}, {...sessionStorage}, document.cookie])") == '[{},{},""]'
    assert context.cookies() == []
    assert not problems, problems
    context.close()


def check_early_click(browser, site):
    """The published button stayed hidden until search worked. A button shown sooner must not drop a click."""
    page = browser.new_page()
    problems = watch(page, site)
    held = []
    page.route("**/entry.client-*.js", held.append)
    with page.expect_request("**/entry.client-*.js"):
        page.goto(site + "docs/", wait_until="commit")
    expect(page.locator("h1")).to_be_visible()
    button = page.get_by_role("button", name="Search codes", exact=True)
    shown = button.is_visible()
    if shown:
        button.click()
    held.pop().continue_()
    ready(page)
    if shown:
        message = "Search codes showed before its script ran and dropped the click"
        expect(page.get_by_role("dialog", name="Search codes"), message).to_be_visible()
    assert not problems, problems
    page.close()


def check_menu(browser, site):
    """Search and the narrow screen menu work side by side. The menu still opens when search cannot load."""
    page = browser.new_page(viewport={"width": 390, "height": 844})
    problems = watch(page, site, "net::ERR_FAILED")
    page.route("**/assets/search-dialog-*", lambda route: route.abort())
    visit(page, site + "docs/")
    page.get_by_role("button", name="Search codes", exact=True).click()
    expect(page.get_by_text("Search could not load. Try again, or reload the page.", exact=True)).to_be_visible()
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.get_by_role("button", name="Menu").click()
    expect(page.locator("#sections")).to_be_visible()
    assert not problems, problems
    page.close()

    page = browser.new_page(viewport={"width": 390, "height": 844})
    problems = watch(page, site)
    visit(page, site + "docs/")
    menu = page.get_by_role("button", name="Menu")
    nav = page.locator("#sections")
    expect(nav).to_be_hidden()
    menu.press("Enter")
    expect(nav).to_be_visible()
    page.keyboard.press("/")
    expect(page.get_by_role("dialog")).to_be_visible()
    page.keyboard.press("Escape")
    expect(page.get_by_role("dialog")).to_have_count(0)
    expect(nav, "Closing search should leave the menu open, as it found it").to_be_visible()
    page.keyboard.press(TAB)
    if ENGINE == "firefox":
        # Firefox stops on a box that scrolls, here the open menu, before the links in it.
        expect(nav).to_be_focused()
        page.keyboard.press(TAB)
    expect(nav.get_by_role("link").first).to_be_focused()
    page.keyboard.press("Escape")
    expect(nav).to_be_hidden()
    expect(menu).to_be_focused()
    assert not problems, problems
    page.close()


def check_styles_load_again(browser, site):
    """A stylesheet that failed to load once loads on the next try, without a reload."""
    page = browser.new_page()
    problems = watch(page, site, "net::ERR_FAILED")

    # The stylesheet fails until search says so. Firefox can try once on hover and again on the click.
    styles = "**/assets/search-dialog-*.css"
    page.route(styles, lambda route: route.abort())
    visit(page, site + "docs/")
    button = page.get_by_role("button", name="Search codes", exact=True)
    button.click()
    expect(page.get_by_text("Search could not load. Try again, or reload the page.", exact=True)).to_be_visible()
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.unroute(styles)
    with page.expect_response(styles) as response:
        button.click()
    assert response.value.ok, response.value.status
    expect(page.get_by_role("dialog", name="Search codes")).to_be_visible()
    # The vite:preloadError event reports each failure as an uncaught error.
    assert [problem for problem in problems if "preload CSS" not in problem] == [], problems
    page.close()


def check_selection_in_view(browser, site):
    """The keys bring the selected result back into view, even when they leave it selected."""
    page = browser.new_page(viewport={"width": 390, "height": 600})
    problems = watch(page, site)
    visit(page, site + "docs/")
    page.keyboard.press("/")
    dialog = page.get_by_role("dialog", name="Search codes")
    query = dialog.get_by_role("combobox")
    expect(query).to_be_focused()
    query.press_sequentially("processor:stripe")
    options = dialog.locator("[role=option]")
    expect(options.first).to_have_attribute("aria-selected", "true")
    scroller = dialog.locator(".search-scroll")
    scroller.evaluate("node => node.scrollTop = node.scrollHeight")
    expect(options.first).not_to_be_in_viewport()
    query.press("ArrowUp")
    expect(options.first).to_have_attribute("aria-selected", "true")
    expect(options.first).to_be_in_viewport()
    assert not problems, problems
    page.close()


def check_forced_colors(browser, site):
    """With forced colors the dialog keeps an edge and the selected result stands out."""
    page = browser.new_page()
    page.emulate_media(forced_colors="active")
    problems = watch(page, site)
    visit(page, site + "docs/")
    page.keyboard.press("/")
    dialog = page.get_by_role("dialog", name="Search codes")
    expect(dialog).to_have_css("border-top-style", "solid")
    query = dialog.get_by_role("combobox")
    expect(query).to_be_focused()
    query.press_sequentially("lost_card")
    expect(dialog.locator('[role=option][aria-selected="true"]')).to_have_css("outline-style", "solid")
    expect(dialog.locator('[role=option][aria-selected="false"]').first).to_have_css("outline-style", "none")
    assert not problems, problems
    page.close()


CHECKS = (check_opening, check_button_words, check_query_in_address, check_ranking, check_shared_links, check_results, check_more_results,
          check_open_row, check_copy_summary, check_comparison_picks, check_guides, check_same_code_link, check_closing,
          check_failed_index, check_privacy, check_early_click, check_menu, check_styles_load_again,
          check_selection_in_view, check_forced_colors)


def main():
    # A cold page requests more assets at once than the default backlog on older Python runtimes.
    ThreadingHTTPServer.request_queue_size = 128
    failed = []
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        with sync_playwright() as driver:
            # Playwright turns off the back-forward cache. Browsers keep it on, and search must start closed after it.
            # Chromium's headless shell restores no page from that cache, so this runs the full browser.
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
