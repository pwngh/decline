"""Exercise mutable-feed observations without a network or a catalog edit."""
from contextlib import redirect_stdout
import io
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from catalog_fixture import fixture_catalog
import observe_authorizenet as monitor


def upstream(code, text="Published text"):
    return {"code": code, "text": text, "integration_suggestions": "", "other_suggestions": ""}


def catalog_row(processor, api, field, code):
    return {"processor": processor, "api": api, "field": field, "code": code}


CATALOG = fixture_catalog([
    catalog_row("authorize.net", "json", "transaction.responseReasonCode", "8"),
    catalog_row("authorize.net", "accept-js", "messages.message[].code", "E00007"),
    catalog_row("authorize.net", "json", "transactionResponse.responseCode", "8"),
    catalog_row("other", "json", "messages.message[].code", "E00007"),
], (), "fixture")


def observe(rows, previous=None, reset=False, at="2026-12-05T01:02:03+00:00"):
    return monitor.observe(json.dumps(rows).encode(), CATALOG, previous, reset, at)


class AuthorizeNetObservation(unittest.TestCase):
    def test_current_coverage_and_observation_identity(self):
        rows = [upstream(code) for code in ("I99999", "E00007", "8", "08")]
        first, snapshot = observe(rows)
        self.assertEqual(first["status"], "initial")
        self.assertNotIn("changes", first)
        self.assertEqual(first["coverage"], {"feed": 4, "production": 3, "json": 1, "allProfiles": 2,
                                           "unmapped": 1})
        self.assertNotIn("Published text", json.dumps(snapshot))
        later, again = observe(list(reversed(rows)), snapshot, at="2026-12-19T01:02:03+00:00")
        self.assertEqual(first["currentDigest"], again["digest"])
        self.assertEqual(later["status"], "unchanged")
        self.assertEqual(later["previousObservedAt"], first["observedAt"])
        self.assertEqual(later["changes"], {"added": [], "removed": [], "changed": []})
        reset, _ = observe(rows, reset=True)
        self.assertEqual(reset["status"], "reset")
        self.assertIsNone(reset["previousDigest"])
        self.assertNotIn("changes", reset)

    def test_diffs_report_changed_properties_and_only_already_qualified_fields(self):
        before = [upstream("8"), upstream("08"), dict(upstream("E00007"), description="First")]
        _, baseline = observe(before)
        after = [dict(upstream("8"), description="", other_suggestions=" "), upstream("800"),
                 dict(upstream("E00007", "Updated"), integration_suggestions="New suggestion")]
        report, updated = observe(after, baseline)
        self.assertEqual(report["status"], "changed")
        self.assertNotEqual(updated["digest"], baseline["digest"])
        self.assertEqual(report["changes"], {
            "added": [{"code": "800", "catalogFields": []}],
            "removed": [{"code": "08", "catalogFields": []}],
            "changed": [
                {"code": "8", "catalogFields": [{"api": "json", "field": "transaction.responseReasonCode"}],
                 "properties": ["description", "other_suggestions"]},
                {"code": "E00007", "catalogFields": [{"api": "accept-js", "field": "messages.message[].code"}],
                 "properties": ["text", "description", "integration_suggestions"]},
            ],
        })
        self.assertNotIn("New suggestion", json.dumps([report, updated]))

    def test_invalid_observations_and_unavailable_feed_fail_without_advancing(self):
        _, good = observe([upstream("8")])
        bad_codes = {"8": {"text": "x" * 64}}
        args = ["observe", "--observation"]
        with TemporaryDirectory() as directory:
            base = Path(directory, "base.json")
            output = Path(directory, "next.json")
            for corrupt in (None, {}, {**good, "source": "other"}, {**good, "observedAt": "yesterday"},
                            {**good, "digest": "0" * 64},
                            {**good, "codes": bad_codes, "digest": monitor.digest(bad_codes)}):
                if corrupt is not None:
                    base.write_text(json.dumps(corrupt))
                with self.subTest(corrupt=corrupt), patch.object(sys, "argv", [*args, str(output), "--previous", str(base)]), \
                        patch.object(monitor, "fetch_bytes") as fetch, redirect_stdout(io.StringIO()) as out:
                    self.assertEqual(monitor.main(), 1)
                    self.assertEqual(json.loads(out.getvalue())["status"], "incomplete")
                    fetch.assert_not_called()
                    self.assertFalse(output.exists())
            base.write_text(json.dumps(good))
            self.assertEqual(monitor.read_observation(base), good)
            with patch.object(sys, "argv", [*args, str(output), "--previous", str(base)]), \
                    patch.object(monitor, "fetch_bytes", side_effect=OSError("unavailable")), \
                    redirect_stdout(io.StringIO()) as out:
                self.assertEqual(monitor.main(), 1)
                self.assertEqual(json.loads(out.getvalue())["status"], "incomplete")
                self.assertFalse(output.exists())

    def test_offline_cli_updates_a_previous_observation_only_after_success(self):
        with TemporaryDirectory() as directory:
            feed = Path(directory, "feed.json")
            observation = Path(directory, "observation.json")
            args = ["observe", "--feed", str(feed), "--observation", str(observation)]
            feed.write_text(json.dumps([upstream("8")]))
            with patch.object(sys, "argv", args), redirect_stdout(io.StringIO()) as out:
                self.assertEqual(monitor.main(), 0)
                self.assertEqual(json.loads(out.getvalue())["status"], "initial")
            args.extend(["--previous", str(observation)])
            feed.write_text(json.dumps([upstream("8", "Changed")]))
            with patch.object(sys, "argv", args), redirect_stdout(io.StringIO()) as out:
                self.assertEqual(monitor.main(), 0)
                self.assertEqual(json.loads(out.getvalue())["changes"]["changed"][0]["properties"], ["text"])
            good = observation.read_bytes()
            feed.write_text("[{")
            with patch.object(sys, "argv", args), redirect_stdout(io.StringIO()) as out:
                self.assertEqual(monitor.main(), 1)
                self.assertEqual(json.loads(out.getvalue())["status"], "incomplete")
            self.assertEqual(observation.read_bytes(), good)

    def test_duplicate_and_malformed_publisher_rows_are_rejected(self):
        for rows in ([], [upstream("8"), upstream("8")], [upstream("N8")],
                     [dict(upstream("8"), text=None)], [dict(upstream("8"), description=None)],
                     [{"code": "8", "text": "Missing suggestion columns"}]):
            with self.subTest(rows=rows), self.assertRaises(ValueError):
                observe(rows)
        with self.assertRaisesRegex(ValueError, "duplicate property"):
            monitor.observe(b'[{"code":"8","code":"80"}]', CATALOG, None, False, "now")
