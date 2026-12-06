"""Verify the original bytes used to restore an Authorize.net comparison."""
from hashlib import sha256
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from catalog_fixture import fixture_catalog
from authorizenet_retry import pair_stamp, stage
from observe_authorizenet import observe


REPORT = "authorizenet-report.json"
OBSERVATION = "observation.json"


class AuthorizeNetRetry(unittest.TestCase):
    def setUp(self):
        temp = TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name)
        self.saved, self.cache, self.destination = root / "saved", root / "cache", root / "job"
        for directory in (self.saved, self.cache, self.destination):
            directory.mkdir()
        feed = [{"code": "8", "text": "Example", "integration_suggestions": "", "other_suggestions": ""}]
        report, snapshot = observe(json.dumps(feed).encode(), fixture_catalog([], (), "test"),
                                   None, False, "2026-12-05T00:01:02+00:00")
        self.original = {REPORT: json.dumps(report, indent=2).encode(), OBSERVATION: json.dumps(snapshot).encode()}
        for name, contents in self.original.items():
            (self.cache / name).write_bytes(contents)
        self.stamp = pair_stamp(self.cache)

    def test_exact_cache_restores_both_original_files(self):
        self.assertCountEqual(self.stamp.split("-"), [sha256(value).hexdigest() for value in self.original.values()])
        stage("replay", self.saved, self.cache, self.destination, stamp=self.stamp, cache_hit=True)
        for name, contents in self.original.items():
            self.assertEqual((self.destination / name).read_bytes(), contents)

    def test_restore_can_combine_a_saved_file_and_its_authenticated_companion(self):
        for saved_name in self.original:
            with self.subTest(saved_name=saved_name):
                (self.cache / saved_name).rename(self.saved / saved_name)
                stage("replay", self.saved, self.cache, self.destination, stamp=self.stamp, cache_hit=True)
                for name, contents in self.original.items():
                    result = self.destination / name
                    self.assertEqual(result.read_bytes(), contents)
                    result.unlink()
                (self.saved / saved_name).rename(self.cache / saved_name)

    def test_cache_requires_both_an_exact_hit_and_a_stamp(self):
        for mode in ("replay", "previous"):
            for stamp, hit in (("", True), (self.stamp, False)):
                with self.subTest(mode=mode, hit=hit), self.assertRaises(ValueError):
                    stage(mode, self.saved, self.cache, self.destination, stamp=stamp, cache_hit=hit)
                self.assertFalse(list(self.destination.rglob("*.json")))

    def test_stamp_rejects_a_semantically_valid_report_edit_before_copying(self):
        report = json.loads(self.original[REPORT])
        report["dataVersion"] = "another-catalog-version"
        (self.cache / REPORT).write_text(json.dumps(report))
        self.assertNotEqual(pair_stamp(self.cache), self.stamp)
        with self.assertRaises(ValueError):
            stage("replay", self.saved, self.cache, self.destination, stamp=self.stamp, cache_hit=True)
        self.assertFalse(list(self.destination.rglob("*.json")))

    def test_previous_rejects_a_different_observation_of_the_same_feed(self):
        snapshot = json.loads(self.original[OBSERVATION])
        snapshot["observedAt"] = "2026-12-06T00:01:02+00:00"
        (self.saved / OBSERVATION).write_text(json.dumps(snapshot))
        with self.assertRaises(ValueError):
            stage("previous", self.saved, self.cache, self.destination, stamp=self.stamp, cache_hit=False)
        self.assertFalse(list(self.destination.rglob("*.json")))

    def test_legacy_primary_artifacts_work_but_a_partial_pair_cannot_use_the_cache(self):
        (self.saved / OBSERVATION).write_bytes(self.original[OBSERVATION])
        with self.assertRaises(ValueError):
            stage("replay", self.saved, self.cache, self.destination, stamp="", cache_hit=True)
        self.assertFalse(list(self.destination.rglob("*.json")))
        stage("previous", self.saved, self.cache, self.destination, stamp="", cache_hit=False)
        self.assertEqual((self.destination / "previous" / OBSERVATION).read_bytes(), self.original[OBSERVATION])
        (self.saved / REPORT).write_bytes(self.original[REPORT])
        stage("replay", self.saved, self.cache, self.destination, stamp="", cache_hit=False)
        for name, contents in self.original.items():
            self.assertEqual((self.destination / name).read_bytes(), contents)

    def test_invalid_sources_digests_timestamps_and_status_cannot_certify_a_pair(self):
        mutations = [(REPORT, "source", "https://example.org"), (OBSERVATION, "source", "https://example.org"),
                     (REPORT, "currentDigest", "0" * 64), (OBSERVATION, "digest", "0" * 64),
                     (REPORT, "observedAt", "2026-12-05T00:02:02+00:00"), (OBSERVATION, "observedAt", "yesterday"),
                     (REPORT, "status", "incomplete")]
        for name, key, value in mutations:
            with self.subTest(name=name, key=key):
                for filename, contents in self.original.items():
                    (self.saved / filename).write_bytes(contents)
                payload = json.loads(self.original[name])
                payload[key] = value
                (self.saved / name).write_text(json.dumps(payload))
                with self.assertRaises(ValueError):
                    pair_stamp(self.saved)
                with self.assertRaises(ValueError):
                    stage("replay", self.saved, self.cache, self.destination, stamp="", cache_hit=False)
                self.assertFalse(list(self.destination.rglob("*.json")))

    def test_valid_json_with_an_invalid_report_shape_fails_validation(self):
        (self.saved / OBSERVATION).write_bytes(self.original[OBSERVATION])
        for report in ([], {**json.loads(self.original[REPORT]), "status": ["initial"]}):
            with self.subTest(report=report):
                (self.saved / REPORT).write_text(json.dumps(report))
                with self.assertRaises(ValueError):
                    pair_stamp(self.saved)
                with self.assertRaises(ValueError):
                    stage("replay", self.saved, self.cache, self.destination, stamp="", cache_hit=False)
                self.assertFalse(list(self.destination.rglob("*.json")))
