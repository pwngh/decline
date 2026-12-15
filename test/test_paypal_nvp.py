"""Allow PayPal's two US spellings only in its pending-reason definitions."""

from hashlib import sha256
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_paypal_nvp import table_values


class PayPalInquiry(unittest.TestCase):
    def test_pending_reason_country_spelling_preserves_the_rest_of_the_pin(self):
        dotted = "`intl` — You hold a non-U.S. account."
        plain = dotted.replace("U.S.", "US")
        digest = sha256(dotted.encode()).hexdigest()

        for field in ("PENDINGREASON", "PendingReason"):
            with self.subTest(field=field):
                for cell in (dotted, plain):
                    self.assertEqual(table_values(f"| `{field}` | {cell} |", field, digest), ["intl"])
                for changed in (plain.replace("non-US", "US"), plain.replace("intl", "other"),
                                plain.replace("hold", "closed"), plain.rstrip(".")):
                    with self.assertRaisesRegex(ValueError, "definition"):
                        table_values(f"| `{field}` | {changed} |", field, digest)

        for field in ("PAYMENTSTATUS", "ReasonCode"):
            with self.assertRaisesRegex(ValueError, "definition"):
                table_values(f"| `{field}` | {plain} |", field, digest)
