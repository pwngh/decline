import json
import shutil
import subprocess
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from release_manifest import ATTESTATION_NAME, SIGNATURE_FILES, SOURCE_FILES, write_attestation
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
        for name in archives.values():
            (self.bundle / name).write_bytes(name.encode())
        write_attestation(self.bundle, self.root, {
            "sourceCommit": "a" * 40,
            "artifacts": {kind: {"file": name} for kind, name in archives.items()},
        })
        self.document = json.loads((self.bundle / ATTESTATION_NAME).read_bytes())

    def verify_digests(self):
        _verify_digests(self.bundle, json.dumps(self.document).encode())

    def test_all_release_files_and_both_digests(self):
        self.verify_digests()
        self.assertEqual(len(self.document["digests"]), 8)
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
