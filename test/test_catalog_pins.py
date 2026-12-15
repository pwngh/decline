"""Pinned lookups must verify the current bytes even when file metadata looks unchanged."""

from concurrent.futures import ThreadPoolExecutor
import hashlib
import json
import os
from pathlib import Path
import shutil
import signal
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "scripts"), str(ROOT / "clients/python")]
from catalog_fixture import fixture_catalog
import decline


KEY = {"processor": "test", "field": "0", "code": "1"}
FAILED = {"error": "catalog_integrity_failed"}


def snapshot(version):
    profile = {"processor": "test", "api": "v1", "fields": {"0": 1}}
    row = {**KEY, "api": "v1", "sources": [{"quote": version}]}
    return json.dumps(fixture_catalog([row], [profile], version)).encode()


OLD, NEW = snapshot("old"), snapshot("new")
PIN = hashlib.sha256(OLD).hexdigest()
NEXT = hashlib.sha256(NEW).hexdigest()


def lookup(pin=PIN):
    return decline.lookup(KEY, expected_catalog_sha256=pin)


class CatalogPins(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.path = self.root / "data/catalog.json"
        self.path.parent.mkdir()
        self.path.write_bytes(OLD)
        os.utime(self.path, (1000, 1000))
        for change in (patch.dict(os.environ), patch.object(decline, "_CATALOG", self.path),
                       patch.object(decline, "_cached_catalog", None),
                       patch.object(decline, "_verified_snapshot", None, create=True)):
            change.start()
            self.addCleanup(change.stop)
        for name in ("DECLINE_CATALOG_SHA256", "DECLINE_CATALOG_SHA384"):
            os.environ.pop(name, None)

    def test_reuse_checks_all_pins_and_isolates_results(self):
        # A warm unpinned object is never proof of a pin.
        decline._catalog()["sources"][0]["quote"] = "unverified"
        with patch.object(decline, "json", wraps=json) as decoder, \
                patch.object(decline, "hashlib", wraps=hashlib) as hashes:
            lookup()["sources"][0]["quote"] = "changed"
            del decline.processors(expected_catalog_sha256=PIN)[0]["fields"]["0"]
            self.assertEqual(lookup(PIN.upper())["sources"][0]["quote"], "old")
            self.assertEqual(lookup(NEXT), FAILED)
            os.environ["DECLINE_CATALOG_SHA384"] = "0" * 96
            self.assertEqual(lookup(), FAILED)
            os.environ["DECLINE_CATALOG_SHA384"] = hashlib.sha384(OLD).hexdigest()
            self.assertEqual(lookup()["dataVersion"], "old")
            os.environ["DECLINE_CATALOG_SHA256"] = NEXT
            self.assertEqual(lookup(), FAILED)
            self.assertEqual(hashes.new.call_count, 2)
            decoder.loads.assert_called_once_with(OLD)

    def test_same_size_overwrite_replacement_and_missing_file(self):
        self.assertEqual(lookup()["dataVersion"], "old")
        self.path.write_bytes(NEW)
        os.utime(self.path, (1000, 1000))
        self.assertEqual(lookup(), FAILED)
        self.assertEqual(lookup(NEXT)["dataVersion"], "new")
        replacement = self.path.with_suffix(".tmp")
        replacement.write_bytes(OLD)
        os.utime(replacement, (1000, 1000))
        replacement.replace(self.path)
        self.assertEqual(lookup(NEXT), FAILED)
        self.assertEqual(lookup()["dataVersion"], "old")
        self.path.write_bytes(b"null")
        self.assertEqual(lookup(hashlib.sha256(b"null").hexdigest()), FAILED)
        self.path.unlink()
        self.assertEqual(lookup(), FAILED)

    def test_threads_share_one_decode_without_sharing_pin_results(self):
        with patch.object(decline, "json", wraps=json) as decoder, ThreadPoolExecutor(8) as pool:
            results = list(pool.map(lookup, [PIN, NEXT] * 50))
            self.assertEqual([r.get("dataVersion") for r in results[::2]], ["old"] * 50)
            self.assertEqual(results[1::2], [FAILED] * 50)
            decoder.loads.assert_called_once_with(OLD)

    @unittest.skipUnless(hasattr(os, "fork"), "requires POSIX fork")
    def test_fork_during_parent_read(self):
        self.assertEqual(lookup()["dataVersion"], "old")
        with decline._catalog_lock:
            child = os.fork()
            if not child:
                signal.alarm(3)
                try:
                    self.path.write_bytes(NEW)
                    if lookup() == FAILED and lookup(NEXT)["dataVersion"] == "new":
                        os._exit(0)
                finally:
                    os._exit(1)
            self.assertEqual(os.waitpid(child, 0)[1], 0)
        self.assertEqual(lookup(), FAILED)

    def test_php_verified_snapshot(self):
        shutil.copytree(ROOT / "clients/php", self.root / "clients/php")
        (self.root / "data/next.json").write_bytes(NEW)
        shutil.copy(ROOT / "test/catalog-pins.php", self.root)
        subprocess.run(["php", "catalog-pins.php"], cwd=self.root, check=True, timeout=10)
