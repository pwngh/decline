"""Run against a served docs URL with Python Playwright and Chromium installed."""

import json
import re
import sys

from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from catalog_format import catalog_entries
from urllib.parse import parse_qsl, urlencode, urljoin, urlsplit

from playwright.sync_api import expect, sync_playwright


CODES = (
    ("braintree", "node", "processorResponseCode", "2000"),
    ("stripe", "v1", "error.decline_code", "do_not_honor"),
    ("iso8583", "iso8583tool-spec87ascii", "39", "05"),
)
ANCHORS = ["code:" + ":".join(key) for key in CODES]
MARKER = "PRIVATE_DEBUG_TEXT_381"


def check_table(page, keys):
    catalog = json.loads((Path(__file__).resolve().parents[1] / "data/catalog.json").read_bytes())
    rows = {tuple(row[k] for k in ("processor", "api", "field", "code")): row for row in catalog_entries(catalog)}
    pane = page.get_by_role("dialog", name="Compare codes")
    overview = pane.get_by_role("button", name="Overview")
    fields_button = pane.get_by_role("button", name="Fields & sources")
    expect(overview).to_have_attribute("aria-pressed", "true")
    cards = pane.get_by_role("article")
    expect(cards).to_have_count(len(keys))
    for card, key in zip(cards.all(), keys):
        expect(card.get_by_role("link")).to_have_text(key[3])
        expect(card.get_by_role("link")).to_have_attribute("href", re.compile(re.escape("#code:" + ":".join(key)) + "$"))
        expect(card).to_contain_text(rows[key]["processorText"])
    shared = len({(rows[key]["baseAction"], rows[key]["cardStatus"]) for key in keys}) == 1
    expect(pane.locator(".compare-step")).to_have_count(1 if shared else len(keys))
    expect(pane.locator(".compare-overview > .compare-step")).to_have_count(int(shared))
    if keys[0][2] == "merchantAdviceCode":
        warning = pane.locator(".compare-warning")
        expect(warning).to_contain_text("Stop the affected recurring payments")
        expect(warning).to_be_in_viewport(ratio=1)
    expect(pane.get_by_role("table")).to_have_count(0)
    region = pane.get_by_role("region", name="Compared codes")
    assert region.evaluate("e => e.scrollWidth <= e.clientWidth")
    fields_button.press("Enter")
    expect(fields_button).to_have_attribute("aria-pressed", "true")
    expect(overview).to_have_attribute("aria-pressed", "false")
    assert region.evaluate("e => e.scrollWidth <= e.clientWidth")
    table = pane.get_by_role("table")
    expect(table).to_be_visible()
    expect(table.locator("thead a")).to_have_text([key[3] for key in keys])
    fields = {"Processor": "processor", "API": "api", "Field": "field", "Meaning": "processorText", "Reason": "reason",
              "Next step": "baseAction", "Error kind": "errorKind", "Card status": "cardStatus", "Audience": "audience"}
    for label, field in fields.items():
        cells = table.get_by_role("rowheader", name=label, exact=True).locator("..").get_by_role("cell")
        expect(cells).to_have_text([rows[key][field] for key in keys])
    sources = table.get_by_role("rowheader", name="Sources", exact=True).locator("..").get_by_role("cell")
    for i, key in enumerate(keys):
        expected = rows[key]["sources"]
        cell = sources.nth(i)
        expect(cell.locator("blockquote")).to_have_text([s["quote"] for s in expected])
        expect(cell.get_by_role("link")).to_have_count(len(expected))
        for link, source in zip(cell.get_by_role("link").all(), expected):
            expect(link).to_have_attribute("href", source["url"])
            expect(cell).to_contain_text(source["checkedAt"])
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert pane.evaluate("e => e.scrollWidth <= e.clientWidth")
    return pane


def check_focus_clearance(table):
    links = table.get_by_role("link").all()
    for link in [*links, *reversed(links[:-1])]:
        link.focus()
        assert link.evaluate("""link => {
            const scroll = link.closest(".compare-scroll");
            const pinned = scroll.querySelector("th").getBoundingClientRect();
            const range = document.createRange();
            range.selectNodeContents(link);
            const text = range.getBoundingClientRect();
            const right = scroll.getBoundingClientRect().left + scroll.clientLeft + scroll.clientWidth;
            return text.left >= pinned.right - 1 && text.right <= right + 1;
        }"""), link.inner_text()


def open_shared(page, shared, *, fail_catalog=False, start_search=False):
    # Neither response can complete until both requests have started.
    index = urljoin(shared, "search-index.json")
    catalog = urljoin(shared, "inspect/data.json")
    held = {}

    def hold(route):
        held[route.request.url] = route
        if len(held) == 2:
            if fail_catalog:
                held[catalog].fulfill(status=503)
            else:
                held[catalog].continue_()

    page.route(index, hold)
    page.route(catalog, hold)
    with page.expect_request_finished(lambda r: r.url == catalog, timeout=5000) as received:
        page.goto(shared, wait_until="domcontentloaded")
    assert "referer" not in received.value.headers
    if start_search:
        page.get_by_role("dialog").get_by_role("combobox").fill(MARKER)
    held[index].continue_()
    page.unroute(index)
    page.unroute(catalog)


def check(browser, url, width=1280):
    chromium = browser.browser_type.name == "chromium"
    options = {"permissions": ["clipboard-read", "clipboard-write"]} if chromium else {}
    context = browser.new_context(viewport={"width": width, "height": 820}, **options)
    if not chromium:
        context.add_init_script("""Object.defineProperty(navigator, "clipboard",
            {value: {writeText: async text => { window.copied = text; }}});""")
    try:
        page = context.new_page()
        requests = []
        page.on("request", lambda r: requests.append(r.url + (r.post_data or "")))
        page.goto(url)
        page.keyboard.press("/")
        query = page.get_by_role("dialog").get_by_role("combobox")
        query.fill(MARKER)
        expect(page.get_by_text("No matching codes.", exact=True)).to_be_visible()
        add = page.get_by_role("button", name="Add to comparison", exact=True)
        for i, (processor, _, field, code) in enumerate(CODES):
            query.fill(f"processor:{processor} field:{field} {code}")
            expect(page.locator("[role=option] .search-code").first).to_have_text(code)
            add.focus()
            page.keyboard.press("Enter")
            expect(add).to_be_disabled()
            if i == 0:
                expect(page.get_by_role("button", name="Compare 1 code")).to_be_disabled()

        query.fill("processor:braintree field:processorResponseCode 2001")
        expect(page.locator("[role=option] .search-code").first).to_have_text("2001")
        expect(add).to_be_disabled()
        assert not any("compare.mjs" in req or "/inspect/" in req for req in requests)
        page.route("**/compare.mjs", lambda route: route.abort())
        page.get_by_role("button", name="Compare 3 codes").click()
        reload = page.get_by_role("button", name="Reload comparison")
        expect(reload).to_be_visible()
        page.unroute("**/compare.mjs")
        reload.click()
        pane = check_table(page, CODES)
        check_focus_clearance(pane.get_by_role("table"))
        assert parse_qsl(urlsplit(page.url).query) == [("compare", a) for a in ANCHORS]
        copy = pane.get_by_role("button", name="Copy comparison link")
        copy.click()
        shared = page.evaluate("navigator.clipboard.readText()" if chromium else "window.copied")
        assert parse_qsl(urlsplit(shared).query) == [("compare", a) for a in ANCHORS]
        assert not urlsplit(shared).fragment and urlsplit(shared).netloc == urlsplit(url).netloc
        assert all(MARKER not in req for req in requests)
        assert MARKER not in page.url and MARKER not in shared
        assert page.evaluate("sessionStorage.length + localStorage.length") == 0

        before = len(requests)
        open_shared(page, shared)
        pane = check_table(page, CODES)
        pane.get_by_role("button", name="Back to search").click()
        page.get_by_role("button", name="Remove Stripe", exact=False).click()
        page.get_by_role("button", name="Compare 2 codes").click()
        check_table(page, (CODES[0], CODES[2]))
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_have_count(0)

        for asset in ("search-index.json", "inspect/data.json"):
            assert requests[before:].count(urljoin(shared, asset)) == 1

        # A failed preload should be retried only on request, even if the index is slow.
        before = len(requests)
        catalog = urljoin(shared, "inspect/data.json")
        open_shared(page, shared, fail_catalog=True)
        retry = page.get_by_role("button", name="Retry loading sources")
        expect(retry).to_be_visible()
        assert requests[before:].count(catalog) == 1
        retry.click()
        page.get_by_role("button", name="Fields & sources").click()
        expect(page.locator(".compare-scroll blockquote").first).to_be_visible()
        assert requests[before:].count(catalog) == 2

        pair = urlencode([("compare", anchor) for anchor in ANCHORS[:2]])
        open_shared(page, urljoin(shared, "?" + pair), start_search=True)
        expect(page.get_by_text("No matching codes.", exact=True)).to_be_visible()
        expect(page.get_by_role("dialog", name="Compare codes")).to_have_count(0)
        assert all(MARKER not in req for req in requests)

        root = urljoin(shared, ".")
        before = len(requests)
        for other in ("missing-code-id", ANCHORS[2]):
            invalid = urlencode([("compare", ANCHORS[2]), ("compare", other)])
            page.goto(root + "?" + invalid)
            expect(page.get_by_role("dialog", name="Search codes")).to_be_visible()
            expect(page.get_by_role("button", name="Compare 1 code")).to_be_disabled()
            expect(page.get_by_role("dialog")).not_to_contain_text("missing-code-id")
        assert not any("/inspect/" in req or "load-catalog.mjs" in req for req in requests[before:])
        collision = [
            ("authorize.net", "json", "transactionResponse.responseCode", "4"),
            ("authorize.net", "json", "transactionResponse.cavvResultCode", "4"),
        ]
        page.goto(root + "?" + urlencode([("compare", "code:" + ":".join(key)) for key in collision]))
        pane = check_table(page, collision)
        expect(pane.locator("thead th[scope=col]")).to_contain_text([key[2] for key in collision])
        page.goto(root + "?q=R01")
        expect(page.get_by_role("dialog").get_by_role("combobox")).to_have_value("R01")
        page.get_by_role("dialog").get_by_role("button", name="Paste response").click()
        expect(page.get_by_label("Response", exact=True)).to_be_visible()
    finally:
        context.close()


def check_examples(browser, url):
    for width, js in ((320, False), (390, True), (1440, True)):
        page = browser.new_page(viewport={"width": width, "height": 844}, java_script_enabled=js)
        page.goto(urljoin(url, "index.html#compare"))
        section = page.locator("#compare")
        radio = section.get_by_role("radio", name="Held for review")
        expect(radio).to_be_checked()
        radio.focus()
        for i, (label, action) in enumerate((
            ("Held for review", "check_status_first"),
            ("Recurring stop", "stop_recurring"),
            ("Lost or stolen", "stop"),
            ("Unauthorized ACH", "treat_as_dispute"),
        )):
            if i:
                page.keyboard.press("ArrowRight")
            expect(section.get_by_role("radio", name=label)).to_be_checked()
            pair = section.locator(".compare-pair:visible")
            cards = pair.get_by_role("article")
            expect(cards).to_have_count(2)
            anchors = []
            for card in cards.all():
                expect(card.locator("strong")).to_have_text(re.compile(f" → {action}$"))
                expect(card.locator(".pair-source a")).to_have_attribute("href", re.compile("^https://"))
                expect(card.locator("details")).to_have_js_property("open", False)
                expect(card.locator(":scope > p")).to_be_visible()
                if label == "Recurring stop":
                    expect(card.locator(".pair-warning")).to_have_text("Stop affected recurring payments")
                if label == "Lost or stolen":
                    expect(cards.nth(1).locator(".pair-warning")).to_contain_text("Retire the card")
                anchors.append(urlsplit(card.locator("a").first.get_attribute("href")).fragment)
            detail = pair.locator(":scope > a")
            assert parse_qsl(urlsplit(detail.get_attribute("href")).query) == [("compare", a) for a in anchors]
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
            if label == "Lost or stolen":
                expect(cards).to_contain_text(["cardStatus unknown", "cardStatus retire"])
        cards.first.locator("summary").press("Enter")
        expect(cards.first.locator("blockquote")).to_be_visible()
        if js:
            section.get_by_role("button", name="Compare any codes").click()
            expect(page.get_by_role("dialog", name="Search codes")).to_be_visible()
            page.keyboard.press("Escape")
            expect(section.locator("#more")).to_be_focused()
            section.get_by_text("Recurring stop", exact=True).click()
            section.get_by_role("link", name="Compare full entries").click()
            check_table(page, [
                ("braintree", "node", "merchantAdviceCode", "21"),
                ("worldpay", "access-card-payments-v7", "advice.code", "21"),
            ])
            check_focus_clearance(page.get_by_role("dialog").get_by_role("table"))
            page.get_by_role("button", name="Overview").press("Enter")
            expect(page.locator(".compare-overview")).to_be_visible()
            page.keyboard.press("Escape")
            section.get_by_text("Lost or stolen", exact=True).click()
            section.get_by_role("link", name="Compare full entries").click()
            pane = page.get_by_role("dialog", name="Compare codes")
            expect(pane.locator(".compare-warning")).to_have_count(2)
            expect(pane.locator(".compare-warning").last).to_contain_text("Retire the card")
            expect(pane.locator(".compare-warning").first).not_to_contain_text("Retire the card")
        else:
            expect(detail).to_be_hidden()
            expect(section.locator("#more")).to_be_hidden()
        page.close()


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        check_examples(browser, sys.argv[1])
        for width in (390, 1280):
            check(browser, sys.argv[1], width)
        browser.close()
        print("Comparison selection, full entries, links, clipboard and navigation passed.")
