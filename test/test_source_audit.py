"""Exercise the provider source audit without a network request."""
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import audit_sources


class SourceAudit(unittest.TestCase):
    def test_every_provider_checker_and_profile_variant_is_listed(self):
        commands = dict(audit_sources.checkers())
        scripts = {path.name for path in (ROOT / "scripts").glob("build_*.py")} - audit_sources.TOOLING
        monitors = {path.name for path in (ROOT / "scripts").glob("monitor_*.py")}
        self.assertEqual({arguments[0] for arguments in commands.values()}, scripts | monitors)
        for provider, names in audit_sources.MONITORS.items():
            for name in names:
                self.assertEqual(commands[f"{provider} {name}"], [f"monitor_{provider}.py", name, "--check"])
        self.assertTrue(all(arguments[-1] == "--check" for arguments in commands.values()))
        self.assertEqual(commands["plaid --webhooks"], ["build_plaid.py", "--webhooks", "--check"])
        self.assertEqual(commands["usaepay --php"], ["build_usaepay.py", "--php", "--check"])
        self.assertEqual(commands["dwolla --events"], ["build_dwolla.py", "--events", "--check"])
        for script, flags in audit_sources.VARIANTS.items():
            source = (ROOT / "scripts" / script).read_text(encoding="utf-8")
            for flag in flags:
                self.assertIn(f'"{flag}"', source)
        for script in scripts:
            self.assertIn('"--check"', (ROOT / "scripts" / script).read_text(encoding="utf-8"), script)

    def test_an_unreadable_source_is_not_reported_as_a_change(self):
        for returncode, detail, status in [
            (0, "Verified 9 assignments.", "verified"),
            (1, "ValueError: The reviewed item error documentation changed", "review"),
            (1, "The Checkout.com catalog differs from the reviewed build", "review"),
            (1, "Unable to regenerate assignments: HTTP Error 404: Not Found", "review"),
            (1, "Elavon build failed: HTTP Error 503: Service Unavailable", "unavailable"),
            (1, "urllib.error.URLError: <urlopen error timed out>", "unavailable"),
            (1, "http.client.RemoteDisconnected: Remote end closed connection without response", "unavailable"),
            (None, "timed out", "unavailable"),
            (2, "", "review"),
        ]:
            with self.subTest(detail=detail):
                self.assertEqual(audit_sources.classify(returncode, detail), status)

    def test_report_counts_results_and_fingerprints_the_changed_set(self):
        commands = [("alpha", ["build_alpha.py", "--check"]), ("beta", ["build_beta.py", "--check"]),
                    ("gamma", ["build_gamma.py", "--check"])]
        results = {"build_alpha.py": (0, "Verified 3 assignments."),
                   "build_beta.py": (1, "The reviewed source changed: page.html"),
                   "build_gamma.py": (1, "HTTP Error 503: Service Unavailable")}

        def run(arguments):
            return results[arguments[0]]

        report = audit_sources.audit(run, commands, workers=2)
        self.assertEqual(report["summary"], {"verified": 1, "review": 1, "unavailable": 1})
        self.assertEqual(report["status"], "review")
        self.assertEqual([check["status"] for check in report["checks"]], ["verified", "review", "unavailable"])
        self.assertEqual(report["checks"][1]["command"], "python3 -B scripts/build_beta.py --check")
        self.assertRegex(report["fingerprint"], r"^[0-9a-f]{64}$")

        # A dropped request is asked again once before the source counts as unavailable.
        calls = []

        def flaky(arguments):
            calls.append(arguments[0])
            if arguments[0] == "build_alpha.py" and calls.count("build_alpha.py") == 1:
                return 1, "http.client.IncompleteRead: IncompleteRead(183568 bytes read)"
            return results[arguments[0]]

        retried = audit_sources.audit(flaky, commands, workers=1)
        self.assertEqual(retried["summary"], {"verified": 1, "review": 1, "unavailable": 1})
        self.assertEqual({name: calls.count(name) for name in results},
                         {"build_alpha.py": 2, "build_beta.py": 1, "build_gamma.py": 2})

        # An outage alone opens no review issue and keeps the changed set's fingerprint stable.
        results["build_gamma.py"] = (0, "Verified 1 assignment.")
        self.assertEqual(audit_sources.audit(run, commands)["fingerprint"], report["fingerprint"])
        results["build_beta.py"] = (1, "HTTP Error 502: Bad Gateway")
        outage = audit_sources.audit(run, commands)
        self.assertEqual((outage["status"], "fingerprint" in outage), ("unavailable", False))
        results["build_beta.py"] = (0, "Verified 2 assignments.")
        self.assertEqual(audit_sources.audit(run, commands)["status"], "verified")


if __name__ == "__main__":
    unittest.main()
