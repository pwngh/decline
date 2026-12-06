"""Keep the four installed and tested client archives from one Git commit."""

import argparse
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from release_manifest import make_manifest


ROOT = Path(__file__).resolve().parents[1]


def git(directory, *arguments):
    return subprocess.check_output(["git", "-C", directory, *arguments], text=True).strip()


def build(destination):
    # Keep the last component as supplied, so dangling symlinks count as existing paths.
    destination = destination.parent.resolve() / destination.name
    if os.path.lexists(destination):
        raise FileExistsError(f"Choose a new output directory: {destination}")
    commit = git(ROOT, "rev-parse", "--verify", "HEAD^{commit}")
    tags = git(ROOT, "tag", "--points-at", commit).splitlines()
    destination.parent.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(dir=destination.parent) as work:
        checkout = Path(work) / "source"
        bundle = Path(work) / "artifacts"
        git(ROOT, "init", "--quiet", checkout)
        git(checkout, "fetch", "--quiet", "--no-tags", ROOT, commit)
        git(checkout, "checkout", "--quiet", "--detach", commit)
        subprocess.run(
            ["bash", "test/install-clients.sh", "--artifacts", str(bundle)],
            cwd=checkout, check=True,
        )
        manifest = make_manifest(bundle, checkout / "data/catalog.json", commit, tags)
        (bundle / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        if os.path.lexists(destination):
            raise FileExistsError(f"Output directory already exists: {destination}")
        bundle.rename(destination)
    print(f"Tested artifacts and manifest: {destination}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="a new output directory")
    try:
        build(parser.parse_args().destination)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Release bundle failed: {exc}\n")
