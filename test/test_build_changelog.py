import json
from pathlib import Path
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest


ROOT = Path(__file__).resolve().parents[1]
BUILD = [sys.executable, "-B", "scripts/build_changelog.py"]


class ChangelogBuildTest(unittest.TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.repo = Path(tmp.name) / "repo"
        self.repo.mkdir()
        (self.repo / "scripts").mkdir()
        (self.repo / "data").mkdir()
        (self.repo / "api").mkdir()
        shutil.copy(ROOT / ".gitattributes", self.repo)
        for script in ("diff_catalog.py", "build_changelog.py", "catalog_format.py"):
            shutil.copy(ROOT / "scripts" / script, self.repo / "scripts")
        self.run_cli("git", "init", "-q")
        self.run_cli("git", "config", "user.name", "Changelog Test")
        self.run_cli("git", "config", "user.email", "test@example.org")
        self.catalog = self.repo / "data/catalog.json"
        self.previous = self.repo.parent / "previous.json"
        self.write_catalog("1.0.0")
        shutil.copy(self.catalog, self.previous)
        self.commit()
        self.write_catalog("2.0.0")
        self.report = self.repo / "api/changelogs/2.0.0.json"

    def run_cli(self, *args, cwd=None, check=True):
        return subprocess.run(args, cwd=cwd or self.repo, check=check, capture_output=True, timeout=10)

    def write_catalog(self, version):
        data = {"dataVersion": version, "entriesByScope": {}, "sources": [], "processors": []}
        self.catalog.write_bytes((json.dumps(data) + "\n").encode("utf-8"))

    def commit(self):
        self.run_cli("git", "add", ".")
        self.run_cli("git", "-c", "commit.gpgsign=false", "commit", "-qm", "catalog fixture")

    def test_uncommitted_version_pristine_clone_and_tampered_report(self):
        self.run_cli(*BUILD)
        expected = self.run_cli(sys.executable, "-B", "scripts/diff_catalog.py",
                                self.previous, self.catalog).stdout
        self.assertEqual(self.report.read_bytes(), expected)
        self.commit()
        clone = self.repo.parent / "clone"
        self.run_cli("git", "-c", "core.autocrlf=true", "clone", "--quiet", self.repo, clone)
        self.run_cli(*BUILD, "--check", cwd=clone)
        stale = expected.rstrip()
        self.report.write_bytes(stale)
        result = self.run_cli(*BUILD, "--check", check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"stale", result.stderr)
        self.assertEqual(self.report.read_bytes(), stale)
        self.report.write_bytes(expected)
        self.write_catalog("3.0.0")
        self.run_cli(*BUILD)
        self.assertEqual(self.report.read_bytes(), expected)
        new_report = json.loads((self.report.parent / "3.0.0.json").read_bytes())
        self.assertEqual(new_report["before"], json.loads(expected)["after"])

    def test_shallow_clone_requires_previous_snapshot(self):
        self.run_cli(*BUILD)
        self.commit()
        clone = self.repo.parent / "shallow"
        self.run_cli("git", "clone", "--quiet", "--depth=1", self.repo.as_uri(), clone)
        result = self.run_cli(*BUILD, "--check", cwd=clone, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"--before", result.stderr)
        self.run_cli(*BUILD, "--check", "--before", self.previous, cwd=clone)

    def test_source_export_preserves_existing_report(self):
        self.run_cli(*BUILD)
        expected = self.report.read_bytes()
        export = self.repo.parent / "export"
        shutil.copytree(self.repo, export, ignore=shutil.ignore_patterns(".git"))
        report = export / self.report.relative_to(self.repo)
        report.unlink()
        self.run_cli(*BUILD, "--before", self.previous, cwd=export)
        self.assertEqual(report.read_bytes(), expected)
        self.run_cli(*BUILD, "--before", self.previous, cwd=export)
        self.previous.write_bytes(self.previous.read_bytes() + b"\n")
        result = self.run_cli(*BUILD, "--before", self.previous, cwd=export, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"different bundled changelog", result.stderr)
        self.assertEqual(report.read_bytes(), expected)

    def test_reusing_an_earlier_version_preserves_its_report(self):
        self.run_cli(*BUILD)
        self.commit()
        original = self.report.read_bytes()
        self.write_catalog("3.0.0")
        self.run_cli(*BUILD)
        self.commit()
        self.write_catalog("2.0.0")
        result = self.run_cli(*BUILD, check=False)
        self.assertNotEqual(result.returncode, 0)
        self.assertIn(b"already has a different committed changelog", result.stderr)
        self.assertEqual(self.report.read_bytes(), original)

    def test_draft_revision_keeps_its_published_baseline(self):
        self.run_cli("git", "update-ref", "refs/remotes/origin/main", "HEAD")
        self.run_cli(*BUILD)
        original = json.loads(self.report.read_bytes())
        self.commit()
        self.catalog.write_bytes(self.catalog.read_bytes() + b"\n")
        self.run_cli(*BUILD)
        self.commit()
        self.run_cli(*BUILD, "--check")
        revised = json.loads(self.report.read_bytes())
        self.assertEqual(original["before"], revised["before"])
        self.assertNotEqual(original["after"]["sha256"], revised["after"]["sha256"])

    def test_rejects_same_version_with_different_historical_bytes(self):
        self.run_cli(*BUILD)
        self.commit()
        expected = self.report.read_bytes()
        self.catalog.write_bytes(self.catalog.read_bytes() + b"\n")
        for committed in (False, True):
            with self.subTest(committed=committed):
                if committed:
                    self.commit()
                result = self.run_cli(*BUILD, check=False)
                self.assertNotEqual(result.returncode, 0)
                self.assertIn(b"different bytes for dataVersion 2.0.0", result.stderr)
                self.assertEqual(self.report.read_bytes(), expected)


if __name__ == "__main__":
    unittest.main()
