"""Inspector cases the homepage review found, in a browser against the built site."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sys
from threading import Thread
from urllib.parse import urlencode

from playwright.sync_api import expect, sync_playwright

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from browser import BASE, CLIPBOARD, launch, Pages, started  # noqa: E402

STRIPE = json.dumps({"error": {"type": "card_error", "code": "card_declined", "decline_code": "insufficient_funds"}})
BOX = "Response, field or code"


def loaded(page, name):
    """Wait until the page has fetched a file. The page's policy rules out wait_for_function."""
    for _ in range(500):
        if page.evaluate(f"performance.getEntriesByType('resource').some((entry) => entry.name.includes({json.dumps(name)}))"):
            return
        page.wait_for_timeout(20)
    raise AssertionError(f"{name} did not load")


def check_offline_after_warm_up(browser, site):
    """Once the page has loaded what reading needs, a paste is read without the network."""
    context = browser.new_context()
    page = context.new_page()
    page.goto(site)
    started(page)
    box = page.get_by_role("textbox", name=BOX)
    box.focus()
    loaded(page, "catalog.json")
    page.wait_for_timeout(500)
    context.set_offline(True)
    box.fill("2001")
    expect(page.locator(".matches li")).to_have_count(3)
    assert page.url == site, page.url
    context.close()


def check_early_input(browser, site):
    """Text pasted before the page's scripts run is read once they do, and Inspect cannot try to send it."""
    page = browser.new_page()
    errors = []
    page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
    held = []
    page.route("**/assets/entry.client-*.js", lambda route: held.append(route))
    page.goto(site, wait_until="commit")
    box = page.get_by_role("textbox", name=BOX)
    box.fill(STRIPE)
    page.get_by_role("button", name="Inspect", exact=True).click()
    while not held:
        page.wait_for_timeout(20)
    for route in held:
        route.continue_()
    started(page)
    expect(page.locator(".receipt .ticket strong")).to_have_text("Stripe")
    expect(box).to_have_value(STRIPE)
    assert not errors, errors
    page.close()


def check_examples_drop_pending_reads(browser, site):
    """An example chosen while a typed code waits for the catalog replaces it, and the wait's result is dropped."""
    page = browser.new_page()
    held = []
    page.route("**/catalog.json", lambda route: held.append(route))
    page.goto(site)
    started(page)
    page.get_by_role("textbox", name=BOX).fill("21")
    page.wait_for_timeout(600)
    page.get_by_role("group", name="Examples").get_by_role("button", name="Authorize.net").click()
    while not held:
        page.wait_for_timeout(20)
    for route in held:
        route.continue_()
    page.wait_for_timeout(1000)
    expect(page.locator(".matches")).to_have_count(0)
    expect(page.locator(".receipt .ticket strong")).to_have_text("Authorize.net")
    expect(page.locator(".inspector-status")).to_have_text("Example: Held for review")
    page.close()


def check_late_file_never_replaces(browser, site):
    """A file that is slow to read is dropped once something newer is in the box, and the last file opened wins."""
    page = browser.new_page()
    page.goto(site)
    started(page)
    page.evaluate("""() => {
        const text = Blob.prototype.text;
        Blob.prototype.text = async function () {
            await new Promise((done) => setTimeout(done, this.size > 60 ? 600 : 0));
            return text.call(this);
        };
    }""")
    box = page.get_by_role("textbox", name=BOX)
    lost = json.dumps({"error": {"decline_code": "lost_card"}})
    slow = {"name": "slow.json", "mimeType": "application/json", "buffer": STRIPE.encode()}
    fast = {"name": "fast.json", "mimeType": "application/json", "buffer": lost.encode()}
    assert len(STRIPE) > 60 >= len(lost)
    picker = page.locator(".inspector input[type=file]")
    for newer in (lambda: box.fill(lost), lambda: picker.set_input_files(fast)):
        picker.set_input_files(slow)
        newer()
        expect(page.locator(".receipt .outcome")).to_contain_text("Lost or stolen")
        page.wait_for_timeout(800)
        expect(box).to_have_value(lost)
        page.get_by_role("button", name="Clear").click()
    # On its own, the slow file is read.
    picker.set_input_files(slow)
    expect(box).to_have_value(STRIPE)
    page.close()


def check_copy_notice_in_view(browser, site):
    """The receipt's copy notice shows in the window, not at the bottom of the receipt."""
    context = browser.new_context(viewport={"width": 1280, "height": 900}, **CLIPBOARD)
    page = context.new_page()
    page.goto(site)
    started(page)
    page.get_by_role("tab", name="JSON").click()
    page.get_by_role("button", name="Copy decide() result").click()
    notice = page.locator(".receipt .copy-notice")
    expect(notice).to_have_text("decide() result copied.")
    place = notice.bounding_box()
    assert place and 0 <= place["y"] and place["y"] + place["height"] <= 900, place
    context.close()


def check_long_scope_fits(browser, site):
    """A field picked for a bare code names its long scope on the receipt without widening the page."""
    page = browser.new_page(viewport={"width": 390, "height": 844})
    page.goto(site)
    started(page)
    page.get_by_role("textbox", name=BOX).fill("4")
    page.locator(".matches button", has_text="transactionResponse.responseCode").click()
    expect(page.locator(".receipt .ticket strong")).to_have_text("Authorize.net")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    page.close()


def check_old_homepage_addresses(browser, site):
    """The old site's index.html address and its comparison links still lead to their pages."""
    page = browser.new_page()
    page.goto(site + "index.html")
    started(page)
    expect(page.get_by_role("heading", level=1)).to_have_text("Tell a hold from a decline")
    assert page.url == site, page.url
    page.goto(site + "index.html?q=2001")
    started(page)
    expect(page.get_by_role("dialog").get_by_role("combobox")).to_have_value("2001")
    ids = ["code:authorize.net:json:transactionResponse.responseCode:4", "code:paypal:payflow-gateway:RESULT:126"]
    query = urlencode([("compare", row) for row in ids])
    page.goto(f"{site}index.html?{query}")
    page.wait_for_url(f"{site}compare/?{query}")
    expect(page.locator("thead th")).to_have_text(["Code", "Authorize.net 4", "PayPal 126"])
    page.close()


def main():
    ThreadingHTTPServer.request_queue_size = 128
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        failed = []
        with sync_playwright() as driver:
            browser = launch(driver)
            for check in (check_offline_after_warm_up, check_early_input, check_examples_drop_pending_reads,
                          check_late_file_never_replaces, check_copy_notice_in_view, check_long_scope_fits, check_old_homepage_addresses):
                try:
                    check(browser, site)
                    print(check.__name__.replace("_", " "), "passed")
                except Exception as error:  # noqa: BLE001
                    failed.append(check.__name__)
                    print(check.__name__.replace("_", " "), "FAILED:", (str(error) or repr(error)).splitlines()[0])
            browser.close()
        server.shutdown()
    if failed:
        raise SystemExit(f"{len(failed)} failed: {', '.join(failed)}")


if __name__ == "__main__":
    main()
