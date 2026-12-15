"""Run against a served docs URL with Python Playwright and Chromium installed."""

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
        expect(page.locator("[role=option] .search-action")).to_have_text(f"{reason} · Next step: check_status_first")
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
            expect(step).to_have_text(action)
            expect(step).to_be_in_viewport(ratio=1)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
        if js:
            current = page.locator('.sidebar [aria-current="page"]')
            expect(current).to_be_in_viewport(ratio=1)
            search = page.locator(".search-trigger").bounding_box()
            assert current.bounding_box()["y"] >= search["y"] + search["height"]
            row.locator(".same-code").click()
            expect(page.get_by_role("dialog").get_by_role("combobox")).to_have_value("processor:authorize.net 4")
            expect(page.get_by_role("dialog").get_by_role("option")).to_have_count(8)
            expect(page.locator(".search-warning")).to_be_visible()
        page.close()


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        context = browser.new_context(permissions=["clipboard-read", "clipboard-write"])
        check(context.new_page(), sys.argv[1])
        check_linked_codes(browser, sys.argv[1])
        browser.close()
