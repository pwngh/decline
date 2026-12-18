"""Render the link preview image for the new site: python3 -B site/social-card/render.py

The PNG is checked in. Look at it at 1200 by 630, and as a centered square crop, after the
template, the wordmark or the catalog count changes. System fonts differ between computers.
"""

from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from struct import pack
from threading import Thread
from zlib import crc32

from playwright.sync_api import sync_playwright

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]


class Files(SimpleHTTPRequestHandler):
    def __init__(self, *args):
        super().__init__(*args, directory=ROOT)

    def log_message(self, *args):
        pass


def render():
    catalog = json.loads((ROOT / "data/catalog.json").read_bytes())
    count = sum(sum(profile["fields"].values()) for profile in catalog["processors"])
    # The wordmark is a CSS mask, which a browser loads only from the page's own origin.
    with ThreadingHTTPServer(("127.0.0.1", 0), Files) as server, sync_playwright() as playwright:
        Thread(target=server.serve_forever, daemon=True).start()
        browser = playwright.chromium.launch()
        page = browser.new_page(viewport={"width": 1200, "height": 630}, device_scale_factor=1)
        page.goto(f"http://127.0.0.1:{server.server_port}/site/social-card/card.html")
        page.locator("#count").evaluate("(element, count) => element.textContent = count", f"{count:,}")
        page.evaluate("document.fonts.ready")
        text = " ".join(page.locator("main").inner_text().split())
        image = page.screenshot()
        browser.close()
        server.shutdown()

    # Keep the card's text in a standard PNG text chunk before IEND, so a check can read the count
    # without the same fonts.
    chunk = b"tEXtDescription\0" + text.encode("latin-1")
    description = pack(">I", len(chunk) - 4) + chunk + pack(">I", crc32(chunk))
    (HERE / "social-card.png").write_bytes(image[:-12] + description + image[-12:])


if __name__ == "__main__":
    render()
