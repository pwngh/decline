"""Check the shipped card without a browser or assumptions about local fonts."""

import json
from pathlib import Path
import re
from struct import unpack_from
import unittest

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


class SocialCard(unittest.TestCase):
    def test_package_destinations(self):
        install = (DOCS / "index.html").read_text(encoding="utf-8").split('<section id="install">')[1].split("</section>")[0]
        for url in ("https://www.npmjs.com/package/@pwngh/decline",
                    "https://pypi.org/project/decline/",
                    "https://packagist.org/packages/pwngh/decline"):
            self.assertIn(f'href="{url}"', install)

    def test_image_dimensions_and_visible_copy(self):
        image = (DOCS / "social-card.png").read_bytes()
        self.assertEqual(image[:16], b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR")
        self.assertEqual(unpack_from(">II", image, 16), (1200, 630))
        # The renderer embeds the visible text of the card in a PNG description.
        marker = b"tEXtDescription\0"
        start = image.find(marker)
        self.assertGreater(start, 0, "Run python3 -B scripts/render_social_card.py")
        size, = unpack_from(">I", image, start - 4)
        text = image[start + len(marker):start + 4 + size].decode("latin-1")
        catalog = json.loads((ROOT / "data/catalog.json").read_bytes())
        count = sum(sum(p["fields"].values()) for p in catalog["processors"])
        self.assertIn(f"{count:,} codes. Cited next steps. Runs offline.", text,
                      "Regenerate the image with python3 -B scripts/render_social_card.py")
        self.assertIn("AUTHORIZE.NET RESPONSE 4 HELD FOR REVIEW", text)
        self.assertIn("BRAINTREE ADVICE 21 STOP_RECURRING", text)

    def test_all_pages_share_the_card_and_its_description(self):
        url = "https://pwngh.github.io/decline/social-card.png"
        for path in DOCS.rglob("*.html"):
            with self.subTest(page=path.relative_to(DOCS)):
                head = path.read_text(encoding="utf-8").split("</head>", 1)[0]
                tags = dict(re.findall(r'<meta (?:property|name)="([^"]+)" content="([^"]+)">', head))
                self.assertEqual(tags["og:image"], url)
                self.assertEqual(tags["twitter:image"], url)
                self.assertEqual(tags["twitter:card"], "summary_large_image")
                self.assertEqual((tags["og:image:width"], tags["og:image:height"]), ("1200", "630"))
                self.assertEqual(tags["og:image:alt"], tags["twitter:image:alt"])
                self.assertIn("held for review", tags["og:image:alt"])
                self.assertIn("recurring payment", tags["og:image:alt"])
