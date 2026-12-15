import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from release_manifest import (
    ATTESTATION_NAME, SIGNATURE_FILES, SOURCE_FILES, write_attestation, write_verification_zip,
)
from verify_attestation import _verify_digests, sign_attestation, verify_attestation


class ReleaseAttestationTest(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.root = Path(work.name)
        self.bundle = self.root / "bundle"
        self.bundle.mkdir()
        for name in SOURCE_FILES:
            source = self.root / name
            source.parent.mkdir(exist_ok=True)
            source.write_bytes(name.encode())
        archives = dict(npm="decline.tgz", wheel="decline.whl", sdist="decline.tar.gz",
                        composer="decline-composer.zip")
        for name in (*archives.values(), "manifest.json", "cbom.json"):
            (self.bundle / name).write_bytes(name.encode())
        self.covered_files = write_attestation(self.bundle, self.root, {
            "sourceCommit": "a" * 40,
            "artifacts": {kind: {"file": name} for kind, name in archives.items()},
        })
        self.document = json.loads((self.bundle / ATTESTATION_NAME).read_bytes())

    def verify_digests(self):
        _verify_digests(self.bundle, json.dumps(self.document).encode())

    def test_all_release_files_and_both_digests(self):
        self.verify_digests()
        self.assertEqual(set(self.document["digests"]), {
            "data/catalog.json", "data/merchant-test-vectors.json", "THIRD_PARTY_NOTICES.md",
            "LICENSE", "decline.tgz", "decline.whl", "decline.tar.gz", "decline-composer.zip",
            "manifest.json", "cbom.json",
        })
        for name, digests in self.document["digests"].items():
            for algorithm, digest in digests.items():
                with self.subTest(file=name, algorithm=algorithm):
                    digests[algorithm] = "0" * len(digest)
                    with self.assertRaisesRegex(ValueError, "digest mismatch"):
                        self.verify_digests()
                    digests[algorithm] = digest
        self.document["digests"]["LICENSE"].pop("SHA-384")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            self.verify_digests()

    def test_metadata_is_mandatory(self):
        for name in ("manifest.json", "cbom.json"):
            with self.subTest(file=name):
                digest = self.document["digests"].pop(name)
                with self.assertRaisesRegex(ValueError, "inventory"):
                    self.verify_digests()
                self.document["digests"][name] = digest

    def test_download_layout_and_tamper_detection(self):
        for name in SIGNATURE_FILES.values():
            (self.bundle / name).write_bytes(b"signature fixture")
        (self.bundle / "unrelated").write_text("excluded")
        with self.assertRaisesRegex(ValueError, "Invalid release version"):
            write_verification_zip(self.bundle, self.covered_files, "1/../../escape")
        write_verification_zip(self.bundle, self.covered_files, "2.0.0-dev.1")
        download = self.root / "download"
        with zipfile.ZipFile(self.bundle / "decline-2.0.0-dev.1-verification.zip") as archive:
            self.assertCountEqual(archive.namelist(), [
                *self.document["digests"], ATTESTATION_NAME, *SIGNATURE_FILES.values(),
            ])
            archive.extractall(download)
        for name in SIGNATURE_FILES.values():
            self.assertEqual((download / name).read_bytes(), b"signature fixture")
        payload = (download / ATTESTATION_NAME).read_bytes()
        _verify_digests(download, payload)
        for name in self.document["digests"]:
            with self.subTest(file=name):
                path = download / name
                original = path.read_bytes()
                path.write_bytes(original + b"!")
                with self.assertRaisesRegex(ValueError, "digest mismatch"):
                    _verify_digests(download, payload)
                path.write_bytes(original)

    def test_reject_algorithm_downgrades(self):
        for algorithm in SIGNATURE_FILES:
            for legacy in (None, "RSA", "ECDSA", "Ed25519"):
                with self.subTest(algorithm=algorithm, legacy=legacy):
                    signatures = dict(SIGNATURE_FILES)
                    filename = signatures.pop(algorithm)
                    if legacy:
                        signatures[legacy] = filename
                    self.document["signatures"] = signatures
                    with self.assertRaisesRegex(ValueError, "Both approved PQC"):
                        self.verify_digests()

    def test_reject_duplicate_fields_and_unsafe_archive_names(self):
        with self.assertRaisesRegex(ValueError, "Duplicate"):
            _verify_digests(self.bundle, b'{"signatures":{},"signatures":{}}')
        self.document["archives"]["npm"] = "../decline.tgz"
        with self.assertRaisesRegex(ValueError, "Invalid npm archive"):
            self.verify_digests()

    def test_real_signatures_and_pinned_algorithms(self):
        openssl = shutil.which("openssl")
        if openssl is None:
            self.skipTest("requires OpenSSL with both PQC algorithms")
        supported = subprocess.check_output([openssl, "list", "-signature-algorithms"], text=True)
        if not all(algorithm.lower() in supported.lower() for algorithm in SIGNATURE_FILES):
            self.skipTest("requires OpenSSL with both PQC algorithms")
        private, public = {}, {}
        for algorithm in SIGNATURE_FILES:
            private[algorithm] = self.root / f"{algorithm}.key"
            public[algorithm] = self.root / f"{algorithm}.pub"
            subprocess.run([openssl, "genpkey", "-algorithm", algorithm, "-out", private[algorithm]], check=True)
            subprocess.run([openssl, "pkey", "-in", private[algorithm], "-pubout", "-out", public[algorithm]], check=True)
        sign_attestation(self.bundle, private, openssl=openssl)
        verify_attestation(self.bundle, public, openssl=openssl)
        slh, ml = SIGNATURE_FILES
        with self.assertRaisesRegex(ValueError, "Expected a SLH-DSA"):
            verify_attestation(self.bundle, {slh: public[ml], ml: public[ml]}, openssl=openssl)
        signature = self.bundle / SIGNATURE_FILES[ml]
        original = signature.read_bytes()
        signature.unlink()
        with self.assertRaisesRegex(ValueError, "pkeyutl failed"):
            verify_attestation(self.bundle, public, openssl=openssl)
        signature.write_bytes(original)
        (self.bundle / "LICENSE").write_bytes(b"modified")
        with self.assertRaisesRegex(ValueError, "digest mismatch"):
            verify_attestation(self.bundle, public, openssl=openssl)
