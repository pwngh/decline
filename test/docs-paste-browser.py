"""Exercise the published paste view. Run with a docs URL and Python Playwright."""

import json
import sys
from urllib.parse import urljoin, urlsplit

from playwright.sync_api import expect, sync_playwright


def check(browser, url):
    context = browser.new_context(viewport={"width": 390, "height": 844})
    context.add_init_script("""window.clipboardWrites = [];
        Object.defineProperty(navigator, "clipboard", {value: {
          writeText: async text => { window.clipboardWrites.push(text); }
        }});""")
    page = context.new_page()
    requests = []
    page.on("request", lambda r: requests.append((r.url, r.post_data)))
    page.goto(url)
    page.keyboard.press("/")
    expect(page.get_by_text("Enter a code or meaning to search the catalog.")).to_be_visible()
    assert not any("/inspect/" in path or "paste.mjs" in path for path, _ in requests)
    page.get_by_role("button", name="Paste response").click()
    pane = page.get_by_role("dialog", name="Paste response")
    scope = pane.get_by_label("Provider and operation")
    body = pane.get_by_label("Response", exact=True)
    status = pane.locator(".paste-layout [role=status]")
    inspect = pane.get_by_role("button", name="Inspect response")
    expect(scope).to_be_enabled()
    before = len(requests)
    marker = "PRIVATE_PASTE_TEST_123456"

    def run(operation, value):
        scope.select_option(operation)
        body.fill(value)
        body.press("Control+Enter")

    def section(name):
        return pane.get_by_role("heading", name=name, exact=True).locator("xpath=following-sibling::ul[1]")

    for code, outcome in [("4", "held_for_review"), ("04", "Unknown code"), (4, "Invalid for this field")]:
        run("authorizeNet.transaction", json.dumps({"transactionResponse": {"responseCode": code}}))
        expect(pane.locator(".paste-results")).to_contain_text(outcome)
    run("authorizeNet.transaction", json.dumps({
        "messages": {"resultCode": "Error", "message": {"code": "E00027", "text": marker}},
        "transactionResponse": {"responseCode": "2", "avsResultCode": "", "cvvResultCode": " ", "private": ""}
    }))
    expect(section("Matched fields")).to_contain_text('messages.message[].code [item 0] = "E00027"')
    expect(section("Unresolved codes")).to_contain_text("transactionResponse.cvvResultCode")
    expect(section("Unmatched fields").locator("li")).to_have_text(["messages.message.text", "transactionResponse.private"])
    expect(pane.locator(".paste-results")).not_to_contain_text(marker)
    charge = {"type": "CHARGE", "status": "FAILED", "failure_code": "settlement_failed",
              "messages": [{"code": "invalid_data", "message": marker}, {"code": "new_gateway_message"}],
              "id": marker}
    run("affiniPay.charge", json.dumps({"type": "transaction.failed", "id": marker, "data": charge}))
    matches = section("Matched fields").locator("li")
    expect(matches.filter(has_text='failure_code = "settlement_failed"')).to_contain_text("Primary · settlement_failure")
    expect(matches).to_have_count(3)
    expect(section("Unresolved codes")).to_contain_text('messages[].code [item 1] = "new_gateway_message"')
    unmatched = section("Unmatched fields")
    for path in ("id", "data.id", "data.messages[].message"):
        expect(unmatched.get_by_text(path, exact=True)).to_have_count(1)
    for path in ("data.status", "data.failure_code", "data.messages[].code"):
        expect(unmatched.get_by_text(path, exact=True)).to_have_count(0)
    expect(pane.locator(".paste-results")).not_to_contain_text(marker)
    run("affiniPay.charge", json.dumps({"type": "transaction.failed", "status": "COMPLETED", "data": charge}))
    expect(status).to_have_text("This response does not match the selected operation.")
    expect(pane.get_by_role("heading", name="Matched fields", exact=True)).to_have_count(0)
    expect(pane.locator(".paste-results")).not_to_contain_text(marker)
    transaction = {
        "status": "processor_declined", "avsPostalCodeResponseCode": None, "avsStreetAddressResponseCode": "",
        "cvvResponseCode": False, "merchantAdviceCode": "03", "private": None,
    }
    wrapped = {"transaction": transaction, "avsPostalCodeResponseCode": None,
               "avsStreetAddressResponseCode": "", "merchantAdviceCode": "21"}
    for payload, unmatched in [
        (transaction, ["private"]),
        (wrapped, ["transaction.private", "avsPostalCodeResponseCode", "avsStreetAddressResponseCode", "merchantAdviceCode"]),
    ]:
        run("braintree.transaction", json.dumps(payload))
        expect(section("Matched fields")).to_contain_text('merchantAdviceCode = "03"')
        expect(section("Matched fields")).not_to_contain_text('merchantAdviceCode = "21"')
        expect(section("Unresolved codes").locator("li")).to_have_count(1)
        expect(section("Unresolved codes")).to_contain_text("cvvResponseCode")
        expect(section("Unmatched fields").locator("li")).to_have_text(unmatched)
    run("stripe.error", json.dumps({"error": {
        "decline_code": "do_not_honor", "code": "card_declined", "network_decline_code": marker
    }}))
    expect(section("Matched fields")).to_contain_text("error.decline_code")
    expect(section("Matched fields")).to_contain_text("do_not_honor")
    expect(section("Matched fields")).to_contain_text("error.code")
    expect(section("Unmatched fields")).to_have_text("error.network_decline_code")
    expect(pane.locator(".paste-results")).not_to_contain_text(marker)
    intent = {"object": "payment_intent", "last_payment_error": {
        "decline_code": "insufficient_funds", "code": "card_declined", "type": "card_error",
        "network_decline_code": marker,
    }}
    snapshot = {"object": "event", "type": "payment_intent.payment_failed", "data": {
        "object": intent, "previous_attributes": {"last_payment_error": {"decline_code": marker}},
    }}
    for payload, prefix in [(intent, "last_payment_error"), (snapshot, "data.object.last_payment_error")]:
        run("stripe.error", json.dumps(payload))
        expect(pane.get_by_text("Catalog error fields read from " + prefix + ".", exact=True)).to_be_visible()
        expect(section("Matched fields").locator("li")).to_have_count(3)
        expect(section("Matched fields")).to_contain_text('error.decline_code = "insufficient_funds"')
        expect(section("Unmatched fields")).to_contain_text(prefix + ".network_decline_code")
        expect(section("Unmatched fields")).not_to_contain_text(prefix + ".decline_code")
        expect(pane.locator(".paste-results")).not_to_contain_text(marker)
    expect(section("Unmatched fields")).to_contain_text("data.previous_attributes.last_payment_error.decline_code")
    for pair in ['decline_code: "do_not_honor"', '{"decline_code":"do_not_honor"}', '{"error.decline_code":"do_not_honor"}']:
        run("stripe.error", pair)
        expect(section("Suggested fields")).to_contain_text("error.decline_code")
        expect(pane.get_by_role("heading", name="Matched fields", exact=True)).to_have_count(0)
    run("authorizeNet.getTransactionDetails", json.dumps({"ErrorResponse": {
        "messages": {"resultCode": "Error", "message": {"code": "E00007", "text": marker}},
    }}))
    expect(section("Matched fields")).to_contain_text('messages.message[].code [item 0] = "E00007"')
    expect(section("Unmatched fields")).to_have_text("ErrorResponse.messages.message.text")
    expect(pane.locator(".paste-results")).not_to_contain_text(marker)
    run("nmi.payment", "response_code=201&response=2")
    expect(section("Matched fields")).to_contain_text("response_code")
    expect(section("Matched fields")).to_contain_text('response = "2"')
    run("nmi.payment", "response_code=%32%30%31")
    expect(section("Matched fields")).to_contain_text('response_code = "201"')
    for ending in ["", "\n"]:
        run("nacha.returnEntry", "799R01".ljust(94) + ending)
        expect(section("Matched fields")).to_contain_text('returnCode = "R01"')
    for separator in ["=", ":"]:
        run("nacha.returnEntry", ("799R01" + separator + marker).ljust(94))
        expect(section("Matched fields")).to_contain_text('returnCode = "R01"')
        expect(pane.locator(".paste-results")).not_to_contain_text(marker)
    run("nacha.returnEntry", "799R01")
    expect(status).to_have_text("This response does not match the selected operation.")
    run("elavon.sale", f"<txn><ssl_result>1</ssl_result><other><email>{marker}</email></other></txn>")
    expect(section("Matched fields")).to_contain_text('ssl_result = "1"')
    expect(section("Unmatched fields")).to_have_text("txn/other/email")
    expect(pane.locator(".paste-results")).not_to_contain_text(marker)
    xml = ('<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body>'
           '<PosResponse xmlns="http://Hps.Exchange.PosGateway"><Ver1.0><Header>'
           '<GatewayRspCode>0</GatewayRspCode></Header>'
           f'<Private>{marker}</Private></Ver1.0></PosResponse></soap:Body></soap:Envelope>')
    run("heartland.gateway", xml)
    expect(section("Matched fields")).to_contain_text('Header.GatewayRspCode = "0"')
    expect(section("Unmatched fields")).to_have_text("soap:Envelope/soap:Body/PosResponse/Ver1.0/Private")
    expect(pane.locator(".paste-results")).not_to_contain_text(marker)
    run("elavon.sale", "<!DOCTYPE txn><txn><ssl_result>1</ssl_result></txn>")
    expect(status).to_have_text("This response does not match the selected operation.")
    run("stripe.error", '{"error":{"decline_code":"do_not_honor","extra":{},"other":[]}}')
    expect(section("Unmatched fields").locator("li")).to_have_text(["error.extra", "error.other"])
    run("braintree.transaction", '{"status":"processor_declined","processorResponseCode":"2001","merchantAdviceCode":"03"}')
    items = section("Matched fields").locator("li")
    expect(items.filter(has_text='processorResponseCode = "2001"')).to_contain_text("Primary · insufficient_funds")
    expect(items.filter(has_text='merchantAdviceCode = "03"')).to_contain_text("stop")
    expect(items.filter(has_text="Primary ·")).to_have_count(1)
    run("stripe.error", '{"error":{"unknown_field":"' + marker + '"}}')
    expect(section("Unmatched fields")).to_have_text("error.unknown_field")
    expect(pane.get_by_role("button", name="Copy summary")).to_have_count(0)
    assert page.evaluate("window.clipboardWrites.length") == 0
    assert len(requests) == before, requests[before:]
    assert marker not in page.url
    assert page.evaluate("sessionStorage.length + localStorage.length") == 0
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    assert pane.evaluate("e => e.scrollWidth <= e.clientWidth")

    body.fill("x" * 32769)
    inspect.click()
    expect(status).to_have_text("Use a response of 32,768 characters or fewer.")
    body.fill(marker)
    pane.get_by_role("button", name="Back to search").click()
    expect(page.get_by_role("combobox")).to_be_focused()
    page.get_by_role("combobox").fill("processor:iso8583 51")
    page.get_by_role("button", name="Copy summary").click()
    assert page.evaluate("window.clipboardWrites.length === 1 && !window.clipboardWrites[0].includes('PRIVATE_PASTE')")
    for dismissal in ("Escape", "Close"):
        page.get_by_role("button", name="Paste response").click()
        expect(body).to_have_value("")
        expect(scope).to_have_value("")
        expect(pane.locator(".paste-results")).to_be_empty()
        body.fill(marker)
        if dismissal == "Escape":
            body.press("Escape")
        else:
            pane.get_by_role("button", name="Close", exact=True).click()
        expect(page.get_by_role("dialog")).to_have_count(0)
        assert page.locator(".paste-layout textarea").input_value() == ""
        page.keyboard.press("/")
    assert all(marker not in (path + (posted or "")) for path, posted in requests)
    assert all(urlsplit(path).netloc == urlsplit(url).netloc for path, _ in requests)
    pane_open = pane.is_visible()
    if not pane_open:
        page.get_by_role("button", name="Paste response").click()
    run("braintree.transaction", json.dumps({"processorResponseCode": "2500", "merchantAdviceCode": "03",
                                             "cvvResponseCode": marker, "id": marker}))
    pane.get_by_text("Preview sanitized example link").click()
    href = pane.locator("details code").inner_text()
    assert "#inspect=" in href and marker not in href
    pane.get_by_role("button", name="Copy sanitized example link").click()
    assert page.evaluate("window.clipboardWrites.at(-1)") == href
    assert marker not in page.url
    assert marker not in page.evaluate("JSON.stringify([localStorage, sessionStorage])")
    recipient = context.new_page()
    recipient.route("**/inspect/data.json", lambda route: route.fulfill(status=503), times=1)
    recipient.goto(url)
    recipient.evaluate("url => location.assign(url)", href)
    recipient.get_by_role("button", name="Retry loading catalog").click()
    shared = recipient.get_by_role("dialog", name="Paste response")
    expect(shared).to_contain_text('processorResponseCode = "2500"')
    expect(shared).to_contain_text('merchantAdviceCode = "03"')
    expect(shared.get_by_label("Response", exact=True)).to_have_value("")
    expect(shared).not_to_contain_text(marker)
    recipient.goto(url.split("#")[0] + "#inspect=" + "9" * 2050)
    expect(recipient.get_by_role("dialog")).to_contain_text("example link is invalid")
    assert all(marker not in (path + (posted or "")) for path, posted in requests)
    context.close()

    plain = browser.new_context(java_script_enabled=False)
    public = plain.new_page()
    public.goto(url)
    expect(public.get_by_role("heading", level=1)).to_be_visible()
    expect(public.get_by_role("button", name="Paste response")).to_have_count(0)
    plain.close()

    reference = browser.new_page()
    reference.goto(urljoin(url, "reference.html"))
    reference.get_by_role("button", name="Search codes").click()
    dialog = reference.get_by_role("dialog", name="Search codes")
    dialog.get_by_role("combobox").fill("inspect")
    dialog.get_by_role("link", name="Public Calls & Parameters").click()
    expect(dialog).to_have_count(0)
    expect(reference).to_have_url(urljoin(url, "reference.html#calls"))
    reference.close()


if __name__ == "__main__":
    with sync_playwright() as driver:
        browser = driver.chromium.launch()
        check(browser, sys.argv[1])
        browser.close()
        print("Paste responses, scope selection, suggestions, clearing, privacy and mobile checks passed.")
