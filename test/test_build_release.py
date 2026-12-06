"""Exercise release staging and publication using a disposable Git checkout."""

import json
import os
from pathlib import Path
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
import zipfile
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import build_release


class BuildReleaseTests(unittest.TestCase):
    def setUp(self):
        scratch = tempfile.TemporaryDirectory()
        self.addCleanup(scratch.cleanup)
        self.root = Path(scratch.name).resolve()
        self.repo = self.root / "source"
        self.repo.mkdir()
        self.destination = self.root / "release"

        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
        env.update(GIT_CONFIG_GLOBAL=str(self.root / "gitconfig"), GIT_CONFIG_NOSYSTEM="1")
        self.enter_patch(patch.dict(os.environ, env, clear=True))
        self.enter_patch(patch.object(build_release, "ROOT", self.repo))
        self.git("init", "-q", "-b", "fixture")
        (self.repo / "test").mkdir()
        (self.repo / "data").mkdir()
        (self.repo / "data/catalog.json").write_text("committed\n")
        (self.repo / "test/install-clients.sh").write_text(
            'set -eu\nmkdir "$2"\ncp data/catalog.json "$2/observed"\n'
            'git rev-parse --show-toplevel > "$2/worktree"\n'
        )
        self.git("add", ".")
        self.git("-c", "user.name=Release Test", "-c", "user.email=test@example.org",
                 "commit", "-qm", "fixture")

        def manifest(bundle, catalog, commit, tags, *, source_date_epoch):
            self.assertEqual((bundle / "observed").read_text(), "committed\n")
            self.assertNotEqual(Path((bundle / "worktree").read_text().strip()), self.repo)
            return {"commit": commit, "tags": tags, "sourceDateEpoch": source_date_epoch}

        self.enter_patch(patch.object(build_release, "make_manifest", manifest))
        self.enter_patch(patch.object(build_release, "write_attestation"))
        self.enter_patch(patch.object(build_release, "make_cbom", return_value={}))

    def enter_patch(self, context):
        context.start()
        self.addCleanup(context.stop)

    def git(self, *args):
        return subprocess.check_output(["git", "-C", self.repo, *args], text=True).rstrip("\n")

    def build(self):
        build_release.build(self.destination)
        return json.loads((self.destination / "manifest.json").read_text())

    def test_hook_environment_leaves_caller_worktree_and_index_untouched(self):
        head = self.git("rev-parse", "HEAD")
        tracked = self.repo / "data/catalog.json"
        tracked.write_text("staged\n")
        self.git("add", "data/catalog.json")
        tracked.write_text("worktree\n")
        with patch.dict(os.environ, {
            "GIT_DIR": str(self.repo / ".git"),
            "GIT_WORK_TREE": str(self.repo),
            "GIT_INDEX_FILE": str(self.repo / ".git/index"),
        }):
            self.assertEqual(self.build()["commit"], head)
        self.assertEqual(self.git("symbolic-ref", "HEAD"), "refs/heads/fixture")
        self.assertEqual(self.git("rev-parse", "HEAD"), head)
        self.assertEqual(self.git("show", ":data/catalog.json"), "staged")
        self.assertEqual(tracked.read_text(), "worktree\n")

    def test_global_checkout_hook_does_not_modify_staged_sources(self):
        hooks = self.root / "hooks"
        hooks.mkdir()
        hook = hooks / "post-checkout"
        hook.write_text("#!/bin/sh\necho hook-marked > data/catalog.json\n")
        hook.chmod(0o755)
        self.git("config", "--global", "core.hooksPath", str(hooks))
        self.build()

    def test_tag_keeps_unicode_line_separator_and_spaces(self):
        tag = "\u00a0local\u2028tag\u00a0"
        self.git("tag", tag)
        self.assertEqual(self.build()["tags"], [tag])

    @unittest.skipUnless(os.name == "posix" and shutil.which("composer"), "needs Composer and POSIX modes")
    def test_composer_archives_match_across_timezones_and_umasks(self):
        binary = self.repo / "bin" / "command with spaces"
        binary.parent.mkdir()
        binary.write_text("#!/bin/sh\necho fixture\n")
        binary.chmod(0o751)
        original = binary.stat()
        (self.repo / "composer.json").write_text('{"name":"example/fixture","description":"Fixture"}')
        with (self.repo / "test/install-clients.sh").open("a") as script:
            script.write('composer archive --format=zip --file=decline-composer --dir="$2" --no-interaction\n')
        self.git("add", ".")
        with patch.dict(os.environ, {"GIT_COMMITTER_DATE": "2002-07-11T15:42:30Z"}):
            self.git("-c", "user.name=Release Test", "-c", "user.email=test@example.org", "commit", "-qm", "CLI")

        archives = []
        stamp = "1700000100"
        for zone, mask in (("Pacific/Auckland", 0o077), ("America/Los_Angeles", 0o022)):
            self.destination = self.root / f"release {mask}"
            previous = os.umask(mask)
            try:
                with patch.dict(os.environ, {"TZ": zone, "SOURCE_DATE_EPOCH": stamp,
                                             "COMPOSER_HOME": str(self.root / "composer"),
                                             "COMPOSER_DISABLE_NETWORK": "1"}):
                    self.assertEqual(self.build()["sourceDateEpoch"], int(stamp))
            finally:
                os.umask(previous)
            archive = self.destination / "decline-composer.zip"
            with zipfile.ZipFile(archive) as dist:
                entry = dist.getinfo("bin/command with spaces")
                self.assertEqual(stat.S_IMODE(entry.external_attr >> 16), 0o755)
                self.assertEqual(entry.date_time, (2023, 11, 14, 22, 15, 0))
            archives.append(archive.read_bytes())

        self.assertEqual(archives[0], archives[1])
        self.assertEqual(binary.stat().st_mode, original.st_mode)
        self.assertEqual(binary.stat().st_mtime_ns, original.st_mtime_ns)

    def test_competing_empty_destination_keeps_its_identity(self):
        original_mkdir, original_rename = os.mkdir, os.rename
        occupied = []

        def compete(path):
            if path == self.destination and not occupied:
                original_mkdir(self.destination)
                occupied.append(self.destination.stat())

        def mkdir(path, *args, **kwargs):
            compete(Path(path))
            return original_mkdir(path, *args, **kwargs)

        def rename(source, destination, *args, **kwargs):
            compete(Path(destination))
            return original_rename(source, destination, *args, **kwargs)

        # Win the race just as the publisher claims or renames its output.
        with patch.object(os, "mkdir", mkdir), patch.object(os, "rename", rename):
            with self.assertRaises(FileExistsError):
                self.build()
        self.assertTrue(os.path.samestat(occupied[0], self.destination.stat()))
        self.assertEqual(list(self.destination.iterdir()), [])
