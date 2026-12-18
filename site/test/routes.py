"""Every address the site has published, in a browser: the old site's pages, the links in the repository's documents
and comparisons shared from any old page each reach a page that exists, at the anchor they name."""

import json
from http.server import ThreadingHTTPServer
from pathlib import Path
import re
import subprocess
import sys
from threading import Thread
from urllib.parse import urlencode, urlsplit
from xml.etree import ElementTree

from playwright.sync_api import expect, sync_playwright

# A runner such as runpy leaves the script's own folder off the path.
sys.path.insert(0, str(Path(__file__).resolve().parent))
from browser import BASE, BUILD, launch, Pages, problem, started  # noqa: E402

ROOT = Path(__file__).resolve().parents[2]
LIVE = "https://pwngh.github.io/decline/"
# A pair the old homepage compared: held for review at Authorize.net and PayPal.
HELD = ("code:authorize.net:json:transactionResponse.responseCode:4", "code:paypal:payflow-gateway:RESULT:126")
# Files that are the old site itself, or code that builds and tests the site, rather than documents people follow.
NOT_DOCUMENTS = re.compile(r"^(docs/.*\.(html|js|mjs|css|xml)|site/|scripts/|test/)")


def old_addresses():
    """The pages the old site listed in its sitemap."""
    sitemap = ElementTree.parse(ROOT / "docs/sitemap.xml")
    return [loc.text.removeprefix(LIVE) for loc in sitemap.iter("{http://www.sitemaps.org/schemas/sitemap/0.9}loc")]


def document_links():
    """Every link to the site in a file the repository tracks, other than the old site and the site's own code."""
    files = subprocess.run(["git", "ls-files"], cwd=ROOT, capture_output=True, text=True, check=True).stdout.split()
    links = {}
    for name in files:
        if NOT_DOCUMENTS.match(name) or not (ROOT / name).is_file():
            continue
        text = (ROOT / name).read_text(errors="ignore")
        for link in re.findall(r"https://pwngh\.github\.io/decline/[^\s)\"'<>`\]]*", text):
            link = link.rstrip(".,;:")
            # A template that a script fills in is not an address.
            if "{" not in link:
                links.setdefault(link.removeprefix(LIVE), name)
    return links


def landing(address):
    """Where an address ends up: an old page's stub forwards to the page's new address, or to the page a moved section
    is now on, with the query and the fragment it had."""
    parts = urlsplit(address)
    path = parts.path
    file = BUILD / (path + "index.html" if path == "" or path.endswith("/") else path)
    if not file.is_file():
        raise AssertionError(f"{address}: the build has no {file.relative_to(BUILD)}")
    stub = re.search(r'<script src="[^"]*forward\.js" data-to="([^"]*)" data-anchors="([^"]*)"', file.read_text())
    if stub:
        moved = json.loads(stub.group(2).replace("&quot;", '"').replace("&amp;", "&"))
        path = moved.get(parts.fragment, stub.group(1)).removeprefix(BASE)
    return path + (f"?{parts.query}" if parts.query else "") + (f"#{parts.fragment}" if parts.fragment else "")


def watch(page):
    """Collect what goes wrong: console errors and warnings, errors on the page and any answer that is not found."""
    problems = []
    page.on("console", lambda message: problems.append(message.text) if problem(message) else None)
    page.on("pageerror", lambda error: problems.append(str(error)))
    page.on("response", lambda response: problems.append(f"{response.status} {response.url}")
            if response.status >= 400 else None)
    return problems


def arrive(page, site, address):
    """Open an address and wait on the page it ends up at, with its fragment as the target."""
    page.goto(site + address)
    expect(page).to_have_url(site + landing(address))
    started(page)
    page.wait_for_load_state()
    fragment = urlsplit(address).fragment
    if fragment:
        expect(page.locator(":target")).to_have_attribute("id", fragment)


def check_old_pages(browser, site):
    """Each page the old site listed reaches its new address. The old sitemap lists 24 provider pages."""
    addresses = old_addresses()
    assert len([address for address in addresses if address.startswith("providers/")]) == 24, addresses
    page = browser.new_page()
    problems = watch(page)
    for address in addresses:
        arrive(page, site, address)
        assert not problems, (address, problems)
    page.close()


def check_document_links(browser, site):
    """Each link to the site in the README, the guides, llms.txt, the examples and the package files reaches a page
    or file that exists, and a page at the section its fragment names, such as the README's MCP section."""
    links = document_links()
    assert "usage.html#mcp" in links, links
    page = browser.new_page()
    problems = watch(page)
    for address, source in sorted(links.items()):
        if re.search(r"\.(png|json|txt|xml)$", urlsplit(address).path):
            response = page.request.get(site + address)
            assert response.ok, (source, address, response.status)
            continue
        arrive(page, site, address)
        assert not problems, (source, address, problems)
    page.close()


def check_old_comparisons(browser, site):
    """A comparison shared from any page of the old site opens on the comparison page with its codes."""
    pair = urlencode([("compare", code) for code in HELD])
    page = browser.new_page()
    problems = watch(page)
    for address in old_addresses():
        page.goto(f"{site}{address}?{pair}")
        expect(page).to_have_url(f"{site}compare/?{pair}")
        expect(page.locator("thead th")).to_have_text(["Code", "Authorize.net 4", "PayPal 126"])
        assert not problems, (address, problems)
    page.close()


def main():
    ThreadingHTTPServer.request_queue_size = 128
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        failed = []
        with sync_playwright() as driver:
            browser = launch(driver)
            for check in (check_old_pages, check_document_links, check_old_comparisons):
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
