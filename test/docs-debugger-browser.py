"""Exercise the homepage debugger, including the boundary between paste and copy."""

import json
import sys
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def open_editor(page, *, view=False):
    opener = page.locator("#slip #view" if view else "#compose")
    expect(opener).to_have_attribute("aria-expanded", "false")
    opener.press("Enter")
    expect(opener).to_have_attribute("aria-expanded", "true")
    expect(page.locator("#editor")).to_be_visible()
    expect(page.locator("#raw")).to_be_focused()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def open_code(page):
    code = page.locator("details#codebox")
    expect(code).to_have_js_property("open", False)
    expect(page.locator("#copy")).to_be_hidden()
    code.locator("summary").press("Enter")
    expect(page.locator("#out")).to_be_visible()
    assert page.evaluate("document.documentElement.scrollWidth <= window.innerWidth")


def check_copied_tabs(page, marker, codes):
    open_code(page)
    tabs = {}
    for language in ("CLI", "JavaScript", "Python", "PHP", "curl", "MCP"):
        page.locator("#lang").get_by_text(language, exact=True).click()
        if language == "CLI" and codes[0] in ("03", "do_not_try_again"):
            expect(page.locator("#cli-start")).to_be_visible()
            expect(page.locator("#cli-start")).to_contain_text("&& cd decline")
            expect(page.locator("#server-start")).to_be_hidden()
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
        if not raw.is_visible():
            open_editor(page, view=True)
        raw.fill(json.dumps(response))
        raw.press("Control+Enter")
        expect(raw).to_be_hidden()
        expect(verdict).to_be_focused()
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
        for alert in verdict.locator(".alert b").all():
            expect(alert).to_be_visible()
        expect(verdict).to_contain_text("This advice requires decline 0.74.0 or later")
        expect(
            verdict.get_by_text("This advice requires decline 0.74.0 or later")
        ).to_be_visible()
        incident.click()
        summary = page.evaluate("navigator.clipboard.readText()")
        assert marker not in summary and "stop_recurring" not in summary
        assert summary.count(" / stop") == len(codes)
        tabs = check_copied_tabs(page, marker, codes)
        assert tabs["CLI"].startswith("node bin/decline.mjs inspect ")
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
        expect(verdict.get_by_text("Values withheld")).to_be_visible()
        expect(incident).to_have_count(0)
        expect(page.locator("#codebox")).to_be_hidden()
        expect(copy).to_be_hidden()
        expect(page.locator("#out")).to_be_empty()
    expect(verdict.locator(".alert b")).to_have_text("STOP · 21")


def check_draft(page, marker):
    page.locator('[data-demo="1"]').click()
    open_editor(page, view=True)
    raw = page.locator("#raw")
    op = page.locator("#op")
    result = page.locator("#slip")
    draft = json.dumps({"processorResponseCode": "2001", "customer": marker})
    raw.fill(draft)
    raw.press("Escape")
    expect(result).not_to_contain_text(marker)
    expect(result.locator("h2")).to_have_count(0)
    expect(page.locator("#codebox")).to_be_hidden()
    open_editor(page, view=True)
    expect(raw).to_have_value(draft)
    op.select_option("braintree transaction")
    raw.press("Control+Enter")
    expect(result.locator("h2")).to_have_text("Insufficient funds")
    open_editor(page, view=True)
    op.select_option("stripe error")
    page.locator("#close-editor").click()
    expect(result.locator("h2")).to_have_count(0)
    expect(result.get_by_text("Copy incident")).to_have_count(0)
    open_editor(page)
    expect(raw).to_have_value(draft)
    expect(op).to_have_value("stripe error")
    page.locator("#clear").click()
    raw.press("Escape")
    open_editor(page)
    expect(raw).to_have_value("")
    expect(op).to_have_value("")
    raw.press("Escape")


def check_signal_context(page, marker):
    verdict = page.locator("#slip")
    raw = page.locator("#raw")

    def inspect(scope, response):
        open_editor(page)
        expect(raw).to_have_value("")
        page.locator("#op").select_option(scope)
        raw.fill(json.dumps(response))
        raw.press("Control+Enter")
        expect(verdict).to_be_focused()
        assert page.evaluate(
            "document.documentElement.scrollWidth <= window.innerWidth"
        )

    inspect("braintree transaction", {"processorResponseCode": marker})
    expect(verdict.locator("h2")).to_have_text("No catalog match")
    expect(verdict).not_to_contain_text(marker)
    expect(page.locator("#codebox")).to_be_hidden()
    open_editor(page, view=True)
    assert json.loads(raw.input_value()) == {"processorResponseCode": marker}
    raw.press("Escape")

    inspect("affinipay charge", {"messages": [{"code": "card_number_incorrect"}]})
    expect(verdict.locator(".next")).to_contain_text("Verify the saved card")
    inspect("dwolla event", {"topic": "customer_suspended"})
    expect(verdict.locator(".alert")).to_contain_text("Pause transfers")

    inspect(
        "stripe error",
        {
            "error": {
                "type": "card_error",
                "code": "card_declined",
                "decline_code": "stolen_card",
                "advice_code": "confirm_card_data",
            }
        },
    )
    expect(verdict.locator(".alert")).to_contain_text("RETIRE CARD")
    expect(verdict.locator(".next")).to_contain_text("different card")
    assert "verify their card information" not in verdict.inner_text()
    verdict.locator(".evidence summary").click()
    assert "verify their card information" in verdict.inner_text()

    # Repeated advice belongs to different captures. Preserve both item labels.
    captures = [
        {"processor_response": {"response_code": code, "payment_advice_code": "03"}}
        for code in ("9520", "1380")
    ]
    inspect(
        "paypal order",
        {
            "status": "COMPLETED",
            "purchase_units": [{"payments": {"captures": captures}}],
        },
    )
    expect(verdict.locator(".alert b")).to_have_text(
        ["STOP · 9520 · Item 1", "STOP · 03 · Item 1", "STOP · 03 · Item 2"]
    )
    expect(verdict.locator(".alert").first).to_contain_text("Retire the card")
    expect(verdict.locator(".signal")).to_contain_text("1380 · Item 2")
    expect(verdict.get_by_text("Copy incident")).to_have_count(0)
    expect(page.locator("#codebox")).to_be_hidden()


def check_cancel(browser, url):
    page = browser.new_page(viewport={"width": 390, "height": 500})
    pending = []
    page.route("**/inspect/data.json", lambda route: pending.append(route))
    page.goto(url)
    open_editor(page)
    raw = page.locator("#raw")
    raw.fill("{")
    raw.press("Control+Enter")
    error = page.locator("#input-error")
    expect(error).to_contain_text("Use JSON")
    expect(error).to_be_in_viewport(ratio=1)
    expect(raw).to_be_focused()
    raw.fill('{"processorResponseCode":"2001","merchantAdviceCode":"21"}')
    expect(error).to_be_empty()
    with page.expect_request("**/inspect/data.json"):
        raw.press("Control+Enter")
    expect(page.locator("#slip")).to_contain_text("Reading local catalog")
    raw.press("Escape")
    expect(page.locator("#compose")).to_be_focused()
    expect(page.locator("#slip")).to_contain_text("Inspection cancelled")
    assert len(pending) == 1
    pending[0].continue_()
    expect(page.locator("#offline")).to_contain_text("Ready offline")
    expect(page.locator("#slip")).to_contain_text("Inspection cancelled")
    expect(page.locator("#codebox")).to_be_hidden()
    open_editor(page, view=True)
    assert "merchantAdviceCode" in raw.input_value()
    page.close()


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
    editor = page.locator("#editor")
    evidence = verdict.locator("details.evidence")
    expect(editor).to_be_hidden()
    expect(page.locator("#compose")).to_be_visible()
    expect(page.locator("#codebox summary")).to_be_visible()
    expect(page.locator("#out")).to_be_hidden()
    expect(verdict.locator(".alert")).to_be_visible()
    expect(verdict.locator(".alert")).to_contain_text("STOP_RECURRING")
    if width >= 390:
        expect(verdict.locator(".alert")).to_be_in_viewport(ratio=1)
    open_code(page)
    expect(page.locator("#how")).to_contain_text("Published CLI 0.73.0")
    expect(page.locator("#cli-start")).to_be_hidden()
    expect(page.locator("#out")).to_contain_text("npx -y @pwngh/decline@0.73.0 inspect")
    page.locator("#lang").get_by_text("curl", exact=True).click()
    setup = page.locator("#server-start")
    expect(setup).to_be_visible()
    setup.get_by_role("button").click()
    start = page.evaluate("navigator.clipboard.readText()")
    assert (
        start
        == "git clone --depth 1 https://github.com/pwngh/decline.git && npm --prefix decline start"
    )
    page.locator("#copy").click()
    request = page.evaluate("navigator.clipboard.readText()")
    assert request.startswith("curl -sS http://127.0.0.1:3000/v1/inspect")
    assert "git clone" not in request and "merchantAdviceCode" in request
    page.locator("#lang").get_by_text("CLI", exact=True).click()
    expect(setup).to_be_hidden()
    page.locator("#codebox summary").click()
    open_editor(page, view=True)
    assert json.loads(raw.input_value()) == {
        "processorResponseCode": "2001",
        "merchantAdviceCode": "21",
    }
    raw.press("Escape")
    expect(editor).to_be_hidden()
    expect(verdict.locator("#view")).to_be_focused()
    expect(verdict.locator("#view")).to_have_attribute("aria-expanded", "false")
    open_editor(page)
    expect(raw).to_have_value("")
    raw.press("Escape")
    expect(editor).to_be_hidden()
    expect(page.locator("#compose")).to_be_focused()
    expect(page.locator("#compose")).to_have_attribute("aria-expanded", "false")
    expect(verdict.locator(".alert")).to_contain_text("STOP_RECURRING")
    for index, reason in enumerate(
        ("insufficient_funds", "held_for_review", "do_not_honor", "unauthorized")
    ):
        page.locator("[data-demo]").nth(index).click()
        expect(editor).to_be_hidden()
        expect(verdict.locator("h2")).to_be_visible()
        expect(evidence).to_have_js_property("open", False)
        expect(verdict.locator(".refs a").first).to_be_visible()
        if reason == "held_for_review":
            expect(verdict.locator(".next")).to_be_visible()
            expect(verdict.locator(".next")).to_contain_text("status")
            assert "AVS mismatch" in verdict.inner_text()
            assert "check_status_first" not in verdict.inner_text()
            expect(verdict.get_by_text("does not authorize a retry")).to_be_visible()
        evidence.locator("summary").press("Enter")
        expect(evidence).to_have_js_property("open", True)
        expect(verdict).to_contain_text(reason)
        assert reason in evidence.inner_text()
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
    open_editor(page, view=True)
    assert json.loads(raw.input_value()) == {"returnCode": "R11"}
    raw.press("Control+Enter")
    expect(editor).to_be_hidden()
    expect(verdict).to_contain_text("authorization_terms_mismatch")
    page.locator('[data-demo="0"]').click()
    open_editor(page)
    expect(raw).to_have_value("")
    expect(page.locator("#op")).to_have_value("")
    raw.fill(
        '{"error":{"type":"card_error","code":"card_declined","decline_code":"lost_card"}}'
    )
    expect(editor).to_be_visible()
    raw.press("Control+Enter")
    expect(editor).to_be_hidden()
    expect(verdict.locator(".alert")).to_be_visible()
    expect(verdict.locator(".alert")).to_contain_text("RETIRE CARD")
    page.locator('[data-demo="0"]').click()
    open_editor(page)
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
        expect(verdict.locator("#view")).to_have_count(0)
        if code == "4":
            assert field in verdict.inner_text()
        open_code(page)
        expect(copy).to_be_visible()

    open_editor(page)
    expect(raw).to_have_value("")
    page.locator("#clear").click()
    page.locator("#op").select_option("iso8583 response1987")
    raw.fill('{"mti":"0210","fields":{"39":"05"}}')
    raw.press("Control+Enter")
    open_code(page)
    expect(page.locator("#out")).to_contain_text('"39": "05"')
    open_editor(page, view=True)
    page.locator("#clear").click()
    check_advice_replays(page, marker)
    open_editor(page, view=True)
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

    open_editor(page, view=True)
    assert json.loads(raw.input_value())["customer"] == marker
    page.locator("#op").select_option("braintree transaction")
    raw.fill(json.dumps({"processorResponseCode": marker, "merchantAdviceCode": "21"}))
    expect(editor).to_be_visible()
    expect(page.locator("#codebox")).to_be_hidden()
    expect(page.locator("#codebox")).to_have_js_property("open", False)
    expect(page.locator("#out")).to_be_empty()
    expect(verdict.get_by_text("Copy incident")).to_have_count(0)
    expect(copy).to_be_hidden()
    page.locator("#go").click()
    expect(verdict).to_contain_text("STOP_RECURRING")
    expect(verdict).not_to_contain_text(marker)
    expect(verdict.get_by_text("Copy incident")).to_have_count(0)
    expect(copy).to_be_hidden()
    open_editor(page, view=True)
    page.locator("#clear").click()
    expect(raw).to_have_value("")
    for invalid in (marker, "x" * 32769):
        raw.fill(invalid)
        page.locator("#go").click()
        expect(editor).to_be_visible()
        expect(verdict).not_to_contain_text(marker)
        expect(copy).to_be_hidden()
    page.locator("#clear").click()
    raw.press("Escape")
    check_draft(page, marker)
    check_signal_context(page, marker)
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
    check_cancel(browser, sys.argv[1])
    browser.close()
print("Debugger demos, scoped lookup, offline inspection, copy and privacy passed.")
