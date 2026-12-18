"""The homepage inspector against the library: each built-in example and each response in the published test vectors
shows, in the JSON tab, exactly the decision the library's Python client returns for it."""

from http.server import ThreadingHTTPServer
import json
from pathlib import Path
import sys
from threading import Thread

from playwright.sync_api import expect, sync_playwright

# Run directly or through a launcher script, this file imports the helpers beside it and the library's Python client.
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[2] / "clients/python")]
from browser import BASE, BUILD, launch, Pages, started  # noqa: E402
from inspector import box, menu, paste, receipt_json, settled, watch  # noqa: E402
import decline  # noqa: E402  The library's own decision for each response.


def check_examples(browser, site):
    """An example shows the decision made for it when the site was built, and the same text pasted is decided in the
    tab with the same result. Both equal the library's."""
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    examples = page.get_by_role("group", name="Examples").get_by_role("button")
    labels = examples.all_inner_texts()
    assert len(labels) >= 4, labels
    for label in labels:
        examples.filter(has_text=label).click()
        expect(examples.filter(has_text=label)).to_have_attribute("aria-pressed", "true")
        settled(page)
        text, operation = box(page).input_value(), menu(page).input_value()
        processor, _, name = operation.partition(" ")
        expected = decline.decide({"processor": processor, "operation": name, "response": json.loads(text)})
        assert receipt_json(page) == expected, (label, "as built")
        # The same response pasted is read in the tab, with the example's operation chosen.
        paste(page, text, operation)
        assert receipt_json(page) == expected, (label, "pasted")
    assert not problems, problems
    page.close()


def check_test_vectors(browser, site):
    """Each response in the test vectors the site publishes, pasted with its operation chosen, shows the library's
    decision for it. A vector that names no operation is pasted for the inspector to detect. A response that holds no
    values gets no receipt, only a message, and the library finds nothing in it either."""
    vectors = json.loads((BUILD / "merchant-test-vectors.json").read_text(encoding="utf-8"))
    cases = [case for case in vectors["cases"] if case["method"] == "inspect"]
    assert len(cases) >= 16, len(cases)
    page = browser.new_page()
    problems = watch(page, site)
    page.goto(site)
    started(page)
    for case in cases:
        call = case["input"]
        response = call["response"]
        paste(page, response if isinstance(response, str) else json.dumps(response, indent=2),
              f"{call['processor']} {call['operation']}" if "operation" in call else "")
        decision = decline.decide(call)
        if not page.locator(".receipt").count():
            expect(page.locator(".inspector-status")).to_have_text("This JSON has no fields to read.")
            assert decision["primaryDecision"] is None and not decision["stops"], case["id"]
            assert not decision["report"]["signals"], case["id"]
            continue
        assert receipt_json(page) == decision, case["id"]
    assert not problems, problems
    page.close()


def main():
    ThreadingHTTPServer.request_queue_size = 128
    with ThreadingHTTPServer(("127.0.0.1", 0), Pages) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        site = f"http://127.0.0.1:{server.server_port}{BASE}"
        failed = []
        with sync_playwright() as driver:
            browser = launch(driver)
            for check in (check_examples, check_test_vectors):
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
