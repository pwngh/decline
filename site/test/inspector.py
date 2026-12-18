"""Read responses, parts of responses and codes in the homepage inspector, in a browser, against the built site.

The published homepage's own checks, test/docs-paste-browser.py and test/docs-debugger-browser.py, set what it must do.
test/home.py already covers the Code tab snippets, the examples' JSON, arrow keys on the result tabs, a failed catalog
load, pasting into search and the shared links themselves. This file covers the rest of what those two checked."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from threading import Thread
import traceback
from urllib.parse import quote

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
# Run directly or through a launcher script, this file imports the helpers beside it and the library's Python client.
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "clients/python")]
from browser import BASE, BUILD, CLIPBOARD, launch, Pages, problem, started, XML_ERRORS  # noqa: E402
import decline  # noqa: E402  The library's own decision for each response.

CATALOG = json.loads((BUILD / "catalog.json").read_text(encoding="utf-8"))
# Each processor's name as the pages show it.
NAMES = {scope.split("|")[0]: name for scope, (name, _) in
         json.loads((BUILD / "search-index.json").read_text(encoding="utf-8"))["scopes"].items()}
# Stands for anything private in a pasted response: a name, an email address, an id. It must stay in the box.
MARKER = "PRIVATE_PASTE_TEST_123456"
MISFIT = "This response does not fit the chosen operation. Check the operation and the response."

# Responses the published paste view and debugger read, with the marker where a merchant's data would be.
BRAINTREE = {"status": "processor_declined", "processorResponseCode": "2001", "merchantAdviceCode": "21",
             "cvvResponseCode": MARKER, "id": MARKER}
# Optional fields sent empty, as Braintree sends them, alone and inside a wrapper with other values beside it.
BLANKS = {"status": "processor_declined", "avsPostalCodeResponseCode": None, "avsStreetAddressResponseCode": "",
          "cvvResponseCode": False, "merchantAdviceCode": "03", "private": None}
WRAPPED = {"transaction": BLANKS, "avsPostalCodeResponseCode": None, "avsStreetAddressResponseCode": "",
           "merchantAdviceCode": "21"}
INTENT = {"object": "payment_intent", "last_payment_error": {
    "decline_code": "insufficient_funds", "code": "card_declined", "type": "card_error",
    "network_decline_code": MARKER}}
EVENT = {"object": "event", "type": "payment_intent.payment_failed",
         "data": {"object": INTENT, "previous_attributes": {"last_payment_error": {"decline_code": MARKER}}}}
ADVICE = {"object": "payment_intent", "last_payment_error": {
    "type": "card_error", "code": "card_declined", "decline_code": "insufficient_funds",
    "advice_code": "do_not_try_again", "message": MARKER}}
STOLEN = {"error": {"type": "card_error", "code": "card_declined", "decline_code": "stolen_card",
                    "advice_code": "confirm_card_data"}}
CHECKOUT = {"response_code": "20051", "approved": False, "status": "Declined",
            "processing": {"recommendation_code": "03", "partner_merchant_advice_code": "21", "partner_id": MARKER}}
AUTHORIZE_NET = {"messages": {"resultCode": "Error", "message": {"code": "E00027", "text": MARKER}},
                 "transactionResponse": {"responseCode": "2", "avsResultCode": "", "cvvResultCode": " ", "private": ""}}
CHARGE = {"type": "CHARGE", "status": "FAILED", "failure_code": "settlement_failed",
          "messages": [{"code": "invalid_data", "message": MARKER}, {"code": "new_gateway_message"}], "id": MARKER}
PAYPAL = {"status": "COMPLETED", "purchase_units": [{"payments": {"captures": [
    {"processor_response": {"response_code": code, "payment_advice_code": "03"}} for code in ("9520", "1380")]}}]}
LOGIN = {"error_code": "ITEM_LOGIN_REQUIRED", "error_message": MARKER}
NMI = "response=3&responsetext=Stop+Recurring&response_code=262"
# A Nacha return addenda record: type 7, addenda 99, reason R01, trace numbers and empty addenda information.
NACHA = "799R01" + "091000010000001" + " " * 6 + "09100001" + " " * 44 + "091000010000001"
HEARTLAND = ('<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body>'
             '<PosResponse xmlns="http://Hps.Exchange.PosGateway"><Ver1.0><Header>'
             f'<GatewayRspCode>0</GatewayRspCode></Header><Private>{MARKER}</Private></Ver1.0></PosResponse>'
             '</soap:Body></soap:Envelope>')

# Each row: the menu's choice ("" detects the operation), the operation the library reads, the response, the outcome
# heading (None to leave it to the JSON) and the stop banners, as the published checks expected them.
CARDS = (
    ("stripe error", "stripe error", {"error": {"decline_code": "do_not_honor", "code": "card_declined",
                                                "network_decline_code": MARKER}}, "Do not honor", []),
    ("", "stripe error", INTENT, "Insufficient funds", []),
    ("stripe error", "stripe error", EVENT, "Insufficient funds", []),
    ("", "stripe error", {"error": {**ADVICE["last_payment_error"], "advice_code": MARKER}}, "Insufficient funds", []),
    ("braintree transaction", "braintree transaction",
     {"status": "processor_declined", "processorResponseCode": "2001", "merchantAdviceCode": "03"},
     "Insufficient funds", ["STOP · 03"]),
    ("braintree transaction", "braintree transaction", BRAINTREE, "Insufficient funds", ["STOP_RECURRING · 21"]),
    ("braintree transaction", "braintree transaction",
     {**BRAINTREE, "processorResponseCode": "2012", "processorResponseType": "hard_declined"},
     "Lost or stolen", ["STOP · 2012", "STOP · hard_declined", "STOP_RECURRING · 21"]),
    ("braintree transaction", "braintree transaction",
     {"status": "processor_declined", "processorResponseCode": "2001"}, "Insufficient funds", []),
    # Text in a code field is neither shown nor allowed to hide the stop beside it.
    ("braintree transaction", "braintree transaction", {"processorResponseCode": MARKER}, "Invalid for this field", []),
    ("braintree transaction", "braintree transaction", {"processorResponseCode": MARKER, "merchantAdviceCode": "21"},
     "Outcome unresolved", ["STOP_RECURRING · 21"]),
    ("braintree transaction", "braintree transaction", BLANKS, "Payment declined", ["STOP · 03"]),
    # Advice 21 beside the wrapper is not the transaction's own.
    ("braintree transaction", "braintree transaction", WRAPPED, "Payment declined", ["STOP · 03"]),
    ("square error", "square error", {"errors": [{"code": "CARD_DECLINED"}, {"code": "CARD_EXPIRED"}]},
     "Outcome unresolved", ["RETIRE CARD · CARD_EXPIRED · Item 2"]),
    ("authorize.net transaction", "authorize.net transaction", {"transactionResponse": {"responseCode": "4"}},
     "Held for review", []),
    # A code the catalog does not list, and a number where the field holds text.
    ("authorize.net transaction", "authorize.net transaction", {"transactionResponse": {"responseCode": "04"}},
     "No catalog match", []),
    ("authorize.net transaction", "authorize.net transaction", {"transactionResponse": {"responseCode": 4}},
     "Invalid for this field", []),
    ("authorize.net transaction", "authorize.net transaction", AUTHORIZE_NET, "Payment declined", []),
    ("", "checkout.com payment", CHECKOUT, "Insufficient funds", ["STOP · 03", "STOP · 21"]),
    # Advice the catalog does not know leaves the known stop beside it in place.
    ("", "checkout.com payment", {**CHECKOUT, "processing": {**CHECKOUT["processing"], "recommendation_code": MARKER}},
     "Insufficient funds", ["STOP · 21"]),
    ("affinipay charge", "affinipay charge", {"type": "transaction.failed", "id": MARKER, "data": CHARGE},
     "Settlement failure", []),
)
FORMATS = (
    ("nmi payment", "nmi payment", "response_code=201&response=2", "Do not honor", []),
    ("nmi payment", "nmi payment", "response_code=%32%30%31", "Do not honor", []),
    ("nacha returnEntry", "nacha returnEntry", "799R01".ljust(94), "Insufficient funds", []),
    ("nacha returnEntry", "nacha returnEntry", "799R01".ljust(94) + "\n", "Insufficient funds", []),
    ("nacha returnEntry", "nacha returnEntry", f"799R01={MARKER}".ljust(94), "Insufficient funds", []),
    ("nacha returnEntry", "nacha returnEntry", f"799R01:{MARKER}".ljust(94), "Insufficient funds", []),
    ("", "nacha returnEntry", NACHA, "Insufficient funds", []),
    ("elavon sale", "elavon sale", f"<txn><ssl_result>1</ssl_result><other><email>{MARKER}</email></other></txn>",
     "Transaction unsuccessful", []),
    ("", "heartland gateway", HEARTLAND, None, []),
    ("", "iso8583 response1987", {"mti": "0210", "fields": {"39": "05"}}, "Do not honor", []),
    ("plaid authError", "plaid authError", {"webhook_type": "ITEM", "webhook_code": "ERROR", "error": LOGIN},
     "Authentication required", []),
    ("", "plaid authError", {"item": {"item_id": MARKER, "error": LOGIN}}, "Authentication required", []),
    ("dwolla event", "dwolla event", {"topic": "customer_suspended"}, "Account restricted",
     ["PAUSE_CUSTOMER_TRANSFERS · customer_suspended"]),
)


def watch(page, site, *expected):
    """Collect console errors and warnings, page errors and requests to other servers, except expected messages."""
    problems = []
    page.on("console", lambda message: problems.append(message.text) if problem(message)
            and not any(text in message.text for text in (*expected, *XML_ERRORS)) else None)
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("request", lambda request: None if request.url.startswith((site, "data:"))
            else problems.append(request.url))
    return problems


def box(scope):
    return scope.get_by_role("textbox", name="Response, field or code")


def menu(scope):
    return scope.get_by_role("combobox", name="Provider and operation")


def settled(scope):
    expect(scope.locator(".inspector-output")).to_have_attribute("aria-busy", "false")


def paste(scope, text, operation=None):
    """Replace the box's text the way a paste does and wait for the reading. An operation is chosen first, if given."""
    if operation is not None:
        box(scope).fill("")
        if menu(scope).input_value() == operation and operation:
            # An example's operation shows in the menu without being chosen. Choose it.
            menu(scope).select_option("")
        menu(scope).select_option(operation)
    box(scope).fill(text)
    settled(scope)


def show(scope, tab):
    button = scope.get_by_role("tab", name=tab)
    button.click()
    expect(button).to_have_attribute("aria-selected", "true")


def tab_text(scope, tab):
    show(scope, tab)
    text = scope.locator(".inspector-output").inner_text()
    show(scope, "Summary")
    return text


def receipt_json(scope):
    show(scope, "JSON")
    scope.get_by_role("radio", name="Raw").check()
    result = json.loads(scope.locator(".receipt-panel pre code").inner_text())
    show(scope, "Summary")
    return result


def clipboard(page):
    return page.evaluate("navigator.clipboard.readText()")


# Where a Code tab snippet's response argument opens, and the line that closes it, in each language.
RESPONSE = {"JavaScript": ("response: {", "\n  },"), "Python": ('"response": {', "\n    },"), "PHP": ("'response' => [", "\n    ],")}


def response_literals(code, language):
    """The keys and strings of the response a Code tab snippet writes out, or none when it reads the variable `body`."""
    opener, closer = RESPONSE[language]
    if opener not in code:
        return []
    literal = code[code.index(opener):]
    literal = literal[len(opener) - 1:literal.index(closer)]
    quote = "'" if language == "PHP" else '"'
    found = re.findall(rf"{quote}((?:[^{quote}\\]|\\.)*){quote}", literal)
    if language == "JavaScript":
        found += re.findall(r"^\s*([A-Za-z_$][\w$]*):", literal, re.M)
    return found


def literals_of(value):
    """Every key and string in a decide() result, with the keys of each field path it names."""
    found = set()
    if isinstance(value, dict):
        for key, inner in value.items():
            found |= {key} | literals_of(inner)
    elif isinstance(value, list):
        for inner in value:
            found |= literals_of(inner)
    elif isinstance(value, str):
        found |= {value} | {part for part in re.split(r"\.|\[\]", value) if part}
    return found


def fits(page):
    return page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def matched_line(processor, result):
    """The receipt's line naming each field read, worded from the library's own result."""
    if "report" in result:
        signals = result["report"]["signals"]
        mapped = [signal for signal in signals if "sources" in signal["result"]]
        names = [f"{signal['field']} {signal['result']['code']}"
                 + ("" if signal.get("index") is None else f" · Item {signal['index'] + 1}") for signal in mapped]
        invalid = sum("error" in signal["result"] for signal in signals)
        unknown = len(signals) - len(mapped) - invalid
    else:
        names, unknown, invalid = [f"{result['field']} {result['code']}"], 0, 0
    line = f"{NAMES[processor]} · " + (f"matched {', '.join(names)}" if names else "no field matched")
    if unknown:
        line += f" · {unknown} field{'' if unknown == 1 else 's'} without a catalog entry"
    if invalid:
        line += f" · {invalid} field{'' if invalid == 1 else 's'} with an invalid value"
    return line


def unmapped_notice(result):
    """The notices under the outcome: codes the catalog does not list, then values the library refused."""
    signals = result.get("report", {}).get("signals", [])
    invalid = sum("error" in signal["result"] for signal in signals)
    unknown = sum("sources" not in signal["result"] for signal in signals) - invalid
    notices = []
    if unknown:
        notices.append(f"{unknown} field{' has' if unknown == 1 else 's have'} no catalog entry for the value sent.")
    if invalid:
        notices.append(f"{invalid} field{' has a value' if invalid == 1 else 's have values'} the library does not accept.")
    return notices or None


def code_rows(code):
    """Every field that holds this exact code, in the catalog's order, as the library looks it up."""
    rows = []
    for scope in CATALOG["entriesByScope"]:
        processor, api, field = scope.split("|")
        if "sources" in decline.lookup({"processor": processor, "api": api, "field": field, "code": code}):
            rows.append((processor, api, field))
    return rows


def shared_link(*codes):
    """An `#inspect=` link from the published site naming Braintree rows: [row, code inside a range or null, item]."""
    def values(entries):
        """Object.values order: keys that are array indexes, ascending, then the rest as written."""
        index = [key for key in entries if re.fullmatch(r"0|[1-9][0-9]*", key) and int(key) < 2**32 - 1]
        return [entries[key] for key in sorted(index, key=int)] + [v for k, v in entries.items() if k not in index]

    rows = [row for scope in values(CATALOG["entriesByScope"]) for row in [*values(scope["exact"]), *scope["ranges"]]]
    items = []
    for field, code in codes:
        for i, row in enumerate(rows):
            span = row.get("codeRange")
            if row["processor"] != "braintree" or row["field"] != field:
                continue
            if not span and row["code"] == code:
                items.append([i, None, None])
                break
            if span and len(code) == len(span["first"]) and span["first"] <= code <= span["last"]:
                items.append([i, code, None])
                break
    return "#inspect=" + quote(json.dumps([1, CATALOG["dataVersion"], items], separators=(",", ":")), safe="")


def expect_reading(page, chosen, call, response, heading, stops):
    """Paste a response and compare what the receipt shows with the library's own decision for it."""
    text = response if isinstance(response, str) else json.dumps(response, indent=2)
    paste(page, text, chosen)
    processor, operation = call.split(" ")
    expected = decline.decide({"processor": processor, "operation": operation, "response": response})
    receipt = page.locator(".receipt")
    expect(page.locator(".matched")).to_have_text(matched_line(processor, expected))
    if heading:
        expect(receipt.locator(".outcome :is(h2, h3)")).to_have_text(heading)
    expect(receipt.locator(".alert b")).to_have_text(stops)
    notice = unmapped_notice(expected)
    if notice:
        expect(receipt.locator(".notice")).to_have_text(notice)
    else:
        expect(receipt.locator(".notice")).to_have_count(0)
    assert receipt_json(page) == expected, (chosen, call, text)
    # What the response says beside its codes never reaches the summary, and the Code tab holds nothing pasted.
    assert MARKER not in page.locator(".inspector-output").inner_text(), (call, text)
    assert MARKER not in tab_text(page, "Code"), (call, text)
    return expected


def check_card_responses(browser, site):
    """Card responses from each processor the published checks pasted, with the decision and stops each must show."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    for row in CARDS:
        expect_reading(page, *row)
    receipt = page.locator(".receipt")

    expect_reading(page, "", "paypal order", PAYPAL, None, ["STOP · 9520 · Item 1", "STOP · 03 · Item 1",
                                                           "STOP · 03 · Item 2"])
    expect(receipt.locator(".alert").first).to_contain_text("Retire the card.")
    expect(receipt.locator(".signal")).to_contain_text("Invalid card · 1380 · Item 2")
    expect_reading(page, "", "affinipay charge", {"messages": [{"code": "card_number_incorrect"}]}, "Invalid card", [])
    expect(receipt.locator(".next")).to_contain_text("Verify the saved card details again.")
    # A value the catalog does not know can be an identifier. The summary counts it without showing it, though the
    # JSON tab, which is the library's own output, lists it.
    expect_reading(page, "stripe error", "stripe error",
                   {"error": {"decline_code": "lost_card", "code": "tok_private_test"}}, "Lost or stolen",
                   ["RETIRE CARD · lost_card"])
    assert "tok_private_test" not in page.locator(".inspector-output").inner_text()

    # A response the chosen operation cannot read is not decided.
    paste(page, json.dumps({"type": "transaction.failed", "status": "COMPLETED", "data": CHARGE}), "affinipay charge")
    expect(page.locator(".inspector-status")).to_have_text(MISFIT)
    expect(receipt).to_have_count(0)
    assert not problems, problems
    page.close()


def check_gateway_formats(browser, site):
    """Form bodies, Nacha return records, XML, ISO 8583 messages and bank responses, read as the library reads them."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    for row in FORMATS:
        expect_reading(page, *row)
    expect(page.locator(".receipt .alert")).to_contain_text("Pause transfers")
    # Text the chosen operation cannot read: a record cut short, and XML with a document type.
    for operation, text in (("nacha returnEntry", "799R01"),
                            ("elavon sale", "<!DOCTYPE txn><txn><ssl_result>1</ssl_result></txn>")):
        paste(page, text, operation)
        expect(page.locator(".inspector-status")).to_have_text(MISFIT)
        expect(page.locator(".receipt")).to_have_count(0)
    assert not problems, problems
    page.close()


def check_examples(browser, site):
    """Each example shows its response, operation and decision. Sources start closed; their links open a new tab."""
    page = browser.new_page(viewport={"width": 390, "height": 844})
    problems = watch(page, site)
    page.goto(site)
    started(page)
    receipt = page.locator(".receipt")
    examples = page.get_by_role("group", name="Examples").get_by_role("button")
    outcomes = {"Braintree": ("Insufficient funds", ["STOP_RECURRING · 21"]), "Authorize.net": ("Held for review", []),
                "Stripe": ("Do not honor", []), "Nacha": ("Unauthorized", [])}
    expect(examples).to_have_text(list(outcomes))
    for name, (heading, stops) in outcomes.items():
        example = examples.filter(has_text=name)
        example.click()
        expect(example).to_have_attribute("aria-pressed", "true")
        expect(page.get_by_role("group", name="Examples").locator("[aria-pressed=true]")).to_have_count(1)
        operation = menu(page).input_value()
        processor, call = operation.split(" ")
        result = decline.decide({"processor": processor, "operation": call,
                                 "response": json.loads(box(page).input_value())})
        expect(receipt.locator(".ticket span")).to_have_text("Example")
        expect(page.locator(".matched")).to_have_text(matched_line(processor, result))
        expect(receipt.locator(".outcome :is(h2, h3)")).to_have_text(heading)
        expect(receipt.locator(".alert b")).to_have_text(stops)
        sources = receipt.locator(".receipt-cited")
        expect(sources).to_have_js_property("open", False)
        sources.locator("summary").press("Enter")
        expect(sources).to_have_js_property("open", True)
        links = sources.get_by_role("link")
        expect(links.first).to_be_visible()
        for i in range(links.count()):
            expect(links.nth(i)).to_have_attribute("target", "_blank")
            expect(links.nth(i)).to_have_attribute("rel", "noopener noreferrer")
        assert fits(page), name
        # The next result keeps them open (check_sources_close_for_each_example), so close them here.
        sources.locator("summary").click()
        if name == "Authorize.net":
            # The hold leads, the address check follows, and nothing reads as permission to retry.
            expect(receipt.locator(".next")).to_contain_text("status")
            expect(receipt.locator(".signal strong")).to_have_text([re.compile("^AVS mismatch")])
            expect(receipt.get_by_text("This result does not authorize a retry.")).to_be_visible()
            assert "check_status_first" not in receipt.inner_text()

    # A focused example is selected whole, so a paste replaces it, and the menu goes back to detecting.
    examples.filter(has_text="Nacha").click()
    box(page).focus()
    assert page.evaluate("[document.activeElement.selectionStart, document.activeElement.selectionEnd]") == \
        [0, len(box(page).input_value())]
    page.keyboard.insert_text(json.dumps(STOLEN))
    settled(page)
    expect(box(page)).to_have_value(json.dumps(STOLEN))
    expect(menu(page)).to_have_value("")
    expect(receipt.locator(".ticket span")).to_have_text("Detected · error")
    assert not problems, problems
    page.close()


def check_sources_close_for_each_example(browser, site):
    """Each example opens with its sources closed, as each demo did on the published homepage."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    examples = page.get_by_role("group", name="Examples").get_by_role("button")
    sources = page.locator(".receipt .receipt-cited")
    expect(sources).to_have_js_property("open", False)
    sources.locator("summary").press("Enter")
    expect(sources).to_have_js_property("open", True)
    examples.filter(has_text="Authorize.net").click()
    expect(page.locator(".receipt .outcome :is(h2, h3)")).to_have_text("Held for review")
    assert not problems, problems
    expect(sources, "The next example's sources should start closed").to_have_js_property("open", False)
    page.close()


def check_operation_menu(browser, site):
    """Operations a response fits are offered. A chosen operation stays for new text; one an example set does not."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    status = page.locator(".inspector-status")
    scope = page.locator(".receipt .ticket span")
    error = {"ErrorResponse": {"messages": {"resultCode": "Error", "message": {"code": "E00007", "text": MARKER}}}}
    paste(page, json.dumps(error), "")
    expect(status).to_have_text("This response fits more than one operation.")
    options = page.locator(".operations button")
    expect(options).to_have_text(["Authorize.net / getTransactionDetails", "Authorize.net / transaction"])
    options.first.click()
    settled(page)
    expect(menu(page)).to_have_value("authorize.net getTransactionDetails")
    expect(scope).to_have_text("getTransactionDetails")
    result = decline.decide({"processor": "authorize.net", "operation": "getTransactionDetails", "response": error})
    expect(page.locator(".matched")).to_have_text(matched_line("authorize.net", result))
    assert receipt_json(page) == result
    assert MARKER not in page.locator(".inspector-output").inner_text()

    # New text is read with the chosen operation, until detection is chosen again.
    held = {"transactionResponse": {"responseCode": "4"}}
    paste(page, json.dumps(held))
    expect(menu(page)).to_have_value("authorize.net getTransactionDetails")
    expect(scope).to_have_text("getTransactionDetails")
    assert receipt_json(page) == decline.decide(
        {"processor": "authorize.net", "operation": "getTransactionDetails", "response": held})
    menu(page).select_option("")
    settled(page)
    expect(scope).to_have_text("Detected · transaction")
    expect(page.locator(".receipt .outcome :is(h2, h3)")).to_have_text("Held for review")

    # One field alone is read by the chosen operation, as the published debugger read it.
    paste(page, '{"merchantAdviceCode":"21"}', "braintree transaction")
    expect(menu(page)).to_have_value("braintree transaction")
    expect(page.locator(".receipt .alert")).to_contain_text("Stop the recurring payment covered")

    # An example sets its own operation, which new text does not keep.
    page.get_by_role("group", name="Examples").get_by_role("button", name="Stripe").click()
    expect(menu(page)).to_have_value("stripe error")
    paste(page, json.dumps(held))
    expect(menu(page)).to_have_value("")
    expect(scope).to_have_text("Detected · transaction")

    # Clear empties the box and the result. A chosen operation stays for the next paste.
    menu(page).select_option("stripe error")
    settled(page)
    page.get_by_role("button", name="Clear").click()
    expect(box(page)).to_have_value("")
    expect(box(page)).to_be_focused()
    expect(page.locator(".inspector-output")).to_have_text("")
    expect(menu(page)).to_have_value("stripe error")
    assert not problems, problems
    page.close()


def check_choices_by_keyboard(browser, site):
    """A bare code lists every field that holds it, in catalog order. Tab reaches a choice, and Enter or Space picks."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    # A code only one field holds is read at once.
    for code, processor, api, field, stops in (
            ("do_not_honor", "stripe", "v1", "error.decline_code", []),
            ("200R3", "checkout.com", "payments-201", "response_code", ["STOP · 200R3"])):
        paste(page, code)
        expect(page.locator(".matches")).to_have_count(0)
        expect(page.locator(".receipt .ticket span")).to_have_text(f"{api} / {field}")
        expect(page.locator(".receipt .alert b")).to_have_text(stops)
        assert receipt_json(page) == decline.decide({"processor": processor, "api": api, "field": field, "code": code})
    # The published debugger's lookup of 200R3 named the collections the stop order covers.
    expect(page.locator(".receipt .alert")).to_contain_text("future collections")
    for code, processor, api, field, key in (
            ("4", "authorize.net", "json", "transactionResponse.responseCode", "Enter"),
            ("2001", "braintree", "node", "processorResponseCode", "Enter"),
            ("R10", "nacha", "ach", "returnCode", "Space")):
        paste(page, code)
        rows = code_rows(code)
        expect(page.locator(".matches > p")).to_have_text(
            f"{code} is a code in {len(rows)} fields. Choose the field your response used.")
        expect(page.locator(".matches li code")).to_have_text([f"{a} / {f}" for _, a, f in rows])
        expect(page.locator(".matches li strong")).to_have_text([NAMES[p] for p, _, _ in rows])
        choice = page.locator(".matches li").nth(rows.index((processor, api, field))).get_by_role("button")
        box(page).focus()
        for _ in range(len(rows) + 8):
            page.keyboard.press("Tab")
            if choice.evaluate("node => node === document.activeElement"):
                break
        expect(choice).to_be_focused()
        page.keyboard.press(key)
        expect(page.locator(".receipt .ticket span")).to_have_text(f"{api} / {field}")
        settled(page)
        expect(choice).to_have_attribute("aria-pressed", "true")
        expect(choice).to_be_focused()
        expect(page.locator(".matches [aria-pressed=true]")).to_have_count(1)
        result = decline.decide({"processor": processor, "api": api, "field": field, "code": code})
        expect(page.locator(".matched")).to_have_text(matched_line(processor, result))
        assert receipt_json(page) == result, code
    assert not problems, problems
    page.close()


def check_partial_json(browser, site):
    """Part of a response, without its parents or its braces, is read by its field names."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    field = {"processor": "stripe", "api": "v1", "field": "error.decline_code", "code": "do_not_honor"}
    snippets = ('decline_code: "do_not_honor"', '{"decline_code":"do_not_honor"}',
                '{"error.decline_code":"do_not_honor"}')
    for snippet in snippets:
        paste(page, snippet, "")
        expect(page.locator(".receipt .ticket span")).to_have_text("v1 / error.decline_code")
        expect(page.locator(".matched")).to_have_text("Stripe · matched error.decline_code do_not_honor")
        assert receipt_json(page) == decline.decide(field), snippet
    # Lines copied out of a longer response.
    lines = '"processorResponseCode": "2001",\n"merchantAdviceCode": "21"'
    paste(page, lines)
    expect(page.locator(".receipt .alert b")).to_have_text(["STOP_RECURRING · 21"])
    assert receipt_json(page) == decline.decide(
        {"processor": "braintree", "operation": "transaction", "response": json.loads("{" + lines + "}")})

    # With Stripe chosen, the published paste view suggested error.decline_code for each of these.
    missed = []
    for snippet in snippets:
        paste(page, snippet, "stripe error")
        shown = page.locator(".inspector-output").inner_text()
        if "error.decline_code" not in shown:
            missed.append((snippet, shown.replace("\n", " ")))
    assert not missed, f"With Stripe chosen, these name no field: {missed}"
    assert not problems, problems
    page.close()


def check_malformed_json(browser, site):
    """JSON that cannot be read says so, and is no code to search for. JSON cut off at its end is not read as far as it goes."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    misread = []
    for text in ("{", '{"error":{"decline_code":"do_not_honor"}', '{"processorResponseCode": "2001", ',
                 '{"error" {"decline_code": "do_not_honor"}}', '{"processorResponseCode": }'):
        paste(page, text, "")
        expect(box(page)).to_have_value(text)
        expect(page.locator(".receipt")).to_have_count(0)
        status = page.locator(".inspector-status").inner_text()
        offers = page.get_by_role("button", name=re.compile("^Search codes and meanings")).all_inner_texts()
        if offers or "JSON" not in status:
            misread.append((text, status, offers))
    assert not misread, f"Malformed JSON should be reported as such: {misread}"
    assert not problems, problems
    page.close()


def check_too_long(browser, site):
    """A response over 32,768 characters is refused with the limit, as the published pages did, not cut and read."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    cut = []
    for text in (json.dumps({"processorResponseCode": "2001", "merchantAdviceCode": "21", "notes": "x" * 40_000}),
                 "x" * 32_769):
        box(page).fill("")
        box(page).focus()
        # Inserted text goes through the box's own limits, as a paste does.
        page.keyboard.insert_text(text)
        settled(page)
        status = page.locator(".inspector-status").inner_text()
        if "32,768" not in status or page.locator(".receipt").count():
            cut.append(f"{len(text)} characters became {len(box(page).input_value())}, then: {status!r}")
    assert not cut, f"A response over the limit should be refused with the limit: {cut}"
    assert not problems, problems
    page.close()


def check_reading_while_the_catalog_loads(browser, site):
    """While the catalog loads the inspector says so. Only the latest text is read, and Clear leaves nothing behind."""
    def hold(page):
        held = []
        page.route("**/catalog.json", held.append)
        page.goto(site)
        started(page)
        return held

    def release(page, held):
        for _ in range(250):
            if held:
                break
            page.wait_for_timeout(20)
        held.pop().continue_()

    page = browser.new_page()
    problems = watch(page, site)
    held = hold(page)
    status = page.locator(".inspector-status")
    box(page).fill(json.dumps(STOLEN))
    expect(status).to_have_text("Reading the response…")
    expect(page.locator(".inspector-output")).to_have_attribute("aria-busy", "true")
    box(page).fill(NMI)
    expect(status).to_have_text("Reading the response…")
    release(page, held)
    settled(page)
    expect(page.locator(".receipt .alert b")).to_have_text(["STOP_RECURRING · 262"])
    # Only the latest text was read, and the status reads its outcome out.
    expect(status).to_have_text("Payment stopped · Stop recurring 262")
    assert not problems, problems
    page.close()

    page = browser.new_page()
    problems = watch(page, site)
    held = hold(page)
    box(page).fill(json.dumps(STOLEN))
    # Ctrl+Enter reads at once, without waiting for typing to pause.
    box(page).press("ControlOrMeta+Enter")
    expect(page.locator(".inspector-status")).to_have_text("Reading the response…")
    page.get_by_role("button", name="Clear").click()
    release(page, held)
    settled(page)
    expect(page.locator(".inspector-output")).to_have_text("")
    expect(box(page)).to_have_value("")
    assert not problems, problems
    page.close()


def check_offline_after_first_reading(browser, site):
    """Once the first reading has loaded the catalog, the inspector reads offline and asks for nothing more."""
    context = browser.new_context()
    page = context.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    paste(page, json.dumps(STOLEN))
    expect(page.locator(".receipt .outcome :is(h2, h3)")).to_have_text("Lost or stolen")
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    context.set_offline(True)
    lost = json.dumps({**BRAINTREE, "processorResponseCode": "2012"})
    for text, stops in ((lost, ["STOP · 2012", "STOP_RECURRING · 21"]), (NMI, ["STOP_RECURRING · 262"]),
                        (NACHA, [])):
        paste(page, text)
        expect(page.locator(".receipt .alert b")).to_have_text(stops)
        receipt_json(page)
        tab_text(page, "Code")
    paste(page, "21")
    choice = page.locator(".matches li").filter(has_text="Braintree").filter(has_text="merchantAdviceCode")
    choice.get_by_role("button").click()
    expect(page.locator(".receipt .outcome :is(h2, h3)")).to_have_text("Payment stopped")
    context.set_offline(False)
    assert requests == [], requests
    assert not problems, problems
    context.close()


def check_pasted_text_stays_in_the_tab(browser, site):
    """No copy, address, storage or request carries pasted text, and the Code tab holds none of it."""
    context = browser.new_context(**CLIPBOARD)
    page = context.new_page()
    problems = watch(page, site)
    requests = []
    page.on("request", requests.append)
    page.goto(site)
    started(page)
    response = {**BRAINTREE, "customer": {"email": f"{MARKER.lower()}@example.com"}}
    paste(page, json.dumps(response, indent=2))
    expect(page.locator(".receipt .alert b")).to_have_text(["STOP_RECURRING · 21"])
    output = page.locator(".inspector-output")
    panel = page.locator(".receipt-panel")

    # The JSON tab copies exactly the decide() result it shows.
    show(page, "JSON")
    page.get_by_role("radio", name="Raw").check()
    shown = panel.locator("pre code").inner_text()
    panel.get_by_role("button", name="Copy decide() result").click()
    expect(panel.get_by_text("decide() result copied.", exact=True)).to_be_visible()
    copied = clipboard(page)
    assert json.loads(copied) == json.loads(shown) == decline.decide(
        {"processor": "braintree", "operation": "transaction", "response": response})
    assert MARKER.lower() not in copied.lower() and MARKER not in output.inner_text()
    # Each language's call holds only field names and codes from the result: nothing else pasted is written into the code.
    show(page, "Code")
    for language in ("JavaScript", "Python", "PHP"):
        choice = panel.get_by_role("group", name="Language").get_by_role("button", name=language)
        choice.click()
        expect(choice).to_have_attribute("aria-pressed", "true")
        panel.get_by_role("button", name=f"Copy {language}").click()
        expect(panel.get_by_text(f"{language} copied.", exact=True)).to_be_visible()
        copied = clipboard(page)
        assert copied == panel.locator("pre code").text_content(), language
        assert MARKER.lower() not in copied.lower(), copied
        assert set(response_literals(copied, language)) <= literals_of(json.loads(shown)), copied
        expect(panel.locator(".receipt-warning")).to_contain_text("Read stops as well as primaryDecision.")
    show(page, "Summary")

    # A word that is no code can go to search, which stays in the tab.
    paste(page, MARKER)
    page.get_by_role("button", name=f"Search codes and meanings for “{MARKER}”").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("combobox", name="Code or meaning")).to_have_value(MARKER)
    expect(dialog.get_by_text("No matching codes.", exact=True)).to_be_visible()
    expect(dialog.get_by_role("button", name="Copy search link")).to_be_disabled()
    dialog.get_by_role("button", name="Close search").click()
    expect(dialog).to_have_count(0)

    page.get_by_role("button", name="Clear").click()
    expect(box(page)).to_have_value("")
    expect(page.locator(".inspector-output")).to_have_text("")
    assert MARKER.lower() not in page.content().lower()
    assert page.url == site
    # The language picked last in the Code tab is kept for every page, and nothing else.
    assert page.evaluate("JSON.stringify([{...localStorage}, {...sessionStorage}, document.cookie])") == \
        '[{"decline:language":"PHP"},{},""]'
    assert context.cookies() == []
    for request in requests:
        sent = request.url + (request.post_data or "") + json.dumps(request.headers)
        assert request.url.startswith(site) and request.method == "GET", request.url
        assert MARKER.lower() not in sent.lower(), request.url
    assert not problems, problems
    context.close()


def check_search_paste_mode(browser, site):
    """Search's paste mode opens empty, copies no summary, and keeps nothing once dismissed."""
    context = browser.new_context(**CLIPBOARD)
    page = context.new_page()
    problems = watch(page, site)
    requests = []
    page.on("request", requests.append)
    page.goto(site + "docs/")
    started(page)
    # The search button shows once the shortcuts listen.
    expect(page.locator(".search-trigger[data-ready]")).to_be_visible()
    dialog = page.get_by_role("dialog")
    query = dialog.get_by_role("combobox", name="Code or meaning")

    def open_paste_mode():
        if not dialog.count():
            page.keyboard.press("/")
        dialog.get_by_role("button", name="Paste response").click()
        expect(dialog.get_by_role("heading", name="Inspect a response")).to_be_visible()
        expect(box(dialog)).to_be_focused()
        expect(box(dialog)).to_have_value("")
        expect(menu(dialog)).to_have_value("")
        expect(dialog.locator(".inspector-output")).to_have_text("")
        expect(dialog.get_by_role("group", name="Examples")).to_have_count(0)

    open_paste_mode()
    box(dialog).fill(json.dumps(BRAINTREE))
    page.evaluate("navigator.clipboard.writeText('nothing copied')")
    # In search, Ctrl+Enter copies a summary. Here it reads the response.
    box(dialog).press("ControlOrMeta+Enter")
    expect(dialog.locator(".receipt .alert b")).to_have_text(["STOP_RECURRING · 21"])
    assert clipboard(page) == "nothing copied"
    assert MARKER not in dialog.inner_text()
    expect(dialog.get_by_role("button", name="Copy summary")).to_have_count(0)
    dialog.get_by_role("button", name="Back to search").click()
    expect(query).to_be_focused()
    expect(query).to_have_value("")
    query.fill("lost_card")
    expect(dialog.locator("[role=option]").first).to_be_visible()
    dialog.get_by_role("button", name="Copy summary").click()
    expect(dialog.get_by_text("Ticket summary copied.", exact=True)).to_be_visible()
    assert MARKER not in clipboard(page)

    for dismiss in (lambda: box(dialog).press("Escape"),
                    lambda: dialog.get_by_role("button", name="Close search").click()):
        open_paste_mode()
        box(dialog).fill(MARKER)
        dismiss()
        expect(dialog).to_have_count(0)
    open_paste_mode()
    assert page.url == site + "docs/"
    assert not [request.url for request in requests if MARKER in request.url + (request.post_data or "")]
    assert not problems, problems
    context.close()


def check_shared_link_after_a_failed_load(browser, site):
    """A too long `#inspect=` link is refused. One opened while the catalog fails lists its rows after Try again."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site + "docs/#inspect=" + "9" * 2050)
    expect(page.get_by_role("dialog")).to_contain_text(
        "This example link is invalid or belongs to a different catalog version.")
    assert not problems, problems
    page.close()

    page = browser.new_page()
    problems = watch(page, site, "503")
    page.route("**/catalog.json", lambda route: route.fulfill(status=503), times=1)
    page.goto(site + "docs/" + shared_link(("processorResponseCode", "2500"), ("merchantAdviceCode", "03")))
    dialog = page.get_by_role("dialog")
    expect(dialog.locator(".inspector-status")).to_have_text(
        "The catalog could not be loaded. Check your connection and try again.")
    dialog.get_by_role("button", name="Try again").click()
    choices = dialog.locator(".matches li")
    expect(choices, "Try again should list the rows the link names").to_have_count(2)
    expect(choices.nth(0)).to_contain_text("2500")
    expect(choices.nth(1)).to_contain_text("Stop")
    expect(box(dialog)).to_have_value("")
    assert not problems, problems
    page.close()


def check_without_scripts(browser, site):
    """Without scripts nothing pasted is sent anywhere, and the page says that inspecting needs JavaScript."""
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    requests = []
    page.on("request", requests.append)
    page.goto(site)
    expect(page.get_by_role("heading", level=1)).to_be_visible()
    expect(page.get_by_role("button", name="Paste response")).to_have_count(0)
    box(page).fill(json.dumps(BRAINTREE))
    # Controls that need scripts are hidden, so nothing can try to send the box.
    expect(page.get_by_role("button", name="Inspect", exact=True)).to_be_hidden()
    page.wait_for_timeout(1000)
    assert page.url == site
    for request in requests:
        assert request.method == "GET" and request.url.startswith(site), (request.method, request.url)
        assert MARKER not in request.url + (request.post_data or ""), request.url
    # The published homepage said "Enable JavaScript to inspect another response." in a noscript line.
    page.goto(site)
    notice = page.locator(".hero, .inspector").get_by_text(re.compile("JavaScript"))
    expect(notice.first, "Without scripts the inspector should say it needs JavaScript").to_be_visible()
    context.close()


def check_early_paste(browser, site):
    """The box shows before the scripts run. Text pasted then is read when they arrive, not replaced by the example."""
    page = browser.new_page()
    problems = watch(page, site)
    held = []
    page.route("**/entry.client-*.js", held.append)
    with page.expect_request("**/entry.client-*.js"):
        page.goto(site, wait_until="commit")
    text = json.dumps(STOLEN)
    box(page).fill(text)
    held.pop().continue_()
    started(page)
    expect(box(page), "Text pasted before the scripts ran should stay").to_have_value(text)
    expect(page.locator(".receipt .outcome :is(h2, h3)")).to_have_text("Lost or stolen")
    assert not problems, problems
    page.close()


def check_no_sideways_scroll(browser, site):
    """Results fit 320, 390 and 1280 pixel wide windows in every tab, on the homepage and in search."""
    pages = []
    for width in (320, 390, 1280):
        # Each pick scrolls its result into view. Without the smooth scroll, the next pick need not wait for it.
        page = browser.new_page(viewport={"width": width, "height": 844}, reduced_motion="reduce")
        problems = watch(page, site)
        page.goto(site)
        started(page)
        assert fits(page), width
        for response in (AUTHORIZE_NET, PAYPAL, CHECKOUT, ADVICE, EVENT):
            paste(page, json.dumps(response, indent=2))
            page.locator(".receipt-cited summary").click()
            for tab in ("Summary", "JSON", "Code"):
                show(page, tab)
                assert fits(page), (width, tab, response)
            show(page, "Summary")
        # / opens search from anywhere but a text box.
        page.get_by_role("tab", name="Summary").press("/")
        dialog = page.get_by_role("dialog")
        dialog.get_by_role("button", name="Paste response").click()
        paste(dialog, json.dumps(PAYPAL))
        assert fits(page) and dialog.evaluate("node => node.scrollWidth <= node.clientWidth"), (width, "search")
        dialog.get_by_role("button", name="Close search").click()
        pages.append((width, page, problems))

    # Every field that holds a bare code, chosen from the list. The published debugger checked Authorize.net 4.
    wide = []
    for width, page, problems in pages:
        for code in ("4", "21", "2001"):
            paste(page, code)
            assert fits(page), (width, code)
            choices = page.locator(".matches li")
            for i in range(choices.count()):
                field = choices.nth(i).locator("code").inner_text()
                choices.nth(i).get_by_role("button").click()
                expect(page.locator(".receipt .ticket span")).to_have_text(field)
                settled(page)
                if not fits(page):
                    wide.append(f"{width}px: {code} in {field} makes the page "
                                f"{page.evaluate('document.documentElement.scrollWidth')}px wide")
        assert not problems, problems
        page.close()
    assert not wide, "\n".join(wide)


def check_retired_card_advice(browser, site):
    """A retired card's advice is not offered as the next step, and Sources lists it as the receipt says."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    receipt = page.locator(".receipt")
    result = expect_reading(page, "stripe error", "stripe error", STOLEN, "Lost or stolen",
                            ["RETIRE CARD · stolen_card"])
    advice = next(signal["result"] for signal in result["report"]["signals"] if signal["field"] == "error.advice_code")
    expect(receipt.locator(".next")).to_contain_text("different card")
    expect(receipt.locator(".signal").filter(has_text="confirm_card_data")).to_contain_text(
        "The issuer advice is listed in the sources.")
    # The advice's own words ask to verify the card, which a retired card must not invite.
    assert "verify their card information" in advice["processorText"]
    assert "verify their card information" not in receipt.inner_text()
    receipt.locator(".receipt-cited summary").click()
    cited = receipt.locator(".receipt-cited")
    expect(cited, "Sources should list the issuer advice the summary points to").to_contain_text(
        "v1 / error.advice_code confirm_card_data")
    for source in advice["sources"]:
        expect(cited).to_contain_text(source["quote"])
    assert not problems, problems
    page.close()


CHECKS = (check_card_responses, check_gateway_formats, check_examples, check_sources_close_for_each_example,
          check_operation_menu, check_choices_by_keyboard,
          check_partial_json, check_malformed_json, check_too_long, check_reading_while_the_catalog_loads,
          check_offline_after_first_reading, check_pasted_text_stays_in_the_tab, check_search_paste_mode,
          check_shared_link_after_a_failed_load, check_without_scripts, check_early_paste, check_no_sideways_scroll,
          check_retired_card_advice)


def main():
    # A cold page requests more assets at once than the default backlog on older Python runtimes.
    ThreadingHTTPServer.request_queue_size = 128
    failed = []
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        with sync_playwright() as driver:
            browser = launch(driver)
            for check in CHECKS:
                name = check.__name__.replace("_", " ")
                try:
                    check(browser, site)
                except Exception:
                    traceback.print_exc()
                    print(name, "failed")
                    failed.append(name)
                else:
                    print(name, "passed")
            browser.close()
        server.shutdown()
    if failed:
        sys.exit(f"{len(failed)} of {len(CHECKS)} checks failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
