"""Use the homepage and its response inspector in a browser, against the built site."""

from http.server import ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Thread
from urllib.parse import quote

from playwright.sync_api import expect, sync_playwright

ROOT = Path(__file__).resolve().parents[2]
sys.path[:0] = [str(Path(__file__).resolve().parent), str(ROOT / "clients/python")]
from browser import BASE, launch, Pages, started  # noqa: E402
import decline  # noqa: E402

STRIPE = {"error": {"type": "card_error", "code": "card_declined", "decline_code": "insufficient_funds"}}
# A redacted response as a merchant might paste it, with made-up personal details around the codes.
PERSONAL = {
    "transaction": {
        "id": "kx7d2m9q",
        "status": "processor_declined",
        "processorResponseCode": "2001",
        "processorResponseText": "Insufficient Funds",
        "merchantAdviceCode": "21",
        "customer": {"firstName": "Ada", "lastName": "Quillfeather", "email": "ada.quillfeather@example.com"},
        "creditCard": {"bin": "411111", "last4": "4242", "cardholderName": "Ada Quillfeather"},
        "billing": {"streetAddress": "1 Wharf Lane", "postalCode": "60601"},
    }
}
SECRETS = ("Quillfeather", "ada.quillfeather", "4242", "411111", "Wharf", "60601", "kx7d2m9q")


def paste(page, text):
    """Replace the inspector's text the way a paste does, then wait for the reading."""
    box = page.get_by_role("textbox", name="Response, field or code")
    box.fill(text)
    expect(page.locator(".inspector-output")).to_have_attribute("aria-busy", "false")


def receipt_json(page):
    page.get_by_role("tab", name="JSON").click()
    page.get_by_role("radio", name="Raw").check()
    result = json.loads(page.locator(".receipt-panel pre code").inner_text())
    page.get_by_role("tab", name="Summary").click()
    return result


def run_snippet(language, code, body):
    """Run a Code tab snippet against the library in this checkout, after setting `body` as a caller would."""
    text = json.dumps(body)
    with TemporaryDirectory() as scratch:
        if language == "JavaScript":
            if body is not None:
                code = code.replace("const result", f"const body = {text};\n\nconst result", 1)
            command, folder = ["node", "--input-type=module", "-e", code], ROOT
        elif language == "Python":
            if body is not None:
                code = code.replace("result = ", f"body = json.loads({json.dumps(text)})\n\nresult = ", 1)
            command, folder = [sys.executable, "-B", "-c", code], ROOT
        else:
            if body is not None:
                literal = "'" + text.replace("\\", "\\\\").replace("'", "\\'") + "'"
                code = code.replace("$result", f"$body = json_decode({literal}, true);\n\n$result", 1)
            # A Composer autoloader that loads the library from this checkout.
            Path(scratch, "vendor").mkdir()
            Path(scratch, "vendor/autoload.php").write_text(f"<?php require_once {json.dumps(str(ROOT / 'clients/php/decline.php'))};\n")
            Path(scratch, "snippet.php").write_text(code)
            command, folder = ["php", "snippet.php"], scratch
        env = {**os.environ, "PYTHONPATH": str(ROOT / "clients/python")}
        done = subprocess.run(command, cwd=folder, env=env, capture_output=True, text=True, timeout=60)
    assert done.returncode == 0, (language, done.stderr)
    return json.loads(done.stdout)


def check_code_tab_runs(browser, site):
    """Each language's snippet prints exactly what the JSON tab shows, for a response and for one field."""
    page = browser.new_page()
    page.goto(site)
    started(page)
    form = "response=3&responsetext=Stop+Recurring&response_code=262"
    # STRIPE's fields are all catalog codes, so its snippet holds them and reads no body. A form is never written out.
    for text, body, pick in ((json.dumps(STRIPE), None, False), (form, form, False), ("21", None, True)):
        paste(page, text)
        if pick:
            page.locator(".matches li").filter(has_text="Braintree").filter(
                has_text="merchantAdviceCode").get_by_role("button").click()
        shown = receipt_json(page)
        page.get_by_role("tab", name="Code").click()
        for language in ("JavaScript", "Python", "PHP"):
            page.get_by_role("group", name="Language").get_by_role("button", name=language).click()
            code = page.locator(".receipt-panel pre code").inner_text()
            assert ("body" in code) == (body is not None), code
            assert run_snippet(language, code, body) == shown, (language, text)
        page.get_by_role("tab", name="Summary").click()
    page.close()


def check_tabs_and_retry(browser, site):
    """Arrow keys move between the result tabs. A failed catalog load can be retried."""
    page = browser.new_page()
    page.goto(site)
    started(page)
    summary = page.get_by_role("tab", name="Summary")
    summary.focus()
    page.keyboard.press("ArrowRight")
    expect(page.get_by_role("tab", name="JSON")).to_be_focused()
    expect(page.get_by_role("tab", name="JSON")).to_have_attribute("aria-selected", "true")
    page.keyboard.press("ArrowLeft")
    page.keyboard.press("ArrowLeft")
    expect(page.get_by_role("tab", name="Code")).to_be_focused()
    page.close()

    page = browser.new_page()
    page.route("**/catalog.json", lambda route: route.abort())
    page.goto(site)
    started(page)
    paste(page, json.dumps(STRIPE))
    expect(page.locator(".inspector-status")).to_have_text(
        "The catalog could not be loaded. Check your connection and try again.")
    page.unroute("**/catalog.json")
    page.get_by_role("button", name="Try again").click()
    expect(page.locator(".receipt .outcome h2")).to_have_text("Insufficient funds")
    page.close()


def check_without_scripts(browser, site):
    """The first example, the comparisons and the install tabs all work before any script runs."""
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    page.goto(site)
    expect(page.get_by_role("heading", level=1)).to_have_text("Tell a hold from a decline")
    receipt = page.locator(".receipt")
    expect(receipt.get_by_role("heading", name="Insufficient funds")).to_be_visible()
    expect(receipt.locator(".alert")).to_contain_text("STOP_RECURRING · 21")
    expect(page.locator(".matched")).to_have_text("Braintree · matched processorResponseCode 2001, merchantAdviceCode 21")
    # One label per tab, read once.
    expect(page.locator("#compare .radio-tabs > label")).to_have_text(
        ["Held for review", "Recurring stop", "Lost or stolen", "Unauthorized ACH"])
    expect(page.locator("#install .radio-tabs > label")).to_have_text(["JavaScript", "Python", "PHP", "CLI", "MCP"])
    page.locator("label", has_text="Recurring stop").click()
    expect(page.locator("#compare .radio-panel:visible h3").first).to_contain_text("NMI")
    page.locator("label", has_text="Python").click()
    expect(page.locator("#install .radio-panel:visible")).to_contain_text("python -m pip install decline")
    # The keyboard moves between the tabs too.
    page.get_by_role("radio", name="Python").focus()
    page.keyboard.press("ArrowRight")
    expect(page.locator("#install .radio-panel:visible")).to_contain_text("composer require pwngh/decline")
    context.close()


def check_examples_match_the_library(browser, site):
    """Each example's JSON tab is exactly what the Python client returns for the same call."""
    page = browser.new_page()
    page.goto(site)
    started(page)
    examples = page.get_by_role("group", name="Examples").get_by_role("button")
    for i in range(examples.count()):
        examples.nth(i).click()
        operation = page.get_by_role("combobox", name="Provider and operation").input_value()
        processor, name = operation.split(" ")
        text = page.get_by_role("textbox", name="Response, field or code").input_value()
        expected = decline.decide({"processor": processor, "operation": name, "response": json.loads(text)})
        assert receipt_json(page) == expected, operation
    page.close()


def check_pasted_responses(browser, site):
    page = browser.new_page()
    page.goto(site)
    started(page)

    paste(page, json.dumps(STRIPE))
    expect(page.locator(".matched")).to_have_text(
        "Stripe · matched error.decline_code insufficient_funds, error.code card_declined, error.type card_error")
    expect(page.locator(".ticket")).to_contain_text("Detected · error")
    assert receipt_json(page) == decline.decide({"processor": "stripe", "operation": "error", "response": STRIPE})

    # Part of a response, without its braces, and a form body.
    paste(page, '"processorResponseCode": "2001"')
    expect(page.locator(".receipt .outcome h2")).to_have_text("Insufficient funds")
    form = "response=3&responsetext=Stop+Recurring&response_code=262"
    paste(page, form)
    expect(page.locator(".receipt .alert")).to_contain_text("STOP_RECURRING · 262")
    assert receipt_json(page) == decline.decide({"processor": "nmi", "operation": "payment", "response": form})

    # A bare code that several fields use lists them all. Choosing one decides that field.
    paste(page, "2001")
    expect(page.locator(".matches")).to_contain_text("2001 is a code in 3 fields")
    paste(page, "21")
    choices = page.locator(".matches li")
    expect(choices).to_have_count(9)
    choices.filter(has_text="Braintree").filter(has_text="merchantAdviceCode").get_by_role("button").click()
    expect(page.locator(".receipt .outcome h2")).to_have_text("Payment stopped")
    assert receipt_json(page) == decline.decide(
        {"processor": "braintree", "api": "node", "field": "merchantAdviceCode", "code": "21"})

    # A word that is not a code offers search instead.
    paste(page, "hello world")
    page.get_by_role("button", name="Search codes and meanings for “hello world”").click()
    expect(page.get_by_role("combobox", name="Code or meaning")).to_have_value("hello world")
    page.close()


def check_pasted_details_stay_in_the_tab(browser, site):
    """A response with personal details is read in the tab: no request, address or result carries them."""
    page = browser.new_page()
    requests = []
    page.on("request", lambda request: requests.append(request))
    page.goto(site)
    started(page)
    paste(page, json.dumps(PERSONAL, indent=2))
    expect(page.locator(".receipt .outcome h2")).to_have_text("Insufficient funds")
    output = page.locator(".inspector-output")
    for tab in ("Summary", "JSON", "Code"):
        page.get_by_role("tab", name=tab).click()
        text = output.inner_text()
        assert not [secret for secret in SECRETS if secret in text], (tab, text)
    assert page.url == site
    for request in requests:
        assert request.url.startswith(site) and request.method == "GET", request.url
        assert not [secret for secret in SECRETS if secret in request.url + (request.post_data or "")], request.url
    page.close()


def shortcuts(page):
    """Wait until the search shortcuts listen. The search button shows once they do."""
    started(page)
    expect(page.locator(".search-trigger[data-ready]")).to_be_visible()


def check_search_reads_a_pasted_response(browser, site):
    page = browser.new_page()
    page.goto(site + "docs/")
    shortcuts(page)
    page.keyboard.press("/")
    search = page.get_by_role("combobox", name="Code or meaning")
    search.focus()
    page.evaluate("""text => {
        const data = new DataTransfer();
        data.setData('text/plain', text);
        // Firefox fills the event's clipboard from dataType and data, the other engines from clipboardData.
        document.activeElement.dispatchEvent(new ClipboardEvent('paste', {clipboardData: data, dataType: 'text/plain', data: text, bubbles: true, cancelable: true}));
    }""", json.dumps(STRIPE, indent=2))
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("heading", name="Inspect a response")).to_be_visible()
    expect(dialog.locator(".receipt .outcome h3")).to_have_text("Insufficient funds")
    dialog.get_by_role("button", name="Back to search").click()
    expect(dialog.get_by_role("heading", name="Search codes")).to_be_visible()
    page.close()

    # Old search links opened the homepage.
    page = browser.new_page()
    page.goto(site + "?q=insufficient")
    expect(page.get_by_role("combobox", name="Code or meaning")).to_have_value("insufficient")
    expect(page.get_by_role("dialog")).to_contain_text("Insufficient funds")
    page.close()


def check_search_loads_the_inspector_when_needed(browser, site):
    """Search loads the inspector only to read a response, and loads it again after a failure."""
    page = browser.new_page()
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    failed = []

    def fail_once(route):
        if failed:
            route.continue_()
        else:
            failed.append(route.request.url)
            route.abort()

    page.route("**/assets/inspector-*.css", fail_once)
    page.goto(site + "docs/")
    shortcuts(page)
    page.keyboard.press("/")
    dialog = page.get_by_role("dialog")
    expect(dialog.get_by_role("combobox", name="Code or meaning")).to_be_focused()
    # Key by key, as a person types: in WebKit, a fill this soon after the dialog opens can be lost.
    dialog.get_by_role("combobox", name="Code or meaning").press_sequentially("insufficient")
    expect(dialog.locator("[role=option]").first).to_be_visible()
    assert not [url for url in requests if "/assets/inspector-" in url or url.endswith("catalog.json")], requests

    dialog.get_by_role("button", name="Paste response").click()
    status = dialog.locator(".search-count")
    expect(status).to_have_text("The inspector could not be loaded.")
    retry = dialog.get_by_role("button", name="Try again")
    retry.click()
    box = dialog.get_by_role("textbox", name="Response, field or code")
    expect(box).to_be_focused()
    assert len(failed) == 1, failed
    assert len([url for url in requests if re.search(r"/assets/inspector-[^/]*\.css$", url)]) == 2, requests
    # The styles came with it.
    expect(dialog.locator(".inspector-form")).to_have_css("display", "grid")
    box.fill(json.dumps(STRIPE))
    expect(dialog.locator(".receipt .outcome h3")).to_have_text("Insufficient funds")
    page.close()


def check_shared_link(browser, site):
    """An `#inspect=` link from the old site lists the catalog rows it names."""
    catalog = json.loads((Path(__file__).resolve().parents[1] / "build/client/catalog.json").read_text())

    def values(entries):
        """Object.values order: keys that are array indexes, ascending, then the rest as written."""
        index = [key for key in entries if re.fullmatch(r"0|[1-9][0-9]*", key) and int(key) < 2**32 - 1]
        return [entries[key] for key in sorted(index, key=int)] + [v for k, v in entries.items() if k not in index]

    rows = [row for scope in values(catalog["entriesByScope"]) for row in [*values(scope["exact"]), *scope["ranges"]]]

    def position(field, code):
        return next(i for i, row in enumerate(rows) if row["processor"] == "braintree" and row["field"] == field
                    and row["code"] == code)

    items = [[position("processorResponseCode", "2001"), None, None], [position("merchantAdviceCode", "21"), None, None]]
    link = "#inspect=" + quote(json.dumps([1, catalog["dataVersion"], items], separators=(",", ":")), safe="")
    # The old site shared these links on its homepage.
    page = browser.new_page()
    page.goto(site + link)
    dialog = page.get_by_role("dialog")
    expect(dialog.locator(".matches")).to_contain_text("Partial shared example. Catalog references only.")
    expect(dialog.locator(".matches li")).to_have_count(2)
    expect(dialog.locator(".matches li").nth(1)).to_contain_text("Stop recurring")
    page.close()

    page = browser.new_page()
    page.goto(site + "reference/" + link.replace(catalog["dataVersion"], "0.1.0"))
    expect(page.get_by_role("dialog")).to_contain_text("This example link is invalid or belongs to a different catalog version.")
    page.close()


def main():
    ThreadingHTTPServer.request_queue_size = 128
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        with sync_playwright() as driver:
            browser = launch(driver)
            for check in (check_without_scripts, check_examples_match_the_library, check_pasted_responses,
                          check_code_tab_runs, check_tabs_and_retry, check_pasted_details_stay_in_the_tab,
                          check_search_reads_a_pasted_response, check_search_loads_the_inspector_when_needed,
                          check_shared_link):
                check(browser, site)
                print(check.__name__.replace("_", " "), "passed")
            browser.close()
        server.shutdown()


if __name__ == "__main__":
    main()
