"""Paste responses into the homepage inspector the way they are copied, against the built site."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "clients/python")]
from browser import BASE, BUILD, launch, Pages, started  # noqa: E402
import decline  # noqa: E402

NO_MATCH = "No catalog match. Choose the provider and operation, or check the response."
FORM = "response=3&responsetext=Stop+Recurring&response_code=262"
ELAVON = "<?xml version='1.0'?><txn><ssl_result>1</ssl_result><ssl_result_message>DECLINED</ssl_result_message></txn>"
# A Nacha return addenda record: 799, the return code, then fixed-width fields to 94 characters.
NACHA = "799R01" + "0" * 15 + " " * 6 + "0" * 8 + " " * 44 + "0" * 15
STRIPE = {"error": {"type": "card_error", "code": "card_declined", "decline_code": "insufficient_funds"}}
# Stripe's error object as its Node library exposes it, without the outer `error` key.
STRIPE_RAW = {"type": "card_error", "code": "card_declined", "decline_code": "insufficient_funds",
              "advice_code": "do_not_try_again", "message": "Your card has insufficient funds."}
PAYPAL_WEBHOOK = {"event_type": "PAYMENT.CAPTURE.DENIED", "resource": {
    "id": "synthetic", "status": "DECLINED", "processor_response": {"response_code": "5120", "payment_advice_code": "21"}}}
PLAID_TRANSACTIONS = {"environment": "production", "error": None, "item_id": "synthetic", "new_transactions": 19,
                      "webhook_code": "DEFAULT_UPDATE", "webhook_type": "TRANSACTIONS"}
ADYEN_WEBHOOK = {"live": "false", "notificationItems": [{"NotificationRequestItem": {
    "eventCode": "AUTHORISATION", "success": "false", "reason": "Refused", "pspReference": "V4HZ4RBFJGXXGN82"}}]}
BRAINTREE_VALIDATION = {"success": False, "message": "Credit card number is invalid.", "errors": {
    "errorDetails": [{"code": "81715", "attribute": "number", "message": "Credit card number is invalid."}]}}
BRAINTREE_VERIFICATION = {"success": False, "message": "Do Not Honor", "verification": {
    "status": "processor_declined", "processorResponseCode": "2000", "processorResponseText": "Do Not Honor",
    "cvvResponseCode": "M"}}


def paste(page, text):
    """Replace the inspector's text the way a paste does, then wait for the reading."""
    page.get_by_role("textbox", name="Response, field or code").fill(text)
    expect(page.locator(".inspector-output")).to_have_attribute("aria-busy", "false")


def receipt_json(page):
    page.get_by_role("tab", name="JSON").click()
    page.get_by_role("radio", name="Raw").check()
    result = json.loads(page.locator(".receipt-panel pre code").inner_text())
    page.get_by_role("tab", name="Summary").click()
    return result


def homepage(browser, site):
    page = browser.new_page()
    page.goto(site)
    started(page)
    return page


def check_wire_text_with_whitespace(browser, site):
    """Form, XML and Nacha text reads the same with the line breaks and spaces a copy picks up."""
    page = homepage(browser, site)
    for text, operation, body in (
        (FORM + "\n", "nmi payment", FORM),
        ("\ufeff" + FORM, "nmi payment", FORM),
        ("  response=2&responsetext=DECLINE&response_code=200", "nmi payment", "response=2&responsetext=DECLINE&response_code=200"),
        ("\n" + ELAVON, "elavon sale", ELAVON),
        ("\n" + NACHA + "  \n", "nacha returnEntry", NACHA),
    ):
        paste(page, text)
        processor, name = operation.split(" ")
        expect(page.locator(".ticket")).to_contain_text(f"Matched by its fields · {name}")
        assert receipt_json(page) == decline.decide({"processor": processor, "operation": name, "response": body}), text
    paste(page, FORM + "\n")
    expect(page.locator(".receipt .alert")).to_contain_text("STOP_RECURRING · 262")
    page.close()


def check_decoded_object_with_chosen_operation(browser, site):
    """A JSON object reads the same once its form, Heartland or Nacha operation is chosen from the menu."""
    page = homepage(browser, site)
    menu = page.get_by_role("combobox", name="Provider and operation")
    nmi = {"response": "3", "responsetext": "Stop Recurring", "response_code": "262"}
    heartland = {"Header": {"GatewayRspCode": "-2"}}
    for body, operation in ((nmi, "nmi payment"), (heartland, "heartland gateway")):
        processor, name = operation.split(" ")
        expected = decline.decide({"processor": processor, "operation": name, "response": body})
        paste(page, json.dumps(body))
        expect(page.locator(".ticket")).to_contain_text(f"Detected · {name}")
        assert receipt_json(page) == expected
        menu.select_option(operation)
        expect(page.locator(".inspector-output")).to_have_attribute("aria-busy", "false")
        expect(page.locator(".receipt")).to_be_visible()
        assert receipt_json(page) == expected, operation
        menu.select_option("")
        expect(page.locator(".inspector-output")).to_have_attribute("aria-busy", "false")
    # The Nacha example, read again under its own operation.
    page.get_by_role("group", name="Examples").get_by_role("button", name="Nacha").click()
    page.get_by_role("button", name="Inspect", exact=True).click()
    expect(page.locator(".inspector-output")).to_have_attribute("aria-busy", "false")
    expect(page.locator(".receipt .outcome :is(h2, h3)")).to_have_text("Unauthorized")
    assert receipt_json(page) == decline.decide(
        {"processor": "nacha", "operation": "returnEntry", "response": {"returnCode": "R10"}})
    page.close()


def check_refused_response(browser, site):
    """When the library knows the operation and refuses the response, the page says so and guesses nothing."""
    page = homepage(browser, site)
    for body, label in (
        ({"paymentId": "synthetic", "transactionType": "Auth", "result": {"status": "approved"}}, "Nuvei / sale"),
        ({"mti": "0100", "fields": {"39": "00"}}, "ISO 8583 Field 39 / response1987"),
        ({"getTransactionDetailsResponse": {"transaction": {"transactionStatus": "settledSuccessfully"}},
          "messages": {"resultCode": "Ok"}}, "Authorize.net / getTransactionDetails"),
    ):
        assert decline.detect_and_inspect(body)["error"] == "invalid_input"
        paste(page, json.dumps(body))
        expect(page.locator(".inspector-status")).to_have_text(
            f"This response has the keys of {label} but does not fit that operation. Check the response.")
        expect(page.locator(".receipt, .matches")).to_have_count(0)
    page.close()


def check_unrecognized_responses(browser, site):
    """A response the library does not recognize is not named after a provider whose reading it refuses."""
    page = homepage(browser, site)
    # Another Plaid webhook family, a flag sent as text, a numeric code, a success flag beside unknown codes
    # and a Nuvei authorization, which the sale reader refuses.
    for body in (PLAID_TRANSACTIONS, ADYEN_WEBHOOK, {"responseCode": 51}, BRAINTREE_VALIDATION,
                 {"transactionType": "Auth", "result": {"status": "approved"}}):
        assert decline.detect_and_inspect(body) == {"error": "unrecognized_operation"}
        paste(page, json.dumps(body, indent=2))
        expect(page.locator(".inspector-status")).to_have_text(NO_MATCH)
        expect(page.locator(".receipt, .matches")).to_have_count(0)
    # A Braintree verification has no Stax in it, only Braintree fields.
    paste(page, json.dumps(BRAINTREE_VERIFICATION, indent=2))
    expect(page.locator(".matches > p")).to_contain_text("The library does not recognize this response.")
    expect(page.locator(".matches li strong")).to_have_text(["Braintree"] * 3)
    page.close()


def close_brackets(page):
    """JSON cut off part way is read as far as it goes only when asked, since a stop in its lost end would vanish."""
    expect(page.locator(".receipt")).to_have_count(0)
    page.get_by_role("button", name="Close 2 brackets and read").click()
    expect(page.locator(".inspector-output")).to_have_attribute("aria-busy", "false")


def check_partial_json(browser, site):
    """Lines copied with their trailing comma are read like whole JSON. A response cut off part way is read once its
    brackets are closed."""
    page = homepage(browser, site)
    paste(page, '"decline_code": "insufficient_funds",')
    expect(page.locator(".matched")).to_have_text("Stripe · matched error.decline_code insufficient_funds")
    assert receipt_json(page) == decline.decide(
        {"processor": "stripe", "api": "v1", "field": "error.decline_code", "code": "insufficient_funds"})
    paste(page, '    "code": "card_declined",\n    "decline_code": "insufficient_funds",')
    expect(page.locator(".matches li code")).to_contain_text(["v1 / error.code", "v1 / error.decline_code"])

    paste(page, json.dumps(STRIPE)[:-2])
    close_brackets(page)
    expect(page.locator(".ticket")).to_contain_text("Detected · error")
    assert receipt_json(page) == decline.decide({"processor": "stripe", "operation": "error", "response": STRIPE})
    # Cut off inside a key: the members before it are read.
    transaction = {"status": "processor_declined", "processorResponseCode": "2001", "merchantAdviceCode": "21"}
    text = json.dumps({"transaction": {**transaction, "processorResponseText": "Insufficient Funds"}}, indent=2)
    paste(page, text[:text.index("processorResponseText") + 13])
    close_brackets(page)
    expect(page.locator(".receipt .alert")).to_contain_text("STOP_RECURRING · 21")
    assert receipt_json(page) == decline.decide(
        {"processor": "braintree", "operation": "transaction", "response": {"transaction": transaction}})

    page.get_by_role("combobox", name="Provider and operation").select_option("stripe error")
    expect(page.locator(".inspector-output")).to_have_attribute("aria-busy", "false")
    paste(page, json.dumps(STRIPE)[:-2])
    close_brackets(page)
    expect(page.locator(".receipt .outcome :is(h2, h3)")).to_have_text("Insufficient funds")
    page.close()


def check_fields_of_one_snippet(browser, site):
    """Codes from several fields of one response are listed as fields it carries, stops first."""
    page = homepage(browser, site)
    paste(page, json.dumps(STRIPE_RAW, indent=2))
    expect(page.locator(".matches > p")).to_have_text(
        "The library does not recognize this response. 4 of its fields have catalog codes, some under more than"
        " one provider. Stops are listed first. Choose a field to see its decision.")
    first = page.locator(".matches li").first
    expect(first.locator("code")).to_have_text("v1 / error.advice_code")
    expect(first.locator("b")).to_contain_text("Stop")

    paste(page, json.dumps(PAYPAL_WEBHOOK, indent=2))
    expect(page.locator(".matches > p")).to_have_text(
        "The library does not recognize this response. 2 of its fields have catalog codes. Stops are listed first."
        " Choose a field to see its decision.")
    expect(page.locator(".matches li code")).to_have_text(
        ["orders-v2 / processor_response.payment_advice_code", "orders-v2 / processor_response.response_code"])
    page.locator(".matches li").first.get_by_role("button").click()
    expect(page.locator(".receipt .alert")).to_contain_text("STOP_RECURRING · 21")
    assert receipt_json(page) == decline.decide(
        {"processor": "paypal", "api": "orders-v2", "field": "processor_response.payment_advice_code", "code": "21"})
    page.close()


def check_quoted_code(browser, site):
    """A code pasted with its JSON quotes is looked up without them."""
    page = homepage(browser, site)
    paste(page, '"2001"')
    expect(page.locator(".matches")).to_contain_text("2001 is a code in 3 fields")
    page.close()


def check_menu_order_in_every_locale(browser, site):
    """The operation menu keeps the built order in languages that sort letters differently."""
    html = (BUILD / "index.html").read_text()
    built = re.findall(r'<option value="[^"]+"[^>]*>([^<]+)</option>', html)
    assert len(built) > 20, built
    for locale in ("cs-CZ", "sk-SK"):
        context = browser.new_context(locale=locale)
        page = context.new_page()
        errors = []
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.goto(site)
        started(page)
        expect(page.locator(".inspector select option")).to_have_text(["Detect the provider", *built])
        page.wait_for_timeout(200)
        assert not errors, (locale, errors)
        context.close()


def check_reading_code_loads_when_used(browser, site):
    """The homepage preloads none of the code that reads a paste or walks the catalog's rows."""
    html = (BUILD / "index.html").read_text()
    preloaded = set(re.findall(r'rel="modulepreload"[^>]*href="[^"]*/assets/([^"]+)"', html))
    scripts = {path.name: path.read_text() for path in (BUILD / "assets").glob("*.js")}
    # Text from run.ts, and a key only code that reads the catalog file uses.
    for marker in ("Paste a response or type a code.", "entriesByScope"):
        holders = {name for name, code in scripts.items() if marker in code}
        assert holders, marker
        assert not holders & preloaded, (marker, sorted(holders & preloaded))


def main():
    ThreadingHTTPServer.request_queue_size = 128
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        with sync_playwright() as driver:
            browser = launch(driver)
            for check in (check_wire_text_with_whitespace, check_decoded_object_with_chosen_operation,
                          check_refused_response, check_unrecognized_responses, check_partial_json,
                          check_fields_of_one_snippet, check_quoted_code, check_menu_order_in_every_locale,
                          check_reading_code_loads_when_used):
                check(browser, site)
                print(check.__name__.replace("_", " "), "passed")
            browser.close()
        server.shutdown()


if __name__ == "__main__":
    main()
