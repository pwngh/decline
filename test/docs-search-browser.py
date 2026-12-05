"""Run against a served docs URL with Python Playwright and Chromium installed."""

import sys

from playwright.sync_api import expect, sync_playwright


def check(page, url):
    page.goto(url)
    page.get_by_role("button", name="Search codes").click()
    query = page.get_by_role("combobox")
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


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        check(browser.new_page(), sys.argv[1])
        browser.close()
