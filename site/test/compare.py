"""The comparison page in a browser, checked against the library's Python client.

Ported from test/docs-compare-browser.py, which tested the comparison view inside the old search dialog.
"""

from functools import cache
from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from threading import Thread
import traceback
from urllib.parse import parse_qsl, quote, urlencode, urlsplit

from playwright.sync_api import expect, sync_playwright

# A runner such as runpy leaves the script's own folder off the path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import BASE, BUILD, CLIPBOARD, launch, Pages, problem, started, TAB  # noqa: E402

SITE = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SITE.parent / "clients/python"))
import decline  # noqa: E402  The library's own answers are the expected values.

INDEX = json.loads((BUILD / "search-index.json").read_text(encoding="utf-8"))

# The homepage's pairs on the old site: held for review, recurring stop, lost or stolen and unauthorized ACH.
HELD = (("authorize.net", "json", "transactionResponse.responseCode", "4"), ("paypal", "payflow-gateway", "RESULT", "126"))
RECURRING = (("braintree", "node", "merchantAdviceCode", "21"), ("worldpay", "access-card-payments-v7", "advice.code", "21"))
LOST = (("braintree", "node", "processorResponseCode", "2012"), ("checkout.com", "payments-201", "response_code", "30041"))
ACH = (("nacha", "ach", "returnCode", "R10"), ("dwolla", "ach-transfers", "code", "R10"))
# The same provider and code in two fields. The labels add the API and field.
SAME_CODE = (("authorize.net", "json", "transactionResponse.responseCode", "4"),
             ("authorize.net", "json", "transactionResponse.cavvResultCode", "4"))
# The homepage's recurring stop pair. Only the error kind differs.
HOME_STOP = (("nmi", "direct-post", "response_code", "262"), ("worldpay", "access-card-payments-v7", "advice.code", "21"))
# Three codes from the old test's selection.
THREE = (("braintree", "node", "processorResponseCode", "2000"), ("stripe", "v1", "error.decline_code", "do_not_honor"),
         ("iso8583", "iso8583tool-spec87ascii", "39", "05"))
# Three fields with the same code, one of them with a space in its name.
ESCAPED = (("authorize.net", "card-present-nvp", "Reason Code", "4"), *SAME_CODE)
# Paused transfers, a retired card with a step that is not a stop, and a reverified card with no stop.
WARNINGS = (("dwolla", "ach-failure-events", "topic", "customer_suspended"), ("stripe", "v1", "error.decline_code", "lost_card"),
            ("affinipay", "chargeio-v1", "messages[].code", "card_number_incorrect"))
# The same step and the same retired card: one shared step, in the warning style.
RETIRED = (("stripe", "v1", "error.decline_code", "lost_card"), ("stripe", "v1", "error.decline_code", "stolen_card"))

FIELDS = {"Next step": "baseAction", "Card status": "cardStatus", "Meaning": "processorText", "Reason": "reason",
          "Field": "field", "API": "api", "Processor": "processor", "Error kind": "errorKind", "Audience": "audience"}
# The rows that say what to do. Only these are marked where the codes differ.
DECISIONS = ("Next step", "Card status", "Reason", "Error kind", "Audience")
STOPS = ("stop", "stop_recurring", "pause_customer_transfers")

# The page's own title, description and address. Link previews show them for every comparison.
TITLE = "Compare Codes · Decline"
DESCRIPTION = "Compare two or three payment codes side by side: what each means, the next step and the sources."
ADDRESS = "https://pwngh.github.io/decline/compare/"

INVALID = "This comparison link needs two or three distinct catalog rows. Search for codes to compare."
MISSING = "A linked code is missing from this catalog. Select two or three available codes to compare."
EMPTY = "Choose two or three codes in search, then select Compare."
NO_SCRIPT = ("The comparison runs in your browser and needs JavaScript. "
             "Each code\N{RIGHT SINGLE QUOTATION MARK}s provider page lists the same details and sources.")
LOADING = "Loading the comparison\N{HORIZONTAL ELLIPSIS}"
MARKER = "PRIVATE_DEBUG_TEXT_381"


def wording(name):
    """The site's sentence for each value of a catalog field, from app/content/meanings.ts."""
    source = (SITE / "app/content/meanings.ts").read_text(encoding="utf-8")
    block = re.search(rf"export const {name}\b[^=]*= {{\n(.*?)\n}};", source, re.S).group(1)
    return dict(re.findall(r'^\s*(\w+):\s*"([^"]*)",?$', block, re.M))


ACTIONS = wording("ACTIONS")
CARD_STATUSES = wording("CARD_STATUSES")


def row_id(*key):
    """A row's id on its provider page: the catalog key, with `~` for the URL escape character."""
    return "code:" + ":".join(quote(part, safe="-_.~").replace("%", "~") for part in key)


def link(site, keys):
    return site + "compare/?" + urlencode([("compare", row_id(*key)) for key in keys])


@cache
def expected(key):
    """What the page should show for one row: the library's answer, with the provider's name and page."""
    processor, api, field, code = key
    result = decline.lookup({"processor": processor, "api": api, "field": field, "code": code})
    assert "sources" in result, key
    name, path = INDEX["scopes"]["|".join(key[:3])]
    return {**result, "id": row_id(*key), "provider": name, "href": f"{BASE}{path}#{row_id(*key)}"}


def label(value):
    """'avs_partial_match' becomes 'AVS partial match'."""
    text = value.replace("_", " ")
    text = text[:1].upper() + text[1:]
    return re.sub(r"^(Avs|Cvv|Cavv|Ach) ", lambda word: word[0].upper(), text)


def next_step(record):
    text = ACTIONS[record["baseAction"]]
    card = record["cardStatus"]
    if card != "unknown" and not (card == "reverify" and record["baseAction"] == "reverify_card"):
        text += " " + CARD_STATUSES[card]
    return text


def is_stop(record):
    return record["cardStatus"] == "retire" or record["baseAction"] in STOPS


def column_labels(records):
    """The provider's name, with the API and field when another column has the same provider and code."""
    return [" · ".join([r["provider"], r["api"], r["field"]])
            if any(o is not r and o["processor"] == r["processor"] and o["code"] == r["code"] for o in records)
            else r["provider"] for r in records]


def short_name(record, records):
    """The shortest name that tells a code apart from the others compared."""
    peers = [o for o in records if o is not record and o["provider"] == record["provider"] and o["code"] == record["code"]]
    for name in (lambda r: r["provider"], lambda r: r["field"].split(".")[-1], lambda r: r["api"], lambda r: r["field"]):
        if all(name(other) != name(record) for other in peers):
            return f"{name(record)} {record['code']}"
    return " ".join([record["provider"], record["api"], record["field"], record["code"]])


def chip(record, records):
    """The search dialog's label for a picked code."""
    return f"{short_name(record, records)} \N{MULTIPLICATION SIGN}"


def joined(items):
    """'a', 'a and b' or 'a, b and c'."""
    return f"{', '.join(items[:-1])} and {items[-1]}" if len(items) > 1 else "".join(items)


def differing(records):
    """The rows that say what to do and hold more than one value, in the table's order."""
    return [name for name in DECISIONS if len({r[FIELDS[name]] for r in records}) > 1]


def differences(records):
    """The sentence above the table."""
    differs = differing(records)
    return (f"Differs in {joined([name.lower() for name in differs])}." if differs
            else f"Same {joined([name.lower() for name in DECISIONS])}.")


def titles(page):
    """Every title the page shows, in order, across its navigations."""
    seen = []
    page.expose_function("reportTitle", seen.append)
    page.add_init_script("""{
        let last;
        new MutationObserver(() => {
            if (document.title !== last) reportTitle(last = document.title);
        }).observe(document, {childList: true, subtree: true, characterData: true});
    }""")
    return seen


def watch(page, site, expected_errors=()):
    """Console errors and warnings, uncaught errors and requests to any other server."""
    problems = []

    def console(message):
        if problem(message) and not any(text in message.text for text in expected_errors):
            problems.append(message.text)

    page.on("console", console)
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("request", lambda request: None if request.url.startswith((site, "data:")) else problems.append(request.url))
    return problems


def catalog_requests(page, site):
    seen = []
    page.on("request", lambda request: seen.append(request) if request.url.startswith(site + "catalog.json") else None)
    return seen


def fits(page):
    return page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def body_row(table, name):
    """A row by its heading, which ends in Differs where the codes differ."""
    return table.get_by_role("rowheader", name=re.compile(rf"^{re.escape(name)}( Differs)?$")).locator("..")


def check_comparison(page, keys):
    """The page shows each row as the library describes it, in the linked order, and fits the window."""
    records = [expected(key) for key in keys]
    labels = column_labels(records)
    shared = len({(r["baseAction"], r["cardStatus"]) for r in records}) == 1
    differs = differing(records)
    main = page.locator("main")
    overview = main.locator(".compare-overview")
    expect(overview).to_be_visible()
    assert parse_qsl(urlsplit(page.url).query) == [("compare", r["id"]) for r in records], page.url
    # Once the catalog has found the codes, the tab names them. Link previews and the address keep the page's own text.
    names = joined([short_name(r, records) for r in records])
    expect(page).to_have_title(f"Compare {names} · Decline")
    head = page.locator("head")
    expect(head.locator("title")).to_have_count(1)
    expect(head.locator('meta[name="description"]')).to_have_attribute(
        "content", f"Compare {names} side by side. {differences(records)}")
    expect(head.locator('meta[property="og:title"]')).to_have_attribute("content", TITLE)
    expect(head.locator('meta[property="og:description"]')).to_have_attribute("content", DESCRIPTION)
    expect(head.locator('meta[property="og:url"]')).to_have_attribute("content", ADDRESS)
    expect(head.locator('link[rel="canonical"]')).to_have_attribute("href", ADDRESS)
    expect(main.get_by_text("This page was built with catalog")).to_have_count(0)

    cards = overview.get_by_role("article")
    expect(cards).to_have_count(len(records))
    for card, record in zip(cards.all(), records):
        code = card.get_by_role("link")
        expect(code).to_have_text(record["code"])
        expect(code).to_have_attribute("href", record["href"])
        expect(code).to_have_accessible_name(" ".join([record["provider"], record["api"], record["field"], record["code"]]))
        expect(card.get_by_role("heading", level=3)).to_have_text(f"{record['provider']} {record['code']}")
        expect(card.locator(":scope > code")).to_have_text(f"{record['api']} / {record['field']}")
        expect(card.locator(":scope > strong")).to_have_text(label(record["reason"]))
        expect(card.locator(":scope > div")).to_have_text(record["processorText"])

    # One step for all only when the action and the saved-card instruction both agree.
    steps = overview.locator(".compare-step")
    expect(steps).to_have_count(1 if shared else len(records))
    expect(overview.locator(":scope > .compare-step")).to_have_count(int(shared))
    expect(steps.locator("b")).to_have_text(["Same next step"] if shared else [])
    for step, record in zip(steps.all(), records[:1] if shared else records):
        expect(step).to_have_text(("Same next step" if shared else "") + next_step(record))
        if is_stop(record):
            expect(step).to_contain_class("compare-warning")
        else:
            expect(step).not_to_contain_class("compare-warning")

    region = main.get_by_role("region", name="Compared codes")
    expect(region).to_have_attribute("tabindex", "0")
    table = region.get_by_role("table", name="Code comparison")
    expect(table.locator("thead th")).to_have_text(["Code", *[f"{l} {r['code']}" for l, r in zip(labels, records)]])
    heads = table.locator("thead a")
    expect(heads).to_have_text([r["code"] for r in records])
    assert heads.evaluate_all("links => links.map(link => link.getAttribute('href'))") == [r["href"] for r in records]
    # Only the rows that say what to do and differ are marked, and the sentence above the table names them.
    expect(table.locator("tbody th[scope=row]")).to_have_text(
        [f"{name} Differs" if name in differs else name for name in FIELDS] + ["Sources"])
    marked = table.locator("tbody tr").evaluate_all("rows => rows.map(row => row.classList.contains('differs'))")
    assert marked == [name in differs for name in FIELDS] + [False], (marked, differs)
    badges = table.locator(".compare-differs")
    expect(badges).to_have_count(len(differs))
    for badge in badges.all():
        expect(badge).to_be_visible()
    expect(table).to_have_accessible_description(differences(records))
    sentence = main.locator(f"#{table.get_attribute('aria-describedby')}")
    expect(sentence).to_have_text(differences(records))
    expect(sentence).to_be_visible()
    for name, key in FIELDS.items():
        cells = body_row(table, name).locator("td")
        expect(cells).to_have_text([r[key] for r in records])
        assert cells.evaluate_all("cells => cells.map(cell => cell.dataset.record)") == [
            f"{l} · {r['code']}" for l, r in zip(labels, records)], name
    # Each next step that stops something, or retires the card, is marked on its own, as in the overview.
    steps_row = body_row(table, "Next step")
    expect(steps_row).not_to_contain_class("warning")
    assert steps_row.locator("td").evaluate_all("cells => cells.map(cell => cell.classList.contains('warning'))") == [
        is_stop(r) for r in records], [r["id"] for r in records]
    # Only the first code with each reason offers a search for it.
    reasons = list(dict.fromkeys(r["reason"] for r in records))
    buttons = body_row(table, "Reason").get_by_role("button")
    expect(buttons).to_have_text(reasons)
    for button, reason in zip(buttons.all(), reasons):
        expect(button).to_have_accessible_name(f"Find codes with reason {reason}")

    sources = body_row(table, "Sources").locator("td")
    expect(sources).to_have_count(len(records))
    for cell, record in zip(sources.all(), records):
        cited = record["sources"]
        expect(cell.locator("li")).to_have_count(len(cited))
        expect(cell.locator("blockquote")).to_have_text([s["quote"] for s in cited])
        expect(cell.get_by_role("link")).to_have_text([urlsplit(s["url"]).hostname for s in cited])
        expect(cell.locator("time")).to_have_text([s["checkedAt"] for s in cited])
        shown = cell.locator("li").evaluate_all("""items => items.map(item => {
            const link = item.querySelector("a");
            return [link.getAttribute("href"), link.target, link.rel, link.getAttribute("aria-describedby"),
                    item.querySelector("time").dateTime];
        })""")
        assert shown == [[s["url"], "_blank", "noopener noreferrer", "external", s["checkedAt"]] for s in cited], shown
    expect(sources.get_by_role("link").first).to_have_accessible_description("Opens in a new tab.")

    assert fits(page), "The page scrolls sideways."
    assert region.evaluate("region => region.scrollWidth <= region.clientWidth"), "The table scrolls sideways."
    return records


def check_focus_clearance(page):
    """Each link and button in the table, reached by keyboard on the way down and back up, is inside the table's box
    and the window, and nothing covers it."""
    region = page.get_by_role("region", name="Compared codes")
    stops = region.locator("a:visible, button:visible")
    count = stops.count()
    region.focus()
    for step, index in enumerate([*range(count), *range(count - 2, -1, -1)]):
        page.keyboard.press(TAB if step < count else "Shift+" + TAB)
        item = stops.nth(index)
        expect(item).to_be_focused()
        # The page finishes bringing a focused link into view before its next frame.
        miss = page.evaluate("""() => new Promise(requestAnimationFrame).then(() => {
            const link = document.activeElement;
            const scroll = link.closest(".compare-scroll");
            const box = scroll.getBoundingClientRect();
            const range = document.createRange();
            range.selectNodeContents(link);
            const text = range.getBoundingClientRect();
            const left = box.left + scroll.clientLeft;
            const line = range.getClientRects()[0];
            const top = document.elementFromPoint((line.left + line.right) / 2, (line.top + line.bottom) / 2);
            if (text.left >= left - 1 && text.right <= left + scroll.clientWidth + 1 && text.left >= 0
                && text.right <= innerWidth && text.top >= -1 && text.bottom <= innerHeight + 1 && link.contains(top)) {
                return null;
            }
            return {text: [text.left, text.top, text.right, text.bottom].map(Math.round),
                    box: [left, scroll.clientWidth].map(Math.round), window: [innerWidth, innerHeight],
                    scrolled: Math.round(scrollY), covered: top && top.cloneNode(false).outerHTML};
        })""")
        assert miss is None, (item.inner_text(), miss)


def search_dialog(page):
    return page.get_by_role("dialog", name="Search codes")


def check_choose_and_compare(browser, site):
    """Codes picked in search open the comparison page. Its link reopens it, and Change codes edits the picks."""
    for width in (390, 1280):
        context = browser.new_context(viewport={"width": width, "height": 820}, **CLIPBOARD)
        requests = []
        context.on("request", lambda request: requests.append(request.url + (request.post_data or "")))
        page = context.new_page()
        problems = watch(page, site)
        page.goto(site + "docs/")
        started(page)
        page.locator(".search-trigger").click()
        dialog = search_dialog(page)
        query = dialog.get_by_role("combobox")
        expect(query).to_be_focused()
        query.press_sequentially(MARKER)
        expect(dialog.get_by_text("No matching codes.", exact=True)).to_be_visible()
        add = dialog.get_by_role("button", name="Compare", exact=True)
        for i, (processor, _, field, code) in enumerate(THREE):
            query.fill(f"processor:{processor} field:{field} {code}")
            expect(dialog.locator("[role=option] .search-code").first).to_have_text(code)
            add.focus()
            page.keyboard.press("Enter")
            expect(add).to_be_disabled()
            if i == 0:
                expect(dialog.get_by_role("button", name="Compare 1 code")).to_be_disabled()
        expect(dialog.locator(".compare-chip")).to_have_text([chip(expected(key), [expected(k) for k in THREE])
                                                              for key in THREE])
        query.fill("processor:braintree field:processorResponseCode 2001")
        expect(dialog.locator("[role=option] .search-code").first).to_have_text("2001")
        expect(add).to_be_disabled()
        assert not any(url.startswith(site + "catalog.json") for url in requests), "Search loaded the catalog."

        dialog.get_by_role("button", name="Compare 3 codes").click()
        expect(page).to_have_url(re.compile(re.escape(site + "compare/?")))
        check_comparison(page, THREE)
        check_focus_clearance(page)

        page.get_by_role("button", name="Copy comparison link").click()
        expect(page.get_by_text("Comparison link copied.", exact=True)).to_be_visible()
        shared = page.evaluate("navigator.clipboard.readText()")
        parts = urlsplit(shared)
        assert parse_qsl(parts.query) == [("compare", row_id(*key)) for key in THREE], shared
        assert (parts.scheme, parts.netloc, parts.path, parts.fragment) == ("http", urlsplit(site).netloc, BASE + "compare/", "")

        # The copied link opens the same comparison in a new tab, with one catalog request and no referrer.
        other = context.new_page()
        other_problems = watch(other, site)
        catalog = catalog_requests(other, site)
        other.goto(shared)
        started(other)
        check_comparison(other, THREE)
        other.wait_for_timeout(300)
        assert [request.url for request in catalog] == [site + "catalog.json"], catalog
        # A response from the HTTP cache reports Chrome's provisional headers, where no referrer is "".
        assert not catalog[0].all_headers().get("referer"), catalog[0].all_headers()
        assert not other_problems, other_problems
        other.close()

        # Change codes opens search with the compared codes picked. Removing one compares the other two.
        page.get_by_role("button", name="Change codes").click()
        expect(dialog.locator(".compare-chip")).to_have_text([chip(expected(key), [expected(k) for k in THREE])
                                                              for key in THREE])
        expect(dialog.get_by_role("button", name="Compare 3 codes")).to_be_enabled()
        dialog.get_by_role("button", name=re.compile("^Remove Stripe ")).click()
        dialog.get_by_role("button", name="Compare 2 codes").click()
        expect(page).to_have_url(re.compile(re.escape(site + "compare/?compare=") + "[^&]*&compare=[^&]*$"))
        check_comparison(page, (THREE[0], THREE[2]))
        change = page.get_by_role("button", name="Change codes")
        change.click()
        expect(dialog.locator(".compare-chip")).to_have_count(2)
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        expect(change).to_be_focused()

        # Nothing typed into search leaves the tab or stays in storage.
        assert all(MARKER not in request for request in requests)
        assert MARKER not in page.url and MARKER not in shared
        assert page.evaluate("sessionStorage.length + localStorage.length") == 0
        assert not problems, problems
        context.close()


def check_pairs(browser, site):
    """The old homepage's pairs and other comparisons of two and three rows, on a phone and a desktop."""
    for width in (320, 390, 1280):
        page = browser.new_page(viewport={"width": width, "height": 844})
        problems = watch(page, site)
        for keys in (HELD, RECURRING, LOST, ACH, SAME_CODE, RETIRED, THREE, ESCAPED, WARNINGS, HOME_STOP):
            page.goto(link(site, keys))
            started(page)
            check_comparison(page, keys)
            steps = page.locator(".compare-step")
            table = page.get_by_role("table", name="Code comparison")
            if keys == RECURRING:
                expect(steps).to_have_text(["Same next step" + ACTIONS["stop_recurring"]])
                expect(steps).to_contain_class("compare-warning")
                expect(steps).to_be_in_viewport(ratio=1)
                expect(table).to_have_accessible_description(
                    "Same next step, card status, reason, error kind and audience.")
            elif keys in (HELD, ACH):
                expect(steps).to_have_count(1)
                expect(steps).not_to_contain_class("compare-warning")
            elif keys == LOST:
                # The same action with a different card instruction is a different next step.
                expect(page.locator(".compare-warning")).to_have_count(2)
                expect(steps.last).to_contain_text(CARD_STATUSES["retire"])
                expect(steps.first).not_to_contain_text(CARD_STATUSES["retire"])
                expect(page).to_have_title("Compare Braintree 2012 and Checkout.com 30041 · Decline")
                expect(table).to_have_accessible_description("Differs in card status and error kind.")
            elif keys == RETIRED:
                expect(steps).to_have_text(["Same next step" + ACTIONS["ask_new_card"] + " " + CARD_STATUSES["retire"]])
                expect(steps).to_contain_class("compare-warning")
            elif keys == WARNINGS:
                expect(steps).to_have_count(3)
                expect(steps.nth(0)).to_contain_class("compare-warning")
                expect(steps.nth(1)).to_contain_class("compare-warning")
                expect(steps.nth(2)).not_to_contain_class("compare-warning")
                expect(steps.nth(2)).to_have_text(ACTIONS["fix_request"] + " " + CARD_STATUSES["reverify"])
                expect(table).to_have_accessible_description(
                    "Differs in next step, card status, reason, error kind and audience.")
            elif keys == HOME_STOP:
                # gateway_state against network_advice
                expect(table).to_have_accessible_description("Differs in error kind.")
                expect(table.locator("tbody tr.differs > th")).to_have_text(["Error kind Differs"])
            elif keys in (SAME_CODE, ESCAPED):
                expect(page.locator("thead th[scope=col]")).to_contain_text([key[2] for key in keys])
            if keys == SAME_CODE:
                expect(page).to_have_title("Compare responseCode 4 and cavvResultCode 4 · Decline")
            check_focus_clearance(page)
        assert not problems, problems
        page.close()


def check_column_headings(browser, site):
    """Reading down a column, it still says whose it is. The old dialog pinned the headings above the rows."""
    unnamed = []
    for width in (390, 1280):
        page = browser.new_page(viewport={"width": width, "height": 844})
        problems = watch(page, site)
        for keys in (RECURRING, THREE):
            page.goto(link(site, keys))
            started(page)
            table = page.get_by_role("table", name="Code comparison")
            expect(table).to_be_visible()
            # Each heading stands over its own column.
            misplaced = table.evaluate("""table => [...table.tBodies[0].rows[0].cells].slice(1).filter(cell => {
                const heading = table.tHead.rows[0].cells[cell.cellIndex].getBoundingClientRect();
                const box = cell.getBoundingClientRect();
                const middle = (heading.left + heading.right) / 2;
                return middle < box.left || middle > box.right;
            }).map(cell => cell.dataset.record)""")
            assert not misplaced, (width, misplaced)
            for cell in body_row(table, "Sources").locator("td").all():
                source = cell.get_by_role("link").last
                source.focus()
                if not source.evaluate("""link => {
                    const cell = link.closest("td");
                    const heading = cell.closest("table").tHead.rows[0].cells[cell.cellIndex].getBoundingClientRect();
                    const label = getComputedStyle(cell, "::before");
                    return heading.top >= 0 && heading.bottom <= innerHeight
                        || label.display !== "none" && label.content.includes(cell.dataset.record);
                }"""):
                    unnamed.append(f"{width}px: {cell.get_attribute('data-record')}")
        assert not problems, problems
        page.close()
    assert not unnamed, f"No heading or label in view at the last source of {unnamed}"


def check_code_links(browser, site):
    """Each code links to its own row on the provider's page."""
    page = browser.new_page(viewport={"width": 1280, "height": 844})
    problems = watch(page, site)
    for keys, place in ((ESCAPED, ".compare-overview"), (RECURRING, "thead"), (ACH, ".compare-overview")):
        for i, key in enumerate(keys):
            page.goto(link(site, keys))
            started(page)
            record = expected(key)
            page.locator(place).get_by_role("link").nth(i).click()
            expect(page).to_have_url(site.removesuffix(BASE) + record["href"])
            # A large provider page can take seconds to finish loading, and only then is its row the target.
            page.wait_for_load_state()
            row = page.locator("tr:target")
            expect(row).to_have_attribute("id", record["id"])
            expect(row).to_be_in_viewport()
            expect(row.locator(".row-scope")).to_contain_text(f"{record['provider']} · {record['api']}")
            expect(row.locator('[data-label="Next step"]')).to_have_text(record["baseAction"])
    page.go_back()
    check_comparison(page, ACH)
    assert not problems, problems
    page.close()


def check_copy_fallback(browser, site):
    """When the browser refuses the clipboard, the link is offered for a manual copy."""
    context = browser.new_context(**CLIPBOARD)
    page = context.new_page()
    problems = watch(page, site)
    page.goto(link(site, SAME_CODE))
    started(page)
    check_comparison(page, SAME_CODE)
    page.evaluate("void (navigator.clipboard.writeText = () => Promise.reject(new Error('Denied')))")
    page.get_by_role("button", name="Copy comparison link").click()
    manual = page.get_by_label("Use your system copy command.")
    expect(manual).to_be_focused()
    copied = manual.input_value()
    assert parse_qsl(urlsplit(copied).query) == [("compare", row_id(*key)) for key in SAME_CODE], copied
    assert copied.startswith(site + "compare/?"), copied
    manual.blur()
    expect(manual).to_have_count(0)
    page.goto(copied)
    check_comparison(page, SAME_CODE)
    assert not problems, problems
    context.close()


def check_reason_search(browser, site):
    """A reason opens search for every code with that reason."""
    page = browser.new_page()
    problems = watch(page, site)
    for keys in (RECURRING, SAME_CODE):
        page.goto(link(site, keys))
        started(page)
        reason = check_comparison(page, keys)[-1]["reason"]
        button = page.get_by_role("button", name=f"Find codes with reason {reason}")
        button.click()
        dialog = search_dialog(page)
        query = dialog.get_by_role("combobox")
        expect(query).to_have_value(f"reason:{reason}")
        expect(query).to_be_focused()
        count = sum(row[1] == reason for rows in INDEX["entriesByScope"].values() for row in rows)
        expect(dialog.locator(".search-count")).to_have_text(f"{count} result{'' if count == 1 else 's'}")
        titles = dialog.locator("[role=option] .search-action").evaluate_all("spans => spans.map(span => span.title)")
        assert titles and all(title.startswith(f"{reason} · ") for title in titles), titles
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        expect(button).to_be_focused()
    assert not problems, problems
    page.close()


def check_reason_keeps_picks(browser, site):
    """The old dialog went back to search with the compared codes still picked, ready to swap one."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(link(site, SAME_CODE))
    started(page)
    records = check_comparison(page, SAME_CODE)
    page.get_by_role("button", name=f"Find codes with reason {records[0]['reason']}").click()
    dialog = search_dialog(page)
    expect(dialog.get_by_role("combobox")).to_have_value(f"reason:{records[0]['reason']}")
    expect(dialog.locator(".search-count")).to_contain_text("result")
    expect(dialog.locator(".compare-chip")).to_have_text([chip(record, records) for record in records])
    expect(dialog.get_by_role("button", name="Compare 2 codes")).to_be_enabled()
    assert not problems, problems
    page.close()


def check_invalid_links(browser, site):
    """A link that cannot name two or three rows says so, and offers search with the rows it does name. The title stays
    the page's own, so nothing from the link reaches the tab or its history."""
    a, b, c, d = (row_id(*key) for key in (*THREE, HELD[0]))
    # The fourth value says whether the catalog has to load to tell. A fifth names a code as a, b or c.
    cases = (
        ([a], INVALID, [a], False),
        ([a, b, c, d], INVALID, [a, b, c], False),
        ([a, a], INVALID, [a], False),
        ([a, b, a], INVALID, [a, b], False),
        # A malformed or cut-off id names no row, as the published site said.
        ([a, "missing-code-id"], MISSING, [a], False),
        ([a, ""], MISSING, [a], False),
        ([a, "code:stripe:v1:error.decline_code"], MISSING, [a], False),
        ([a, "code:stripe:v1:error.decline_code:lost_card:more"], MISSING, [a], False),
        ([a, "code:authorize.net:card-present-nvp:Reason~2xCode:4"], MISSING, [a], False),
        ([a, "code:authorize.net:card-present-nvp:Reason~2aCode:4"], MISSING, [a], False),
        ([a, "code:stripe:v1:error.decline_code:not_a_listed_code"], MISSING, [a], True),
        ([a, "code:braintree:node:processorResponseCode:9999"], MISSING, [a], True),
        ([a, "code:authorize.net:json:transactionResponse.avsResultCode:~41"], MISSING, [a], True),
        ([a, "code:acme-pay:v1:status:declined"], MISSING, [a], True),
        ([a, "code:stripe:v1:error.decline_code:~FF"], MISSING, [a], True),
        ([a, f"code:stripe:v1:error.decline_code:{MARKER}"], MISSING, [a], True),
        # A link that names codes both ways is read neither way.
        ([a, b], INVALID, [a, b], False, ("a", c)),
    )
    page = browser.new_page(viewport={"width": 320, "height": 700})
    problems = watch(page, site)
    catalog = catalog_requests(page, site)
    shown = titles(page)
    for ids, message, picks, loads, *named in cases:
        catalog.clear()
        page.goto(site + "compare/?" + urlencode([("compare", i) for i in ids] + named))
        started(page)
        main = page.locator("main")
        expect(main.get_by_role("status")).to_have_text(message)
        expect(page).to_have_title(TITLE)
        expect(main.locator(".compare-overview, table")).to_have_count(0)
        assert fits(page)
        page.wait_for_timeout(200)
        # A link with the wrong number of ids, a repeated id or a malformed id never loads the catalog.
        # Only the catalog can say whether a well-formed id names a row.
        assert len(catalog) == loads, (ids, [request.url for request in catalog])
        search = main.get_by_role("button", name="Search codes")
        search.click()
        dialog = search_dialog(page)
        records = [expected(next(key for key in (*THREE, HELD[0]) if row_id(*key) == i)) for i in picks]
        expect(dialog.locator(".compare-chip")).to_have_text([chip(record, records) for record in records])
        count = len(picks)
        expect(dialog.get_by_role("button", name=f"Compare {count} code{'' if count == 1 else 's'}")).to_be_enabled(
            enabled=count > 1)
        for bad in set(ids) - {a, b, c, d, ""}:
            expect(dialog).not_to_contain_text(bad)
        page.keyboard.press("Escape")
        expect(dialog).to_have_count(0)
        expect(search).to_be_focused()
    assert set(shown) == {TITLE}, shown
    assert not problems, problems
    page.close()


def check_empty(browser, site):
    """Without codes the page explains how to choose them. A search link still opens search."""
    page = browser.new_page(viewport={"width": 390, "height": 844})
    problems = watch(page, site)
    catalog = catalog_requests(page, site)
    page.goto(site + "compare/")
    started(page)
    main = page.locator("main")
    expect(main.get_by_role("status")).to_have_text(EMPTY)
    expect(page).to_have_title(TITLE)
    assert fits(page)
    main.get_by_role("button", name="Search codes").click()
    dialog = search_dialog(page)
    expect(dialog.get_by_role("combobox")).to_have_value("")
    expect(dialog.locator(".compare-chip")).to_have_count(0)
    page.keyboard.press("Escape")
    page.goto(site + "compare/?q=R01")
    started(page)
    expect(main.get_by_role("status")).to_have_text(EMPTY)
    expect(dialog.get_by_role("combobox")).to_have_value("R01")
    expect(dialog.locator("[role=option] .search-code").first).to_have_text("R01")
    page.wait_for_timeout(200)
    assert not catalog, [request.url for request in catalog]
    assert not problems, problems
    page.close()


def check_catalog_once(browser, site):
    """A valid link fetches catalog.json once, without the codes or a referrer, and not the search index."""
    page = browser.new_page()
    problems = watch(page, site)
    seen = []
    page.on("request", seen.append)
    page.goto(link(site, ESCAPED))
    started(page)
    check_comparison(page, ESCAPED)
    page.wait_for_timeout(500)
    catalog = [request for request in seen if "catalog.json" in request.url]
    assert [request.url for request in catalog] == [site + "catalog.json"], [request.url for request in catalog]
    assert catalog[0].method == "GET" and not catalog[0].all_headers().get("referer"), catalog[0].all_headers()
    assert not any("search-index" in request.url for request in seen)
    assert not problems, problems
    page.close()


def check_catalog_failure(browser, site):
    """A failed catalog load offers Try again, retries only when asked and then shows the comparison."""
    page = browser.new_page()
    problems = watch(page, site, expected_errors=("status of 503",))
    seen = []
    held = []

    def respond(route):
        seen.append(route.request.url)
        if len(seen) == 1:
            route.fulfill(status=503, body="Unavailable")
        else:
            held.append(route)

    page.route(site + "catalog.json", respond)
    page.goto(link(site, LOST))
    started(page)
    status = page.locator("main").get_by_role("status")
    expect(status).to_have_text("The catalog could not be loaded.")
    retry = page.get_by_role("button", name="Try again")
    expect(retry).to_be_visible()
    expect(page.locator(".compare-overview")).to_have_count(0)
    # Until the catalog has found the codes, the title does not name them.
    expect(page).to_have_title(TITLE)
    assert fits(page)
    page.wait_for_timeout(1500)
    assert len(seen) == 1, seen
    retry.click()
    expect(status).to_have_text(LOADING)
    expect(page).to_have_title(TITLE)
    for _ in range(250):
        if held:
            break
        page.wait_for_timeout(20)
    held.pop().continue_()
    check_comparison(page, LOST)
    # Try again went away, so focus moved to the comparison.
    expect(page.get_by_role("heading", name="Overview")).to_be_focused()
    assert len(seen) == 2, seen
    assert not problems, problems
    page.close()


def check_version_notice(browser, site):
    """A catalog newer than the page is used, with a note to reload."""
    built = INDEX["dataVersion"]
    page = browser.new_page()
    problems = watch(page, site)

    def newer(route):
        response = route.fetch()
        route.fulfill(response=response, json={**response.json(), "dataVersion": "99.0.0"})

    page.route(site + "catalog.json", newer)
    page.goto(link(site, HELD))
    started(page)
    expect(page.locator("main .compare-status")).to_have_text(
        f"This page was built with catalog {built}, and the comparison uses catalog 99.0.0. Reload the page to match them.")
    expect(page.locator(".compare-overview article")).to_have_count(2)
    expect(page.get_by_role("table", name="Code comparison")).to_be_visible()
    assert not problems, problems
    page.close()


def check_without_scripts(browser, site):
    """Without JavaScript the page says the comparison needs it. Before the scripts run, it says it is loading."""
    for width in (320, 390, 1280):
        page = browser.new_page(viewport={"width": width, "height": 844}, java_script_enabled=False)
        problems = watch(page, site)
        catalog = catalog_requests(page, site)
        page.goto(link(site, HELD))
        main = page.locator("main")
        expect(main.get_by_role("heading", level=1)).to_have_text("Compare Codes")
        expect(page).to_have_title(TITLE)
        expect(main.locator(".no-script")).to_have_text(NO_SCRIPT)
        expect(main.locator(".no-script")).to_be_visible()
        expect(main.get_by_text(LOADING)).to_be_hidden()
        expect(page.locator(".search-trigger")).to_be_hidden()
        assert fits(page)
        assert not catalog and not problems, problems
        page.close()

    page = browser.new_page(viewport={"width": 390, "height": 844})
    problems = watch(page, site)
    held = []
    page.route("**/entry.client-*.js", held.append)
    with page.expect_request("**/entry.client-*.js"):
        page.goto(link(site, HELD), wait_until="commit")
    main = page.locator("main")
    expect(main.get_by_text(LOADING)).to_be_visible()
    expect(main.locator(".no-script")).to_be_hidden()
    expect(page).to_have_title(TITLE)
    held.pop().continue_()
    started(page)
    check_comparison(page, HELD)
    expect(main.get_by_text(LOADING)).to_have_count(0)
    assert not problems, problems
    page.close()


def check_forced_colors(browser, site):
    """With forced colors a row where the codes differ keeps its edge and its mark, in every layout."""
    for width in (320, 390, 1280):
        page = browser.new_page(viewport={"width": width, "height": 844})
        page.emulate_media(forced_colors="active")
        problems = watch(page, site)
        page.goto(link(site, LOST))
        started(page)
        table = page.get_by_role("table", name="Code comparison")
        differs, same = (body_row(table, name).locator("th") for name in ("Card status", "Next step"))
        edge = "heading => getComputedStyle(heading).borderLeftColor"
        assert differs.evaluate(edge) != same.evaluate(edge), (width, differs.evaluate(edge))
        expect(differs).to_have_css("border-left-style", "solid")
        badge = differs.locator(".compare-differs")
        expect(badge).to_be_visible()
        expect(badge).to_have_css("border-top-style", "solid")
        assert not problems, problems
        page.close()


CHECKS = (check_choose_and_compare, check_pairs, check_column_headings, check_code_links, check_copy_fallback,
          check_reason_search, check_reason_keeps_picks, check_invalid_links, check_empty, check_catalog_once,
          check_catalog_failure, check_version_notice, check_without_scripts, check_forced_colors)


def main():
    # A cold page requests more assets at once than the default backlog on older Python runtimes.
    ThreadingHTTPServer.request_queue_size = 128
    failed = []
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        with sync_playwright() as driver:
            browser = launch(driver)
            # Every check runs, so one failure does not hide the others.
            for check in CHECKS:
                name = check.__name__.replace("_", " ")
                try:
                    check(browser, site)
                except Exception:
                    failed.append(name)
                    traceback.print_exc(file=sys.stdout)
                    print(name, "failed")
                else:
                    print(name, "passed")
            browser.close()
        server.shutdown()
    if failed:
        sys.exit(f"{len(failed)} of {len(CHECKS)} checks failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
