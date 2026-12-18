"""The old site's addresses in a browser: each leads to its page, with the query and fragment it had."""

from http.server import ThreadingHTTPServer
from pathlib import Path
import re
import sys
from threading import Thread
from urllib.parse import quote, urlencode

from playwright.sync_api import expect, sync_playwright

# A runner such as runpy leaves the script's own folder off the path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import ABORTED, BASE, launch, Pages, problem, started  # noqa: E402

BRAINTREE_ROW = "code:braintree:node:merchantAdviceCode:21"
# A pair the old homepage compared: held for review at Authorize.net and PayPal.
HELD = ("code:authorize.net:json:transactionResponse.responseCode:4", "code:paypal:payflow-gateway:RESULT:126")
INVALID = "This comparison link needs two or three distinct catalog rows. Search for codes to compare."


def watch(page):
    """Collect what goes wrong on a page: errors, warnings and requests that fail, other than those cut short by
    leaving the page."""
    problems = []
    page.on("console", lambda message: problems.append(message.text) if problem(message) else None)
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("requestfailed", lambda request: None if request.failure in ABORTED
            else problems.append(f"{request.url} {request.failure}"))
    return problems


def check_old_pages(browser, site):
    """An old page address forwards to the page's new one, and keeps the query and fragment."""
    page = browser.new_page()
    problems = watch(page)
    for old, new in (
        ("usage.html?from=readme#mcp", "docs/?from=readme#mcp"),
        ("usage.html#offline-decide", "docs/#offline-decide"),
        # These sections moved to the install page.
        ("usage.html#container", "install/#container"),
        ("usage.html?from=readme#http-pins", "install/?from=readme#http-pins"),
        ("usage.html#local-api", "install/#local-api"),
        ("reference.html#outputs", "reference/#outputs"),
        (f"providers/braintree.html#{BRAINTREE_ROW}", f"providers/braintree/#{BRAINTREE_ROW}"),
        ("categories/fraud-suspected.html", "categories/fraud-suspected/"),
        ("docs/index.html#mcp", "docs/#mcp"),
    ):
        page.goto(site + old)
        expect(page).to_have_url(site + new)
        started(page)
        # A row is the target once its page has loaded.
        page.wait_for_load_state()
        if "#" in new:
            expect(page.locator(":target")).to_have_attribute("id", new.partition("#")[2])
    assert not problems, problems
    page.close()

    # A visitor who picked PHP lands at a forwarded section, and it stays in view once every set switches to PHP.
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    context.add_init_script("localStorage.setItem('decline:language', 'PHP')")
    page = context.new_page()
    problems = watch(page)
    page.goto(site + "usage.html#inspect-detect")
    expect(page).to_have_url(site + "docs/#inspect-detect")
    started(page)
    expect(page.locator("#inspect-detect .language-tabs > input:checked + label")).to_have_text("PHP")
    page.wait_for_load_state()
    expect(page.get_by_role("heading", name="Detect the operation and inspect")).to_be_in_viewport()
    assert not problems, problems
    context.close()


def check_old_homepage_address(browser, site):
    """The old homepage address shows the homepage, and its search and inspection links still open."""
    page = browser.new_page()
    problems = watch(page)
    page.goto(site + "index.html")
    expect(page).to_have_url(site)
    started(page)
    expect(page.get_by_role("heading", level=1)).to_have_text("Tell a hold from a decline")

    page.goto(site + "index.html?q=insufficient")
    expect(page).to_have_url(site + "?q=insufficient")
    expect(page.get_by_role("combobox", name="Code or meaning")).to_have_value("insufficient")

    page.goto(site + "index.html#inspect=" + quote('[1,"0.1.0",[]]', safe=""))
    expect(page.get_by_role("dialog")).to_contain_text(
        "This example link is invalid or belongs to a different catalog version.")
    assert not problems, problems
    page.close()


def check_comparison_links(browser, site):
    """A comparison the old site shared from any page opens on the comparison page, and so does a link that names
    its codes as a, b and c. The address it settles on replaces the one followed."""
    page = browser.new_page()
    problems = watch(page)
    page.goto(site + "docs/")
    # The old site built these links with URLSearchParams, and the site still writes them so.
    pair, three = (page.evaluate("ids => new URLSearchParams(ids.map(id => ['compare', id])).toString()", ids)
                   for ids in (list(HELD), [*HELD, BRAINTREE_ROW]))
    columns = ["Code", "Authorize.net 4", "PayPal 126"]
    for old, new, headings in (
        ("index.html?" + pair, "compare/?" + pair, columns),
        ("?" + pair, "compare/?" + pair, columns),
        ("usage.html?" + pair, "compare/?" + pair, columns),
        ("index.html?" + three, "compare/?" + three, [*columns, "Braintree 21"]),
        # An old provider page forwards to its new address, which forwards to the comparison.
        (f"providers/stripe.html?{pair}#x", f"compare/?{pair}#x", columns),
        # Named as a, b and c, the codes are compared in that order.
        ("compare/?" + urlencode({"a": HELD[0], "b": HELD[1]}), "compare/?" + pair, columns),
        ("compare?" + urlencode({"c": BRAINTREE_ROW, "b": HELD[1], "a": HELD[0]}) + "#x", f"compare/?{three}#x",
         [*columns, "Braintree 21"]),
        ("compare/index.html?" + urlencode({"b": HELD[1], "a": HELD[0]}), "compare/?" + pair, columns),
    ):
        before = page.evaluate("history.length")
        page.goto(site + old)
        expect(page).to_have_url(site + new)
        expect(page.locator("thead th")).to_have_text(headings)
        assert page.evaluate("history.length") == before + 1, old

    # A link that names codes both ways stays as it is, and the page says it cannot compare them.
    mixed = "compare/?" + urlencode([("a", BRAINTREE_ROW), ("compare", HELD[0]), ("compare", HELD[1])])
    page.goto(site + mixed)
    started(page)
    expect(page.locator("main").get_by_role("status")).to_have_text(INVALID)
    expect(page).to_have_url(site + mixed)
    expect(page.locator("table")).to_have_count(0)
    assert not problems, problems
    page.close()


def check_without_scripts(browser, site):
    """Without scripts, an old address still reaches its page. Only the fragment is lost."""
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    page.goto(site + "usage.html#mcp")
    expect(page).to_have_url(site + "docs/")
    expect(page.get_by_role("heading", level=1)).to_have_text("API & Client Usage")
    context.close()


def check_missing_page(browser, site):
    """A missing address gets a page that runs no scripts, loads its styles at any depth and leads on."""
    page = browser.new_page(viewport={"width": 320, "height": 700})
    requests = []
    page.on("request", lambda request: requests.append(request.url))
    failed = []
    page.on("response", lambda response: failed.append(response.url) if response.status >= 400 else None)
    response = page.goto(site + "providers/retired/old/")
    assert response.status == 404
    expect(page.get_by_role("heading", level=1)).to_have_text("Page not found")
    expect(page).to_have_title("Page not found · Decline")
    page.wait_for_load_state()
    assert [url for url in requests if url.endswith(".js")] == [], requests
    assert failed == [site + "providers/retired/old/"], failed
    expect(page.locator("body")).to_have_css("margin", "0px")
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")
    # The menu is a native popover, so it opens without scripts.
    page.get_by_role("button", name=re.compile("^Menu")).click()
    page.get_by_role("navigation").get_by_role("link", name="Braintree").click()
    expect(page).to_have_url(site + "providers/braintree/")
    started(page)
    page.go_back()
    page.get_by_role("main").get_by_role("link", name="API Reference").click()
    expect(page).to_have_url(site + "reference/")
    page.close()


def main():
    ThreadingHTTPServer.request_queue_size = 128
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        with sync_playwright() as driver:
            browser = launch(driver)
            for check in (check_old_pages, check_old_homepage_address, check_comparison_links,
                          check_without_scripts, check_missing_page):
                check(browser, site)
                print(check.__name__.replace("_", " "), "passed")
            browser.close()
        server.shutdown()


if __name__ == "__main__":
    main()
