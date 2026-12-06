"""Run the approved examples on a served usage page with Python Playwright."""

import json
import os
import sys
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def check(browser, url):
    context = browser.new_context(viewport={"width": 320, "height": 760},
                                  permissions=["clipboard-read", "clipboard-write"])
    page = context.new_page()
    traffic, errors = [], []
    page.on("request", lambda request: traffic.append((request.method, request.url)))
    page.on("pageerror", lambda error: errors.append(str(error)))
    page.goto(url)
    blocks = page.locator(".code-block[data-run]")
    expect(blocks).to_have_count(25)
    expect(page.get_by_role("button", name="Run", exact=True)).to_have_count(25)
    assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
    assert not any("/inspect/" in address or "/examples/run.mjs" in address for _, address in traffic)

    # Exercise the actual Retry control after a temporary catalog load failure.
    page.route("**/inspect/data.json", lambda route: route.fulfill(status=503), times=1)
    first = blocks.first
    first.get_by_role("button", name="Run", exact=True).click()
    expect(first.get_by_role("button", name="Retry", exact=True)).to_be_visible()
    first.get_by_role("button", name="Retry", exact=True).click()
    expect(first.get_by_role("button", name="Hide result")).to_be_visible()
    first.get_by_role("button", name="Hide result").click()

    results = {}
    for block in blocks.all():
        raw_code = block.locator(":scope > pre code").text_content()
        button = block.get_by_role("button", name="Run", exact=True)
        button.focus()
        page.keyboard.press("Enter")
        expect(block.get_by_role("button", name="Hide result")).to_have_attribute("aria-expanded", "true")
        output = block.locator(".example-output")
        labels = output.locator(".code-head > span").all_text_contents()
        values = [json.loads(code.text_content()) for code in output.locator("pre code").all()]
        assert labels and len(labels) == len(set(labels)) == len(values)
        key = block.get_attribute("data-run")
        result = dict(zip(labels, values))
        assert results.setdefault(key, result) == result
        assert page.evaluate("document.documentElement.scrollWidth <= document.documentElement.clientWidth")
        if key == "hold-lookup":
            code = output.locator("pre code")
            static = page.locator("#lookup-result + .code-block pre code")
            tokens = "nodes => nodes.map(node => [node.className, node.textContent])"
            assert code.text_content() == static.text_content()
            assert code.locator(".tok-name").count() > 0 and code.locator(".tok-string").count() > 0
            assert code.locator("span").evaluate_all(tokens) == static.locator("span").evaluate_all(tokens)
            assert code.locator("a").count() == len(result["payment"]["sources"])
            output.get_by_role("button", name="Copy payment as JSON").click()
            expect(block.get_by_role("status")).to_have_text("Copied payment as JSON.")
            assert page.evaluate("navigator.clipboard.readText()") == code.text_content()
            block.locator(":scope > .code-head button").first.click()
            assert page.evaluate("navigator.clipboard.readText()") == raw_code
        if key == "square-payment":
            assert "null" in output.locator(".tok-value").all_text_contents()
        if key == "merchant-vector":
            assert "true" in output.locator(".tok-value").all_text_contents()
        block.get_by_role("button", name="Hide result").click()
        expect(output).to_be_hidden()
    assert len(results) == 15
    assert results["square-payment"]["requestReport"]["primary"] is None
    assert [s["result"]["reason"] for s in results["square-error"]["requestReport"]["signals"]] == ["expired_card", "unknown"]
    assert set(results["dwolla-failure"]) == {"state", "failure"}
    assert set(results["adyen-payment"]["report"]) == {"processor", "api", "operation", "primary", "signals"}
    assert all(results["merchant-vector"]["assertions"].values())
    assert sum("/inspect/data.json" in address for _, address in traffic) == 2  # One failure and one fetch.
    assert all(method == "GET" and urlsplit(address).netloc == urlsplit(url).netloc for method, address in traffic)
    assert not errors, errors
    context.close()


if __name__ == "__main__":
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(executable_path=os.environ.get("CHROME_PATH"))
        check(browser, sys.argv[1])
        browser.close()
    print("All 25 Run buttons, complete example JSON, keyboard, retry and clipboard passed.")
