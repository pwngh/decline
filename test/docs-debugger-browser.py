"""Exercise the homepage debugger, including the boundary between paste and copy."""

import json
import sys
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def check_copied_tabs(page, marker, codes):
    tabs = {}
    for language in ("JavaScript", "Python", "PHP", "curl", "MCP"):
        page.locator("#lang").get_by_text(language, exact=True).click()
        page.locator("#copy").click()
        text = page.evaluate("navigator.clipboard.readText()")
        assert text == page.locator("#out").text_content()
        assert all(code in text for code in codes) and marker not in text
        tabs[language] = text
    return tabs


def check_advice_replays(page, marker):
    raw = page.locator("#raw")
    verdict = page.locator("#slip")
    copy = page.locator("#copy")
    incident = verdict.get_by_text("Copy incident")
    stripe = {
        "type": "card_error",
        "code": "card_declined",
        "decline_code": "insufficient_funds",
        "advice_code": "do_not_try_again",
    }
    checkout = {
        "response_code": "20051",
        "approved": False,
        "status": "Declined",
        "processing": {
            "recommendation_code": "03",
            "partner_merchant_advice_code": "21",
        },
    }

    def paste(response):
        raw.fill(json.dumps(response))
        raw.press("Control+Enter")
        expect(verdict.locator("h2")).to_have_text("Insufficient funds")
        expect(verdict).not_to_contain_text(marker)

    # A wrapped Stripe error becomes a minimal, directly replayable error.
    intent = {
        "object": "payment_intent",
        "last_payment_error": {**stripe, "message": marker},
    }
    payment = {
        **checkout,
        "processing": {**checkout["processing"], "partner_id": marker},
    }
    for response, expected, codes in (
        (intent, {"error": stripe}, ["do_not_try_again"]),
        (payment, checkout, ["03", "21"]),
    ):
        paste(response)
        alerts = [f"STOP · {code}" for code in codes]
        expect(verdict.locator(".alert b")).to_have_text(alerts)
        expect(verdict).to_contain_text("This advice requires decline 0.74.0 or later")
        incident.click()
        summary = page.evaluate("navigator.clipboard.readText()")
        assert marker not in summary and "stop_recurring" not in summary
        assert summary.count(" / stop") == len(codes)
        tabs = check_copied_tabs(page, marker, codes)
        replay = json.loads(tabs["MCP"])["params"]["arguments"]["response"]
        assert replay == expected
        paste(replay)
        expect(verdict.locator(".alert b")).to_have_text(alerts)

    # Unknown advice blocks both copy paths without hiding a separate known stop.
    for response in (
        {"error": {**stripe, "advice_code": marker}},
        {
            **checkout,
            "processing": {**checkout["processing"], "recommendation_code": marker},
        },
    ):
        paste(response)
        expect(verdict).to_contain_text("Values withheld")
        expect(incident).to_have_count(0)
        expect(copy).to_be_hidden()
        expect(page.locator("#out")).to_be_empty()
    expect(verdict.locator(".alert b")).to_have_text("STOP · 21")


def check(browser, url, width, height):
    context = browser.new_context(
        viewport={"width": width, "height": height},
        is_mobile=width < 500,
        has_touch=width < 500,
        reduced_motion="reduce",
        permissions=["clipboard-read", "clipboard-write"],
    )
    page = context.new_page()
    marker = "PRIVATE_DO_NOT_COPY_123456"
    requests, errors = [], []
    page.on("request", lambda request: requests.append(request))
    page.on("pageerror", lambda error: errors.append(str(error)))

    def record_console(msg):
        if msg.type == "error" or marker in msg.text:
            errors.append(msg.text)

    page.on("console", record_console)
    page.goto(url)
    verdict = page.locator("#slip")
    raw = page.locator("#raw")
    find = page.locator("#f")
    copy = page.locator("#copy")
    expect(verdict.locator(".alert")).to_contain_text("STOP_RECURRING")
    if width >= 390:
        expect(verdict.locator(".alert")).to_be_in_viewport(ratio=1)
    for index, reason in enumerate(
        ("insufficient_funds", "held_for_review", "do_not_honor", "unauthorized")
    ):
        page.locator("[data-demo]").nth(index).click()
        expect(verdict).to_contain_text(reason)
        expect(verdict.locator(".refs a").first).to_have_attribute("target", "_blank")
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        )
    verdict.get_by_role("button", name="Compare R11", exact=False).click()
    expect(verdict).to_contain_text("authorization_terms_mismatch")
    assert all("/inspect/" not in request.url for request in requests)

    offline = page.locator("#offline")
    context.set_offline(True)
    offline.click()
    expect(offline).to_contain_text("Reconnect")
    context.set_offline(False)
    offline.click()
    expect(offline).to_contain_text("Ready offline")
    context.set_offline(True)
    raw.press("Control+Enter")
    expect(verdict).to_contain_text("authorization_terms_mismatch")
    page.locator('[data-demo="0"]').click()
    expect(page.locator("#op")).to_have_value("")
    raw.fill(
        '{"error":{"type":"card_error","code":"card_declined","decline_code":"lost_card"}}'
    )
    raw.press("Control+Enter")
    expect(verdict.locator(".alert")).to_contain_text("RETIRE CARD")
    page.locator('[data-demo="0"]').click()
    page.locator("#op").select_option("braintree transaction")
    raw.fill('{"merchantAdviceCode":"21"}')
    expect(page.locator("#op")).to_have_value("braintree transaction")
    raw.press("Control+Enter")
    expect(verdict.locator(".alert")).to_contain_text(
        "Stop the recurring payment covered"
    )
    find.fill("200R3")
    expect(verdict.locator(".alert")).to_contain_text("future collections")
    for code, field in (
        ("4", "transactionResponse.responseCode"),
        ("2001", "processorResponseCode"),
        ("do_not_honor", "Stripe"),
        ("R10", "Nacha"),
    ):
        find.fill(code)
        page.locator("#hits button:visible, #codebox:visible").first.wait_for()
        if page.locator("#hits").is_visible():
            find.press("ArrowDown")
            expect(page.locator("#hits button").first).to_be_focused()
            page.locator("#hits button").filter(has_text=field).first.press("Enter")
            expect(find).to_be_focused()
        expect(verdict).to_contain_text(code)
        if code == "4":
            assert field in verdict.inner_text()
        expect(copy).to_be_visible()

    page.locator("#clear").click()
    page.locator("#op").select_option("iso8583 response1987")
    raw.fill('{"mti":"0210","fields":{"39":"05"}}')
    raw.press("Control+Enter")
    expect(page.locator("#out")).to_contain_text('"39": "05"')
    page.locator("#clear").click()
    check_advice_replays(page, marker)
    raw.fill(
        json.dumps(
            {
                "processorResponseCode": "2001",
                "merchantAdviceCode": "21",
                "customer": marker,
            }
        )
    )
    raw.press("Control+Enter")
    expect(verdict).to_contain_text("STOP_RECURRING")
    verdict.get_by_text("Copy incident").click()
    incident = page.evaluate("navigator.clipboard.readText()")
    assert (
        marker not in incident
        and "stop_recurring" in incident
        and len(incident.splitlines()) == 3
    )
    check_copied_tabs(page, marker, ["2001", "21"])

    page.locator("#op").select_option("braintree transaction")
    raw.fill(json.dumps({"processorResponseCode": marker, "merchantAdviceCode": "21"}))
    expect(copy).to_be_hidden()
    page.locator("#go").click()
    expect(verdict).to_contain_text("STOP_RECURRING")
    expect(verdict).not_to_contain_text(marker)
    expect(verdict.get_by_text("Copy incident")).to_have_count(0)
    expect(copy).to_be_hidden()
    page.locator("#clear").click()
    expect(raw).to_have_value("")
    for invalid in (marker, "x" * 32769):
        raw.fill(invalid)
        page.locator("#go").click()
        expect(verdict).not_to_contain_text(marker)
        expect(copy).to_be_hidden()
    page.locator("#clear").click()
    assert marker not in page.content() and page.url == url
    assert marker not in page.evaluate("JSON.stringify([localStorage, sessionStorage])")
    assert all(
        urlsplit(r.url).netloc == urlsplit(url).netloc
        and r.method == "GET"
        and marker not in r.url
        for r in requests
    )
    assert not errors, errors
    context.close()


with sync_playwright() as driver:
    browser = driver.chromium.launch()
    for width, height in ((1440, 900), (390, 844), (320, 720)):
        check(browser, sys.argv[1], width, height)
    browser.close()
print("Debugger demos, scoped lookup, offline inspection, copy and privacy passed.")
