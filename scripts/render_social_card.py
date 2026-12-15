"""Run python3 -B scripts/render_social_card.py with the docs tests' Playwright and Chromium.

The PNG is checked in. Review it at 1200 by 630 and as a center crop when the
template, wordmark or catalog count changes. System fonts vary across hosts.
"""

import json
from pathlib import Path
from struct import pack
from zlib import crc32

from playwright.sync_api import sync_playwright

ROOT = Path(__file__).resolve().parents[1]


def render():
    catalog = json.loads((ROOT / "data/catalog.json").read_bytes())
    count = sum(sum(profile["fields"].values()) for profile in catalog["processors"])
    with sync_playwright() as playwright:
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=1)
        page.goto((ROOT / "scripts/social-card.html").as_uri())
        page.locator("#count").evaluate("(element, count) => element.textContent = count", f"{count:,}")
        page.locator("img").evaluate("image => image.decode()")
        text = " ".join(page.locator("main").inner_text().split())
        image = page.screenshot()
        browser.close()

    # Store the rendered copy as a standard PNG text chunk before the final IEND.
    # This lets CI check the displayed count without requiring identical fonts.
    chunk = b"tEXtDescription\0" + text.encode("latin-1")
    description = pack(">I", len(chunk) - 4) + chunk + pack(">I", crc32(chunk))
    (ROOT / "docs/social-card.png").write_bytes(image[:-12] + description + image[-12:])


if __name__ == "__main__":
    render()
