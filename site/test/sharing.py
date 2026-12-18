"""What a receipt gives away: the Code tab's call, in the language Install shows, written with a response's own codes only
when they decide as the response did. In a browser against the built site."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import re
import sys
from threading import Thread
import traceback

from playwright.sync_api import expect, sync_playwright

sys.path[:0] = [str(Path(__file__).resolve().parent)]
from browser import BASE, CLIPBOARD, launch, Pages, started  # noqa: E402
from inspector import BRAINTREE, clipboard, literals_of, paste, response_literals, show, watch  # noqa: E402

KEPT = "JSON.stringify([{...localStorage}, {...sessionStorage}, document.cookie])"
EMPTY = '[{},{},""]'
WAITING = "CLI and MCP snippets show here once the published package can run decide."
LANGUAGES = ("JavaScript", "Python", "PHP")
# How each language's call passes a response it does not write out: the caller's own variable.
BODY = {"JavaScript": "response: body,", "Python": '"response": body,', "PHP": "'response' => $body,"}
# The strings every snippet holds whatever it decides: the package, the call's own keys and PHP's autoloader.
TEMPLATE = {"@pwngh/decline", "processor", "operation", "response", "/vendor/autoload.php", "\\n"}
# A Braintree decline whose three fields are catalog codes, beside a customer's email address.
CODES = {"status": "processor_declined", "processorResponseCode": "2001", "merchantAdviceCode": "21"}
EMAIL = "ada.quillfeather@example.com"


def kept(choice):
    """What storage holds once a visitor has picked a language, and nothing else."""
    return '[{"decline:language":"%s"},{},""]' % choice


def install_tab(page):
    """The language the homepage's install tabs show."""
    return page.locator("#install .radio-tabs > input:checked + label")


def languages(page):
    return page.locator(".receipt-panel").get_by_role("group", name="Language")


def code_of(page, language):
    """The Code tab's snippet in a language, once its button is pressed."""
    languages(page).get_by_role("button", name=language).click()
    expect(languages(page).get_by_role("button", name=language)).to_have_attribute("aria-pressed", "true")
    return page.locator(".receipt-panel pre code").text_content()


def homepage(browser, site, **options):
    context = browser.new_context(**options)
    page = context.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    return context, page, problems


def check_code_tab_follows_install(browser, site):
    """The Code tab shows the language Install shows, and a press in it checks Install's radio. CLI and MCP have no
    snippet yet, so the Code tab keeps the last of JavaScript, Python and PHP and says why. Nothing is kept before a
    pick, and a pick keeps only the language: never CLI or MCP, which the homepage shows without keeping."""
    context, page, problems = homepage(browser, site)
    show(page, "Code")
    pressed = languages(page).locator("[aria-pressed=true]")
    waiting = page.locator(".receipt-panel").get_by_text(WAITING, exact=True)
    expect(pressed).to_have_text("JavaScript")
    expect(waiting).to_have_count(0)
    assert page.evaluate(KEPT) == EMPTY

    page.locator("#install label", has_text="Python").click()
    expect(pressed).to_have_text("Python")
    assert page.evaluate(KEPT) == kept("Python")

    languages(page).get_by_role("button", name="PHP").click()
    expect(install_tab(page)).to_have_text("PHP")
    expect(page.locator("#install .radio-panel:visible")).to_contain_text("composer require pwngh/decline")
    assert page.evaluate(KEPT) == kept("PHP")

    for choice in ("CLI", "MCP"):
        page.locator("#install label", has_text=choice).click()
        expect(install_tab(page)).to_have_text(choice)
        expect(pressed).to_have_text("PHP")
        expect(waiting).to_be_visible()
        assert page.evaluate(KEPT) == kept("PHP")
    buttons = languages(page).get_by_role("button")
    expect(buttons).to_have_text(list(LANGUAGES))
    for button, on in zip(buttons.all(), ("false", "false", "true")):
        expect(button).to_have_attribute("aria-pressed", on)

    # A press in the Code tab picks for Install too, and the line goes.
    languages(page).get_by_role("button", name="JavaScript").click()
    expect(install_tab(page)).to_have_text("JavaScript")
    expect(waiting).to_have_count(0)
    assert page.evaluate(KEPT) == kept("JavaScript")

    # MCP was shown and never kept, so the next visit opens on the last pick.
    page.locator("#install label", has_text="MCP").click()
    expect(install_tab(page)).to_have_text("MCP")
    page.reload()
    started(page)
    expect(install_tab(page)).to_have_text("JavaScript")
    assert page.evaluate(KEPT) == kept("JavaScript")
    assert context.cookies() == []
    assert not problems, problems
    context.close()


def check_reproduction_fallback(browser, site):
    """A response whose codes decide as it did is written into the call. A form, XML, and a response with a value the
    library does not accept are not: the call reads the caller's own body."""
    context, page, problems = homepage(browser, site)
    paste(page, json.dumps(CODES, indent=2), "braintree transaction")
    show(page, "Code")
    for language in LANGUAGES:
        code = code_of(page, language)
        assert "body" not in code and "2001" in code, code
    for text, operation in (("response=3&responsetext=Stop+Recurring&response_code=262", "nmi payment"),
                            ("<txn><ssl_result>1</ssl_result></txn>", "elavon sale"),
                            # Its cvvResponseCode is no code the library accepts, so no smaller response decides the same.
                            (json.dumps(BRAINTREE, indent=2), "braintree transaction")):
        paste(page, text, operation)
        show(page, "Code")
        for language in LANGUAGES:
            code = code_of(page, language)
            assert BODY[language] in code, (operation, code)
            assert not response_literals(code, language), code
    assert not problems, problems
    context.close()


def check_reproduction_leaves_out_identifiers(browser, site):
    """A token where a code belongs, or a name where a status belongs, is never written into the call, so the call
    reads the caller's own body. With a code in its place, the same response is written out."""
    context, page, problems = homepage(browser, site)
    for private, plain, operation, secret in (
            ({"error": {"type": "card_error", "code": "tok_private_test", "decline_code": "lost_card"}},
             {"error": {"type": "card_error", "code": "card_declined", "decline_code": "lost_card"}}, "stripe error",
             "tok_private_test"),
            ({"approved": False, "status": "Ada Quillfeather", "response_code": "20051"},
             {"approved": False, "status": "Declined", "response_code": "20051"}, "checkout.com payment", "Quillfeather")):
        paste(page, json.dumps(plain, indent=2), operation)
        show(page, "Code")
        for language in LANGUAGES:
            code = code_of(page, language)
            assert "body" not in code and response_literals(code, language), code
        paste(page, json.dumps(private, indent=2), operation)
        show(page, "Code")
        for language in LANGUAGES:
            code = code_of(page, language)
            assert BODY[language] in code, code
            assert secret.lower() not in code.lower(), code
        assert secret.lower() not in page.locator(".receipt-panel").inner_text().lower()
    assert not problems, problems
    context.close()


def check_code_tab_inlines_only_codes(browser, site):
    """A Braintree decline beside a customer's email address: each language's call holds the decline's three fields and
    their codes, every other string in it is a field name, processor, operation or code from the JSON tab's result,
    and the email address is in none of them."""
    context, page, problems = homepage(browser, site, **CLIPBOARD)
    paste(page, json.dumps({**CODES, "customer": {"email": EMAIL}}, indent=2), "braintree transaction")
    show(page, "JSON")
    allowed = literals_of(json.loads(page.locator(".receipt-panel pre code").inner_text()))
    show(page, "Code")
    panel = page.locator(".receipt-panel")
    for language in LANGUAGES:
        code_of(page, language)
        panel.get_by_role("button", name=f"Copy {language}").click()
        expect(panel.get_by_text(f"{language} copied.", exact=True)).to_be_visible()
        copied = clipboard(page)
        assert sorted(response_literals(copied, language)) == sorted(sum(CODES.items(), ())), copied
        quote = "'" if language == "PHP" else '"'
        strings = {text[1:-1] for text in re.findall(rf"{quote}(?:[^{quote}\\\n]|\\.)*{quote}", copied)}
        assert strings - TEMPLATE <= allowed, (strings - TEMPLATE - allowed, copied)
        assert "quillfeather" not in copied.lower() and "customer" not in copied, copied
    assert not problems, problems
    context.close()


def check_code_tab_names_the_release(browser, site):
    """Under a call that reads a field added in a later release, the Code tab names that release. The first example
    reads none."""
    context, page, problems = homepage(browser, site)
    version = page.locator(".receipt-panel .receipt-version")
    show(page, "Code")
    expect(page.locator(".receipt-panel .receipt-warning")).to_be_visible()
    expect(version).to_have_count(0)
    paste(page, json.dumps({"approved": False, "status": "Declined", "response_code": "20051",
                            "processing": {"recommendation_code": "03"}}, indent=2), "checkout.com payment")
    show(page, "Code")
    expect(version).to_have_text("This advice requires decline 0.74.0 or later. Check the installed dataVersion.")
    show(page, "Summary")
    expect(version).to_have_count(0)
    assert not problems, problems
    context.close()


CHECKS = (check_code_tab_follows_install, check_reproduction_fallback, check_reproduction_leaves_out_identifiers,
          check_code_tab_inlines_only_codes, check_code_tab_names_the_release)


def main():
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
