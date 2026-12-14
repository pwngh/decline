"""Check the documentation site's official links without a network request."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import build_docs
import check_site_links


class SiteLinks(unittest.TestCase):
    def test_every_link_belongs_to_a_page_the_site_builds(self):
        links = check_site_links.site_links()
        providers = {provider for _, group in build_docs.PROVIDER_GROUPS for provider, _ in group}
        pages = {f"providers/{name}" for name in providers} | {f"categories/{slug}" for slug in build_docs.CATEGORIES}
        self.assertLessEqual({link["page"] for link in links}, pages)
        self.assertTrue(all(link["url"].startswith("https://") and link["label"] for link in links))
        shown = [(link["page"], link["label"]) for link in links]
        self.assertEqual(len(shown), len(set(shown)))

    def test_only_a_missing_page_is_a_broken_link(self):
        for outcome, status in [(200, "ok"), (204, "ok"), (404, "broken"), (410, "broken"), (403, "refused"),
                                (429, "refused"), (503, "unavailable"), (301, "unavailable"),
                                ("<urlopen error timed out>", "unavailable")]:
            with self.subTest(outcome=outcome):
                self.assertEqual(check_site_links.classify(outcome), status)

    def test_a_link_that_gave_no_answer_is_requested_once_more(self):
        outcomes = iter([503, 200])
        original, check_site_links.request = check_site_links.request, lambda url: next(outcomes)
        try:
            row = check_site_links.check({"page": "providers/visa", "label": "Visa rules", "url": "https://example.test/"})
        finally:
            check_site_links.request = original
        self.assertEqual((row["status"], row["detail"]), ("ok", "200"))


if __name__ == "__main__":
    unittest.main()
