"""The release record describes metadata and bytes in the four retained archives."""

import hashlib
import io
import json
import sys
import tarfile
import tempfile
import unittest
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from release_manifest import make_manifest


def tar(path, name, data):
    with tarfile.open(path, "w:gz") as archive:
        prefix = name.split("/", 1)[0]
        for member, content in ((name, data), (prefix + "/LICENSE", b"license"),
                                (prefix + "/THIRD_PARTY_NOTICES.md", b"notices")):
            info = tarfile.TarInfo(member)
            info.size = len(content)
            archive.addfile(info, io.BytesIO(content))


def zip_member(path, name, data):
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(name, data)
        prefix = name.split("/", 1)[0] + "/licenses/" if "/" in name else ""
        archive.writestr(prefix + "LICENSE", b"license")
        archive.writestr(prefix + "THIRD_PARTY_NOTICES.md", b"notices")


class ReleaseManifestTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.bundle = Path(temp.name) / "artifacts"
        self.bundle.mkdir()
        self.catalog = Path(temp.name) / "data" / "catalog.json"
        self.catalog.parent.mkdir()
        (self.catalog.parent.parent / "LICENSE").write_bytes(b"license")
        (self.catalog.parent.parent / "THIRD_PARTY_NOTICES.md").write_bytes(b"notices")
        self.catalog.write_bytes(b'{"dataVersion":"5.1.0","entriesByScope":{},"sources":[],"processors":[]}\n')
        self.commit = "4" * 40
        metadata = b"Metadata-Version: 2.4\nName: decline\nVersion: 2.0.0.dev1\n"
        tar(self.bundle / "node.tgz", "package/package.json",
            b'{"name":"@example/decline","version":"2.0.0-dev.1"}')
        tar(self.bundle / "source.tar.gz", "decline-2.0.0.dev1/PKG-INFO", metadata)
        self.wheel = self.bundle / "release.whl"
        zip_member(self.wheel, "decline-2.0.0.dev1.dist-info/METADATA", metadata)
        self.composer = self.bundle / "decline-composer.zip"
        zip_member(self.composer, "composer.json", '{"name":"pwngh/decline"}')

    def manifest(self):
        return make_manifest(self.bundle, self.catalog, self.commit, ["v2", "stable"], source_date_epoch=1600000000)

    def test_records_package_identity_and_hash_of_each_file(self):
        result = self.manifest()
        self.assertEqual(result["sourceCommit"], self.commit)
        self.assertEqual(result["sourceDateEpoch"], 1600000000)
        for name, data in (("LICENSE", b"license"), ("THIRD_PARTY_NOTICES.md", b"notices")):
            self.assertEqual(result["legalFiles"][name], {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()})
        self.assertEqual(result["tags"], ["stable", "v2"])
        self.assertEqual(result["catalog"], {
            "dataVersion": "5.1.0", "size": self.catalog.stat().st_size,
            "sha256": hashlib.sha256(self.catalog.read_bytes()).hexdigest(),
        })
        expected = {
            "npm": ("node.tgz", "@example/decline", "2.0.0-dev.1"),
            "sdist": ("source.tar.gz", "decline", "2.0.0.dev1"),
            "wheel": ("release.whl", "decline", "2.0.0.dev1"),
            "composer": ("decline-composer.zip", "pwngh/decline", None),
        }
        self.assertEqual(result["artifacts"].keys(), expected.keys())
        for kind, (filename, name, version) in expected.items():
            file = self.bundle / filename
            self.assertEqual(result["artifacts"][kind], {
                "file": filename, "name": name, "version": version,
                "size": file.stat().st_size, "sha256": hashlib.sha256(file.read_bytes()).hexdigest(),
            })

    def test_rejects_archive_with_different_license_bytes(self):
        with zipfile.ZipFile(self.composer, "w") as archive:
            archive.writestr("composer.json", '{"name":"pwngh/decline"}')
            archive.writestr("LICENSE", "unexpected")
            archive.writestr("THIRD_PARTY_NOTICES.md", "notices")
        with self.assertRaisesRegex(ValueError, "LICENSE.*differs"):
            self.manifest()

    def test_composer_version_when_declared(self):
        zip_member(self.composer, "composer.json", json.dumps({"name": "pwngh/decline", "version": "2.0.0"}))
        self.assertEqual(self.manifest()["artifacts"]["composer"]["version"], "2.0.0")

    def test_mismatched_python_identity(self):
        for key, identity in (("version", "Name: decline\nVersion: 9"), ("name", "Name: other\nVersion: 2.0.0.dev1")):
            with self.subTest(key=key):
                zip_member(self.wheel, "x.dist-info/METADATA", identity)
                with self.assertRaisesRegex(ValueError, f"disagree on package {key}"):
                    self.manifest()

    def test_missing_or_ambiguous_archive(self):
        second = self.bundle / "second.whl"
        second.write_bytes(self.wheel.read_bytes())
        with self.assertRaisesRegex(ValueError, r"\.whl archive .*found 2"):
            self.manifest()
        self.wheel.unlink()
        second.unlink()
        with self.assertRaisesRegex(ValueError, r"\.whl archive .*found 0"):
            self.manifest()
