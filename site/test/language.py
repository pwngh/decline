"""One language choice for every code sample, kept in this browser only after a visitor picks, against the built site."""

from http.server import ThreadingHTTPServer
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from browser import BASE, launch, Pages, started  # noqa: E402

KEPT = "JSON.stringify([{...localStorage}, {...sessionStorage}, document.cookie])"
EMPTY = '[{},{},""]'


def kept(choice):
    """What storage holds once a visitor has picked a language, and nothing else."""
    return '[{"decline:language":"%s"},{},""]' % choice


def install_tab(page):
    """The language the homepage's install tabs show."""
    return page.locator("#install .radio-tabs > input:checked + label")


def pressed(page):
    """The language the receipt's Code tab shows."""
    return page.locator(".receipt-languages [aria-pressed=true]")


def code_tab(page):
    page.locator(".receipt").get_by_role("tab", name="Code").click()


def check_nothing_kept_until_a_pick(browser, site):
    """A first visit shows JavaScript and keeps nothing. A pick is kept under one key and opens the next visit.
    Without scripts each set switches on its own, and nothing is kept."""
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    page.goto(site)
    expect(install_tab(page)).to_have_text("JavaScript")
    page.locator("#install label", has_text="PHP").click()
    expect(page.locator("#install .radio-panel:visible")).to_contain_text("composer require pwngh/decline")
    state = context.storage_state()
    assert state["cookies"] == [] and all(not origin["localStorage"] for origin in state["origins"]), state
    context.close()

    context = browser.new_context()
    page = context.new_page()
    page.goto(site)
    started(page)
    expect(install_tab(page)).to_have_text("JavaScript")
    code_tab(page)
    expect(pressed(page)).to_have_text("JavaScript")
    # Opening tabs and the receipt's Summary, JSON and Code views is no pick.
    page.locator("#compare label", has_text="Recurring stop").click()
    page.locator(".receipt").get_by_role("tab", name="JSON").click()
    assert page.evaluate(KEPT) == EMPTY
    assert context.cookies() == []

    page.locator("#install label", has_text="Python").click()
    expect(install_tab(page)).to_have_text("Python")
    assert page.evaluate(KEPT) == kept("Python")
    code_tab(page)
    expect(pressed(page)).to_have_text("Python")

    page.reload()
    started(page)
    expect(install_tab(page)).to_have_text("Python")
    expect(page.locator("#install .radio-panel:visible")).to_contain_text("python -m pip install decline")
    code_tab(page)
    expect(pressed(page)).to_have_text("Python")
    assert page.evaluate(KEPT) == kept("Python")
    context.close()


def check_receipt_and_tabs_share_the_choice(browser, site):
    """The receipt's language buttons pick for the whole site. The homepage's CLI and MCP are its install tabs' own:
    shown there and never kept, while the receipt keeps the language picked last. A choice the receipt lacks, kept on
    another page, leaves it on JavaScript."""
    context = browser.new_context()
    page = context.new_page()
    page.goto(site)
    started(page)
    code_tab(page)
    page.locator(".receipt-languages").get_by_role("button", name="PHP").click()
    expect(pressed(page)).to_have_text("PHP")
    expect(install_tab(page)).to_have_text("PHP")
    assert page.evaluate(KEPT) == kept("PHP")

    # The command line is a choice the install tabs offer and the receipt does not.
    page.locator("#install label", has_text="CLI").click()
    expect(install_tab(page)).to_have_text("CLI")
    expect(pressed(page)).to_have_text("PHP")
    assert page.evaluate(KEPT) == kept("PHP")
    page.reload()
    started(page)
    expect(install_tab(page)).to_have_text("PHP")

    # The API Reference's example calls keep a pick of the command line, which the install tabs then show.
    page.goto(site + "reference/")
    started(page)
    page.locator(".language-tabs:has(> input[name$='-call'][value=CLI]) > label:visible", has_text="CLI").first.click()
    assert page.evaluate(KEPT) == kept("CLI")
    page.goto(site)
    started(page)
    expect(install_tab(page)).to_have_text("CLI")
    code_tab(page)
    expect(pressed(page)).to_have_text("JavaScript")
    assert page.evaluate(KEPT) == kept("CLI")
    context.close()


def check_other_tabs_follow(browser, site):
    """A pick in one tab switches the samples in another tab of the same browser. CLI and MCP on the homepage are no
    pick, so the other tab stays."""
    context = browser.new_context()
    first, second = context.new_page(), context.new_page()
    for page in (first, second):
        page.goto(site)
        started(page)
    first.bring_to_front()
    first.locator("#install label", has_text="Python").click()
    expect(install_tab(second)).to_have_text("Python")
    first.locator("#install label", has_text="MCP").click()
    expect(install_tab(first)).to_have_text("MCP")
    expect(install_tab(second)).to_have_text("Python")
    first.locator("#install label", has_text="PHP").click()
    expect(install_tab(second)).to_have_text("PHP")
    code_tab(second)
    expect(pressed(second)).to_have_text("PHP")
    context.close()


def check_pick_before_scripts_load(browser, site):
    """A tab picked while the scripts are still loading stays picked, and counts as a pick once they arrive."""
    context = browser.new_context()
    page = context.new_page()
    held = []
    page.route("**/entry.client-*.js", held.append)
    with page.expect_request("**/entry.client-*.js"):
        page.goto(site, wait_until="commit")
    page.locator("#install label", has_text="Python").click()
    expect(install_tab(page)).to_have_text("Python")
    held.pop().continue_()
    started(page)
    expect(install_tab(page)).to_have_text("Python")
    expect(page.locator("#install .radio-panel:visible")).to_contain_text("python -m pip install decline")
    code_tab(page)
    expect(pressed(page)).to_have_text("Python")
    assert page.evaluate(KEPT) == kept("Python")
    context.close()


def shown(page, kind):
    """The language each set of a kind shows on the API Reference: its signatures, or its example calls."""
    return page.locator(f".language-tabs:has(> input[name$='-{kind}']) > input:checked + label")


def check_reference_follows_the_choice(browser, site):
    """On the API Reference, one pick switches every signature and every example call that offers the language. A
    set without it stays on its first language, and the menu of example cases is no pick."""
    context = browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    page.goto(site + "reference/")
    started(page)
    signatures, calls = shown(page, "signatures"), shown(page, "call")
    expect(signatures).to_have_count(8)
    expect(signatures).to_have_text(["JavaScript"] * 8)
    expect(calls).to_have_count(18)
    expect(calls).to_have_text(["JavaScript"] * 18)
    cases = page.get_by_role("group", name="decide() examples")
    cases.locator("label", has_text="Unresolved with stop").click()
    assert page.evaluate(KEPT) == EMPTY

    page.get_by_role("group", name="Language").filter(has=page.locator("input[name=decide-signatures]")).locator(
        "label", has_text="Python").click()
    expect(signatures).to_have_text(["Python"] * 8)
    expect(calls).to_have_text(["Python"] * 18)
    assert page.evaluate(KEPT) == kept("Python")
    expect(page.locator("#decide-signatures-panel-1")).to_be_visible()
    expect(page.locator("#decide-signatures-panel-1")).to_contain_text("expected_catalog_sha256=")

    # HTTP is a language of the example calls only: the signatures keep their first, and the choice stays HTTP.
    cases.locator(".radio-panel:visible .language-tabs label", has_text="HTTP").click()
    expect(signatures).to_have_text(["JavaScript"] * 8)
    offered = page.locator(".language-tabs:has(> input[name$='-call'][value=HTTP])")
    expect(offered.locator("> input:checked + label")).to_have_text(["HTTP"] * offered.count())
    assert page.evaluate(KEPT) == kept("HTTP")
    processors = page.locator(".language-tabs:has(> input[name=processors-example-call]) > input:checked + label")
    expect(processors).to_have_text("JavaScript")
    page.reload()
    started(page)
    expect(offered.locator("> input:checked + label")).to_have_text(["HTTP"] * offered.count())
    expect(cases.locator(".radio-panel:visible .route")).to_have_text("POST /v1/decide")
    context.close()


def check_install_follows_the_choice(browser, site):
    """The install page's packages follow the one choice: a pick there switches the docs page's sets, and a choice
    made elsewhere opens the page on it. Without scripts the set switches on its own, and nothing is kept."""
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    page.goto(site + "install/")
    packages = page.locator("#packages .language-tabs")
    expect(packages.locator("> input:checked + label")).to_have_text("JavaScript")
    packages.locator("label", has_text="PHP").click()
    expect(packages.locator(".radio-panel:visible")).to_contain_text("composer require pwngh/decline")
    state = context.storage_state()
    assert state["cookies"] == [] and all(not origin["localStorage"] for origin in state["origins"]), state
    context.close()

    context = browser.new_context()
    page = context.new_page()
    page.goto(site + "install/")
    started(page)
    packages = page.locator("#packages .language-tabs")
    expect(packages.locator("> input:checked + label")).to_have_text("JavaScript")
    expect(packages.locator(".radio-panel:visible")).to_contain_text("npm install @pwngh/decline")
    assert page.evaluate(KEPT) == EMPTY
    packages.locator("label", has_text="Python").click()
    expect(packages.locator(".radio-panel:visible")).to_contain_text("python -m pip install decline")
    assert page.evaluate(KEPT) == kept("Python")
    page.goto(site + "docs/")
    started(page)
    expect(page.locator(".language-tabs:has(> input[name$='-language']) > input:checked + label")).to_have_text(
        ["Python"] * len(DOCS_SETS))
    context.close()

    context = browser.new_context()
    context.add_init_script("localStorage.setItem('decline:language', 'PHP')")
    page = context.new_page()
    page.goto(site + "install/")
    started(page)
    packages = page.locator("#packages .language-tabs")
    expect(packages.locator("> input:checked + label")).to_have_text("PHP")
    expect(packages.locator(".radio-panel:visible")).to_contain_text("composer require pwngh/decline")
    context.close()


DOCS_SETS = ["response-decision", "offline-decide", "hold", "inspect-batch", "inspect-detect", "stripe-exceptions"]


def check_docs_follow_the_choice(browser, site):
    """On the docs page, one pick switches its six sets of code samples and decide()'s example calls, and the next
    visit opens on it. A choice the sets lack leaves them on JavaScript. Without scripts each set switches on its
    own, and nothing is kept."""
    context = browser.new_context(java_script_enabled=False)
    page = context.new_page()
    page.goto(site + "docs/")
    sets = page.locator(".language-tabs:has(> input[name$='-language']) > input:checked + label")
    expect(sets).to_have_text(["JavaScript"] * len(DOCS_SETS))
    page.locator("#inspect-batch .language-tabs label", has_text="PHP").click()
    expect(sets).to_have_text(["JavaScript", "JavaScript", "JavaScript", "PHP", "JavaScript", "JavaScript"])
    expect(page.locator("#inspect-batch .radio-panel:visible")).to_contain_text("<?php")
    state = context.storage_state()
    assert state["cookies"] == [] and all(not origin["localStorage"] for origin in state["origins"]), state
    context.close()

    context = browser.new_context(viewport={"width": 1280, "height": 900})
    page = context.new_page()
    page.goto(site + "docs/")
    started(page)
    sets = page.locator(".language-tabs:has(> input[name$='-language']) > input:checked + label")
    calls = shown(page, "call")
    names = page.locator(".language-tabs > input[name$='-language']:first-child").evaluate_all(
        "inputs => inputs.map((input) => input.name)")
    assert names == [f"{name}-language" for name in DOCS_SETS], names
    expect(sets).to_have_text(["JavaScript"] * len(DOCS_SETS))
    expect(calls).to_have_count(5)
    expect(calls).to_have_text(["JavaScript"] * 5)
    cases = page.get_by_role("group", name="decide() examples")
    cases.locator("label", has_text="Single field matched").click()
    assert page.evaluate(KEPT) == EMPTY

    page.locator("#offline-decide ~ .language-tabs").first.locator("label", has_text="Python").click()
    expect(sets).to_have_text(["Python"] * len(DOCS_SETS))
    expect(calls).to_have_text(["Python"] * 5)
    assert page.evaluate(KEPT) == kept("Python")
    expect(page.locator("#inspect-detect .radio-panel:visible")).to_contain_text("detect_and_inspect(response)")
    page.reload()
    started(page)
    expect(sets).to_have_text(["Python"] * len(DOCS_SETS))

    # The command line is a language of decide()'s response calls only. The sets and the field calls keep their
    # first, and the choice stays.
    cases.get_by_text("Resolved with stop", exact=True).click()
    cases.locator(".radio-panel:visible .language-tabs label", has_text="CLI").click()
    expect(calls).to_have_text(["CLI", "CLI", "CLI", "JavaScript", "JavaScript"])
    expect(sets).to_have_text(["JavaScript"] * len(DOCS_SETS))
    assert page.evaluate(KEPT) == kept("CLI")
    context.close()


def main():
    ThreadingHTTPServer.request_queue_size = 128
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        failed = []
        with sync_playwright() as driver:
            browser = launch(driver)
            for check in (check_nothing_kept_until_a_pick, check_receipt_and_tabs_share_the_choice,
                          check_reference_follows_the_choice, check_docs_follow_the_choice,
                          check_install_follows_the_choice,
                          check_other_tabs_follow, check_pick_before_scripts_load):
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
