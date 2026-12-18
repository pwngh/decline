"""Pasted responses stay in the tab. Names, emails, card digits and ids never reach the result, the address,
the page's storage or the network, whichever way a response is pasted."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

# A runner such as runpy leaves the script's own folder off the path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import BASE, CLIPBOARD, launch, Pages, problem, started  # noqa: E402

# Made-up personal details. Every id carries "zq7v", so one marker finds them all. None of the card digits
# is also a code the catalog lists, so finding them in a result can only mean they leaked.
NAME, EMAIL, PHONE = "Ada Quillfeather", "ada.quillfeather@example.com", "+1 312 555 0187"
LAST4, BIN, POSTAL, STREET, ADDRESS = "4829", "431940", "60614", "1 Wharf Lane", "203.0.113.77"
SECRETS = ("Quillfeather", "ada.quillfeather", "555 0187", LAST4, BIN, POSTAL, "Wharf", ADDRESS, "zq7v")

STRIPE_INTENT = {"id": "pi_zq7v1", "object": "payment_intent", "amount": 2000, "currency": "usd", "customer": "cus_zq7v",
                 "receipt_email": EMAIL, "metadata": {"order": "zq7v-order"}, "status": "requires_payment_method"}
STRIPE_ERROR = {"charge": "ch_zq7v", "code": "card_declined", "decline_code": "insufficient_funds",
                "advice_code": "do_not_try_again", "message": "Your card has insufficient funds.", "type": "card_error",
                "request_log_url": "https://dashboard.stripe.com/test/logs/req_zq7v",
                "payment_method": {"id": "pm_zq7v", "billing_details": {
                    "email": EMAIL, "name": NAME, "phone": PHONE,
                    "address": {"line1": STREET, "postal_code": POSTAL, "country": "US"}},
                    "card": {"brand": "visa", "last4": LAST4, "iin": BIN}}}
BRAINTREE = {"id": "zq7vtxn", "status": "processor_declined", "type": "sale", "amount": "10.00",
             "customer": {"id": "zq7vcus", "firstName": "Ada", "lastName": "Quillfeather", "email": EMAIL, "phone": PHONE},
             "billing": {"streetAddress": STREET, "postalCode": POSTAL},
             "creditCard": {"bin": BIN, "last4": LAST4, "cardholderName": NAME},
             "customerDetails": {"deviceData": ADDRESS},
             "processorResponseCode": "2001", "processorResponseText": "Insufficient Funds",
             "merchantAdviceCode": "21", "merchantAdviceCodeText": "Stop recurring payment", "cvvResponseCode": "M"}
RESPONSES = {
    "Stripe error body": {"error": {**STRIPE_ERROR, "payment_intent": {**STRIPE_INTENT, "last_payment_error": STRIPE_ERROR}}},
    "Stripe webhook event": {"id": "evt_zq7v", "object": "event", "type": "payment_intent.payment_failed",
                             "data": {"object": {**STRIPE_INTENT, "last_payment_error": STRIPE_ERROR}}},
    "Stripe Charge": {"id": "ch_zq7v", "object": "charge", "status": "failed", "failure_code": "card_declined",
                      "billing_details": {"email": EMAIL, "name": NAME, "phone": PHONE},
                      "outcome": {"network_status": "declined_by_network", "reason": "insufficient_funds",
                                  "type": "issuer_declined"},
                      "payment_method_details": {"card": {"last4": LAST4, "iin": BIN}}},
    "Braintree sale result": {"success": False, "message": "Insufficient Funds", "transaction": BRAINTREE},
    "Authorize.net held transaction": {
        "transactionResponse": {"responseCode": "4", "authCode": "ZQ7V01", "avsResultCode": "Y", "cvvResultCode": "M",
                                "transId": "zq7v0001", "accountNumber": "XXXX" + LAST4, "accountType": "Visa",
                                "messages": [{"code": "252", "description": "Your order has been received."}]},
        "refId": "zq7v-ref", "messages": {"resultCode": "Ok", "message": [{"code": "I00001", "text": "Successful."}]},
        "billTo": {"firstName": "Ada", "lastName": "Quillfeather", "address": STREET, "zip": POSTAL}},
    "PayPal declined capture": {
        "id": "zq7vorder", "status": "COMPLETED", "payer": {"email_address": EMAIL, "name": {"surname": "Quillfeather"}},
        "payment_source": {"card": {"name": NAME, "last_digits": LAST4, "brand": "VISA"}},
        "purchase_units": [{"payments": {"captures": [{
            "id": "zq7vcap", "status": "DECLINED",
            "processor_response": {"avs_code": "Y", "cvv_code": "M", "response_code": "5120", "payment_advice_code": "21"}}]}}]},
    "Adyen refusal": {"pspReference": "zq7vpsp", "resultCode": "Refused", "refusalReason": "Not enough balance",
                      "refusalReasonCode": "12", "merchantReference": "zq7v-order",
                      "additionalData": {"cardHolderName": NAME, "cardSummary": LAST4, "cardBin": BIN,
                                         "shopperEmail": EMAIL, "shopperIP": ADDRESS}},
    "Checkout.com decline": {"id": "pay_zq7v", "approved": False, "status": "Declined", "response_code": "20051",
                             "response_summary": "Insufficient funds", "reference": "zq7v-order",
                             "customer": {"id": "cus_zq7v", "email": EMAIL, "name": NAME},
                             "source": {"type": "card", "last4": LAST4, "bin": BIN, "name": NAME,
                                        "billing_address": {"address_line1": STREET, "zip": POSTAL}}},
    "Square payment error": {"errors": [{"category": "PAYMENT_METHOD_ERROR", "code": "INSUFFICIENT_FUNDS"}],
                             "payment": {"id": "zq7vpay", "status": "FAILED", "buyer_email_address": EMAIL,
                                         "card_details": {"card": {"last_4": LAST4, "bin": BIN, "cardholder_name": NAME}}}},
    "Dwolla transfer failure": {"_links": {"self": {"href": "https://api.dwolla.com/transfers/zq7v/failure"}},
                                "code": "R01", "description": "Insufficient Funds"},
    "Nacha return as JSON": {"returnCode": "R10", "traceNumber": "zq7v0001", "individualName": NAME},
}

STORED = """async () => {
    const stored = [document.cookie];
    for (const storage of [localStorage, sessionStorage]) {
        for (let i = 0; i < storage.length; i++) stored.push(storage.key(i), storage.getItem(storage.key(i)));
    }
    stored.push(...(await indexedDB.databases()).map(({ name }) => name));
    stored.push(...await caches.keys());
    stored.push(...(await navigator.serviceWorker.getRegistrations()).map(({ scope }) => scope));
    return stored.filter(Boolean);
}"""


def leaks(text):
    return [secret for secret in SECRETS if secret.lower() in text.lower()]


def watch(page, site):
    """Every request, and anything the page reports as wrong."""
    seen = {"requests": [], "problems": []}
    page.on("request", lambda request: seen["requests"].append(request))
    page.on("websocket", lambda socket: seen["problems"].append("websocket " + socket.url))
    page.on("popup", lambda popup: seen["problems"].append("popup " + popup.url))
    page.on("console", lambda message: seen["problems"].append(message.text) if problem(message) else None)
    page.on("pageerror", lambda error: seen["problems"].append(str(error)))
    return seen


def check_sent_and_stored(page, site, seen):
    for request in seen["requests"]:
        # Only the site's own files, fetched, never sent to.
        assert request.url.startswith(site) and request.method == "GET", (request.method, request.url)
        sent = request.url + json.dumps(request.headers) + (request.post_data or "")
        assert not leaks(sent), (request.url, leaks(sent))
    assert seen["problems"] == [], seen["problems"]
    assert page.evaluate(STORED) == []


def check_shown(page, region, what):
    """The result in each tab, its links and the clipboard after each Copy button hold none of the details."""
    # A list of possible matches has no tabs.
    for tab in [None, *region.get_by_role("tab").all()]:
        if tab:
            tab.click()
        text = region.inner_text() + " ".join(region.locator("a[href]").evaluate_all("links => links.map(link => link.href)"))
        assert text.strip() and not leaks(text), (what, tab and tab.inner_text(), leaks(text))
        for button in region.get_by_role("button", name=re.compile("^Copy")).all():
            if button.is_visible():
                button.click()
                copied = page.evaluate("navigator.clipboard.readText()")
                assert copied and not leaks(copied), (what, copied[:200])
    for status in page.get_by_role("status").all():
        assert not leaks(status.inner_text()), (what, status.inner_text())
    assert not leaks(page.title()), page.title()


def check_homepage_inspector(browser, site):
    """Each response pasted on the homepage is read in the tab and shown without its personal details."""
    context = browser.new_context(**CLIPBOARD)
    page = context.new_page()
    seen = watch(page, site)
    page.goto(site)
    started(page)
    box = page.get_by_role("textbox", name="Response, field or code")
    expect(box).to_have_accessible_description(re.compile("Stays in this tab · Runs locally in your browser"))
    history = page.evaluate("history.length")
    output = page.locator(".inspector-output")
    for what, response in RESPONSES.items():
        box.fill(json.dumps(response, indent=2))
        expect(output).to_have_attribute("aria-busy", "false")
        check_shown(page, output, what)
        assert page.url == site, page.url
        assert page.evaluate("history.length") == history
    check_sent_and_stored(page, site, seen)
    context.close()


def check_search_inspector(browser, site):
    """A response pasted into search is read in the tab, and going back to search leaves nothing of it."""
    context = browser.new_context(**CLIPBOARD)
    page = context.new_page()
    seen = watch(page, site)
    page.goto(site + "docs/")
    started(page)
    # React can start on the page before search listens for its shortcut.
    expect(page.locator(".search-trigger[data-ready]").first).to_be_attached()
    history = page.evaluate("history.length")
    dialog = page.get_by_role("dialog")
    search = page.get_by_role("combobox", name="Code or meaning")
    for what in ("Braintree sale result", "Stripe error body", "Checkout.com decline"):
        page.keyboard.press("/")
        # Search gives its box focus as it opens. If it does not open, say what the page showed instead.
        try:
            expect(search).to_be_focused()
        except AssertionError as error:
            shown = page.evaluate("""() => {
                const focused = document.activeElement;
                return {
                    focused: focused && `${focused.tagName} ${focused.className} ${focused.getAttribute('aria-label') || ''}`,
                    statuses: [...document.querySelectorAll('[role=status]')].map(status => status.textContent).filter(Boolean),
                    dialogs: document.querySelectorAll('.search-dialog').length,
                };
            }""")
            raise AssertionError(f"/ did not open search for the {what}: {shown} {seen['problems']}") from error
        page.evaluate("""text => {
            const data = new DataTransfer();
            data.setData('text/plain', text);
            // Firefox fills the event's clipboard from dataType and data, the other engines from clipboardData.
            document.activeElement.dispatchEvent(new ClipboardEvent('paste', {clipboardData: data, dataType: 'text/plain', data: text, bubbles: true, cancelable: true}));
        }""", json.dumps(RESPONSES[what], indent=2))
        expect(dialog.get_by_role("heading", name="Inspect a response")).to_be_visible()
        output = dialog.locator(".inspector-output")
        expect(output).to_have_attribute("aria-busy", "false")
        check_shown(page, output, what)
        dialog.get_by_role("button", name="Back to search").click()
        expect(search).to_have_value("")
        page.keyboard.press("Escape")
        expect(dialog).to_be_hidden()
        # Search takes its next shortcut once the closed dialog has left the page.
        expect(page.locator(".search-dialog")).to_have_count(0)
        assert page.url == site + "docs/", page.url
        assert page.evaluate("history.length") == history
    check_sent_and_stored(page, site, seen)
    context.close()


def main():
    ThreadingHTTPServer.request_queue_size = 128
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        with sync_playwright() as driver:
            browser = launch(driver)
            for check in (check_homepage_inspector, check_search_inspector):
                check(browser, site)
                print(check.__name__.replace("_", " "), "passed")
            browser.close()
        server.shutdown()


if __name__ == "__main__":
    main()
