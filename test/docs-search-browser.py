"""Run against a served docs URL with Python Playwright and Chromium installed."""

import re
import sys
from urllib.parse import parse_qs, urljoin, urlsplit

from playwright.sync_api import expect, sync_playwright


def check(page, url):
    page.goto(url)
    page.get_by_role("button", name="Search codes").click()
    query = page.get_by_role("dialog").get_by_role("combobox")
    codes = page.locator("[role=option] .search-code")
    warning = page.locator(".search-warning")

    query.fill("processor:paypal field:RESULT -2")
    expect(page.get_by_text("No matching codes.", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name="Copy search link")).to_be_disabled()
    query.fill("processor:heartland -2")
    expect(codes.first).to_have_text("-2")
    assert set(codes.all_text_contents()) == {"-2"}

    query.fill("invalid_pin")
    expect(codes).to_have_text(["invalid_pin", "INVALID_PIN"])
    expect(warning).to_be_visible()
    query.fill("processor:stripe invalid_pin")
    expect(warning).to_be_hidden()

    share = page.get_by_role("button", name="Copy search link")

    def reopen(canonical):
        expect(share).to_be_enabled()
        share.click()
        expect(page.get_by_text("Search link copied.", exact=True)).to_be_visible()
        link = page.evaluate("navigator.clipboard.readText()")
        assert parse_qs(urlsplit(link).query) == {"q": [canonical]}
        page.goto(link)
        expect(query).to_have_value(canonical)

    # Search is forgiving, but shared links contain only exact catalog spellings.
    query.fill("processor:adyen field:resultCode AUTHORISED")
    expect(codes.first).to_have_text("Authorised")
    reopen("processor:adyen field:resultCode Authorised")
    query.fill("processor:stripe field:error.decline_code LOST--CARD")
    reopen("processor:stripe field:error.decline_code lost_card")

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


def check_results(browser, url):
    for width, height in ((320, 640), (390, 500), (1440, 900)):
        page = browser.new_page(viewport={"width": width, "height": height})
        page.goto(url)
        page.keyboard.press("/")
        pane = page.get_by_role("dialog")
        query = pane.get_by_role("combobox")
        filters = pane.get_by_role("button", name="Filters")
        expect(filters).to_have_attribute("aria-expanded", "false")
        filters.click()
        pane.get_by_role("button", name="processor:stripe cardStatus:retire").click()
        expect(query).to_be_focused()
        expect(filters).to_have_attribute("aria-expanded", "false")
        selected = pane.locator('[role=option][aria-selected="true"]')
        expect(selected.locator(".search-step")).to_contain_text("Retire card")
        query.fill("")
        pane.get_by_role("button", name="4", exact=True).click()
        expect(selected.locator(".search-field")).to_have_text("json / transactionResponse.responseCode")
        expect(selected.locator(".search-action")).to_have_text("Held for review → Check status first")
        expect(selected.locator(".search-meaning")).to_be_visible()
        expect(pane.locator(".search-meaning:visible")).to_have_count(1)
        add = pane.get_by_role("button", name="Add to comparison")
        add.click()
        query.press("ArrowDown")
        expect(selected.locator(".search-field")).to_have_text("json / transactionResponse.cavvResultCode")
        add.click()
        expect(pane.locator(".compare-chip")).to_have_text(["responseCode 4 ×", "cavvResultCode 4 ×"])
        expect(pane.get_by_role("button", name="Compare 2 codes")).to_be_in_viewport(ratio=1)
        assert pane.locator(".search-scroll").bounding_box()["height"] >= 120
        assert pane.evaluate("node => node.scrollWidth <= node.clientWidth")
        query.fill("processor:braintree field:merchantAdviceCode 21")
        expect(selected.locator(".search-step")).to_contain_text("Stop affected recurring payments")
        page.close()


def check_provider_filter(browser, url):
    provider = urljoin(url, "providers/braintree.html")
    for width in (390, 1440):
        page = browser.new_page(viewport={"width": width, "height": 844})
        page.goto(provider)
        query = page.get_by_role("searchbox", name="Filter codes or meanings")
        field = page.get_by_role("combobox", name="Response field")
        status = page.locator(".matches")
        advice = page.locator('tr[id="code:braintree:node:merchantAdviceCode:21"]')
        query.fill("2001")
        expect(status).to_have_text("1 exact match")
        expect(page.locator(".code-table tbody tr:visible .key")).to_have_text(["2001"])
        field.select_option(label="node / merchantAdviceCode")
        expect(status).to_contain_text("No matches")
        expect(page.locator(".field-group:visible")).to_have_count(0)
        query.fill("")
        expect(page.locator(".field-group h3:visible code")).to_have_text(["merchantAdviceCode"])
        expect(advice).to_be_visible()
        query.fill("private-search-example")
        expect(status).to_contain_text("No matches")
        expect(page).to_have_url(provider)
        page.get_by_role("button", name="Reset").click()
        expect(query).to_have_value("")
        expect(field).to_have_value("")
        expect(status).to_be_empty()
        query.fill("2001")
        expect(advice).to_be_hidden()
        page.evaluate("location.hash = 'code:braintree:node:merchantAdviceCode:21'")
        expect(query).to_have_value("")
        expect(advice).to_be_in_viewport()
        expect(advice.locator(".action code")).to_have_text("stop_recurring")
        expect(page.locator("tr.warning:target")).to_be_visible()
        source = advice.locator(".source-list li").first
        expect(source).to_be_hidden()
        toggle = advice.get_by_role("button", name=re.compile("Sources"))
        toggle.press("Enter")
        expect(toggle).to_have_attribute("aria-expanded", "true")
        expect(source.locator("q")).to_be_visible()
        expect(source.locator("q")).not_to_be_empty()
        expect(source.locator("time")).to_be_visible()
        expect(source.locator("time")).to_have_text(re.compile(r"^\d{4}-\d{2}-\d{2}$"))
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        toggle.click()
        expect(source).to_be_hidden()

        # Global search must reopen the same deep link after a local filter hid it.
        query.fill("2001")
        expect(advice).to_be_hidden()
        linked = provider + "#code:braintree:node:merchantAdviceCode:21"
        expect(page).to_have_url(linked)
        page.locator(".search-trigger").click()
        search = page.get_by_role("dialog").get_by_role("combobox")
        search.fill("processor:braintree field:merchantAdviceCode 21")
        expect(page.locator("[role=option] .search-code")).to_have_text("21")
        search.press("Enter")
        expect(advice).to_be_in_viewport()
        expect(query).to_have_value("")

        query.fill("2001")
        page.go_back()
        expect(page).to_have_url(provider)
        page.go_forward()
        expect(page).to_have_url(linked)
        expect(advice).to_be_in_viewport()
        page.close()


def check_linked_codes(browser, url):
    for width, js in [(320, False), (390, True), (1280, True)]:
        page = browser.new_page(viewport={"width": width, "height": 844}, java_script_enabled=js)
        for api, field, action in [("card-present-nvp", "Reason Code", "stop"),
                                   ("json", "transactionResponse.responseCode", "check_status_first")]:
            anchor = f"code:authorize.net:{api}:{field.replace(' ', '~20')}:4"
            page.goto(urljoin(url, "providers/authorize-net.html#" + anchor))
            row = page.locator("tr:target")
            context = row.locator(".row-scope")
            expect(context).to_contain_text(f"Authorize.net · {api}")
            expect(context.locator("code")).to_have_text(field)
            expect(context).to_be_in_viewport(ratio=1)
            step = row.locator('[data-label="Next step"]')
            if not js:
                expect(row.locator(".sources q").first).to_be_visible()
                expect(row.locator(".sources button")).to_be_hidden()
            expect(step).to_have_text(action)
            expect(step).to_be_in_viewport(ratio=1)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if js:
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
            row.locator(".same-code").click()
            expect(page.get_by_role("dialog").get_by_role("combobox")).to_have_value("processor:authorize.net 4")
            expect(page.get_by_role("dialog").get_by_role("option")).to_have_count(8)
            expect(page.locator(".search-warning")).to_be_visible()
        page.close()


def check_mobile_navigation(browser, url):
    usage = urljoin(url, "usage.html")
    unavailable = browser.new_page(viewport={"width": 390, "height": 844})
    unavailable.route("**/search.js", lambda route: route.abort())
    unavailable.goto(usage)
    unavailable.get_by_role("link", name="Menu", exact=True).click()
    expect(unavailable.locator("#sections")).to_be_visible()
    unavailable.close()
    for width, js in ((320, False), (390, True)):
        page = browser.new_page(viewport={"width": width, "height": 844}, java_script_enabled=js)
        page.goto(usage)
        menu = page.locator(".menu-toggle")
        nav = page.locator("#sections")
        expect(page.get_by_role("link", name="Decline on GitHub")).to_be_in_viewport(ratio=1)
        assert page.locator('[data-run="hold-status"]').last.bounding_box()["width"] >= width - 40
        assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if js:
            expect(nav).to_be_hidden()
            menu.press("Enter")
            expect(nav).to_be_visible()
            expect(menu).to_have_attribute("aria-expanded", "true")
            page.keyboard.press("/")
            expect(page.get_by_role("dialog")).to_be_visible()
            page.keyboard.press("Escape")
            expect(page.get_by_role("dialog")).to_have_count(0)
            expect(nav).to_be_visible()
            page.keyboard.press("Tab")
            expect(nav.get_by_role("link").first).to_be_focused()
            page.keyboard.press("Escape")
            expect(nav).to_be_hidden()
            expect(menu).to_be_focused()
            menu.click()
            # Move focus before the browser delivers the queued close event.
            page.keyboard.press("/")
            page.evaluate("""() => new Promise(resolve => {
                const dialog = document.querySelector("dialog[open]");
                dialog.addEventListener("close", () => resolve(), {once: true});
                dialog.querySelector("[data-close]").click();
                document.querySelector("#sections a").focus();
            })""")
            expect(nav.get_by_role("link").first).to_be_focused()
        else:
            expect(menu).to_be_hidden()
            expect(nav).to_be_visible()
        nav.get_by_role("link", name="MCP setup").click()
        expect(page).to_have_url(usage + "#mcp")
        expect(page.locator("#mcp")).to_be_in_viewport()
        if js:
            expect(nav).to_be_hidden()
            page.set_viewport_size({"width": 1440, "height": 900})
            expect(menu).to_be_hidden()
            expect(nav).to_be_visible()
            nav.get_by_role("link").first.focus()
            page.set_viewport_size({"width": width, "height": 844})
            expect(menu).to_be_focused()
            expect(nav).to_be_hidden()
        page.close()


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        context = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
        check(context.new_page(), sys.argv[1])
        check_results(browser, sys.argv[1])
        check_provider_filter(browser, sys.argv[1])
        check_linked_codes(browser, sys.argv[1])
        check_mobile_navigation(browser, sys.argv[1])
        browser.close()
