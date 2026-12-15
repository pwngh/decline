"""Keep the four installed and tested client archives from one Git commit."""

import argparse
from contextlib import suppress
import json
import os
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory

from release_manifest import make_cbom, make_manifest, write_attestation, write_verification_zip
from verify_attestation import sign_attestation


ROOT = Path(__file__).resolve().parents[1]


def git(directory, *arguments, env=None, umask=-1):
    command = ["git", "-C", directory, "-c", "core.hooksPath=" + os.devnull, *arguments]
    return subprocess.check_output(command, env=env, text=True, umask=umask).removesuffix("\n")


def release_epoch(value):
    """Read a nonnegative Unix timestamp representable in a gzip header."""
    if not value.isascii() or not value.isdecimal() or int(value) > 0xFFFFFFFF:
        raise ValueError("SOURCE_DATE_EPOCH must be an integer between 0 and 4294967295")
    return int(value)


def build(destination, *, check_types=False, signing_keys=None, openssl="openssl"):
    # Keep the last component as supplied, so dangling symlinks count as existing paths.
    destination = destination.parent.resolve() / destination.name
    if os.path.lexists(destination):
        raise FileExistsError(f"Choose a new output directory: {destination}")
    env = os.environ.copy()
    for key in git(ROOT, "rev-parse", "--local-env-vars").split("\n"):
        env.pop(key, None)
    env["GIT_ATTR_NOSYSTEM"] = "1"
    commit = git(ROOT, "rev-parse", "--verify", "HEAD^{commit}", env=env)
    tag_names = git(ROOT, "tag", "--points-at", commit, "--format=%(refname:strip=2)", env=env)
    tags = tag_names.split("\n") if tag_names else []
    stamp = release_epoch(env.get("SOURCE_DATE_EPOCH", git(ROOT, "log", "-1", "--no-show-signature",
                                                          "--format=%ct", commit, env=env)))
    env["SOURCE_DATE_EPOCH"] = str(stamp)
    destination.parent.mkdir(parents=True, exist_ok=True)

    with TemporaryDirectory(dir=destination.parent) as work:
        checkout = Path(work) / "source"
        bundle = Path(work) / "artifacts"
        git(ROOT, "init", "--quiet", "--template=", checkout, env=env)
        git(checkout, "fetch", "--quiet", "--no-tags", ROOT, commit, env=env)
        git(checkout, "-c", "core.autocrlf=false", "-c", "core.eol=lf", "-c", "core.attributesFile=" + os.devnull,
            "checkout", "--quiet", "--detach", commit, env=env, umask=0o022 if os.name == "posix" else -1)

        # Composer records each file's checkout permissions and local modification time.
        zip_stamp = max(stamp, 315532800)  # ZIP timestamps begin on 1980-01-01 UTC.
        tracked = subprocess.check_output(["git", "-C", checkout, "ls-files", "-z"], env=env)
        for name in tracked.split(b"\0")[:-1]:
            os.utime(checkout / os.fsdecode(name), (zip_stamp, zip_stamp), follow_symlinks=False)
        installer = ["bash", "test/install-clients.sh"]
        if check_types:
            installer.append("--types")
        subprocess.run(
            [*installer, "--artifacts", str(bundle)],
            cwd=checkout, env={**env, "TZ": "UTC"}, check=True,
        )
        manifest = make_manifest(bundle, checkout / "data/catalog.json", commit, tags, source_date_epoch=stamp)
        (bundle / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        (bundle / "cbom.json").write_text(json.dumps(make_cbom(checkout), indent=2) + "\n", encoding="utf-8")
        covered_files = write_attestation(bundle, checkout, manifest)
        if signing_keys is not None:
            sign_attestation(bundle, signing_keys, openssl=openssl)
            write_verification_zip(bundle, covered_files, manifest["artifacts"]["npm"]["version"])
        if os.name == "nt":
            # On Windows rename already refuses every existing destination.
            bundle.rename(destination)
        else:
            destination.mkdir()
            try:
                bundle.rename(destination)
            except OSError:
                with suppress(OSError):
                    destination.rmdir()
                raise
    print(f"Tested artifacts and release attestation: {destination}")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("destination", type=Path, help="a new output directory")
    parser.add_argument("--types", action="store_true", help="also check installed TypeScript, Python and PHP types")
    parser.add_argument("--slh-key", type=Path, help="SLH-DSA-SHA2-128s private key")
    parser.add_argument("--ml-key", type=Path, help="ML-DSA-65 private key")
    parser.add_argument("--openssl", default="openssl", help="OpenSSL executable with PQC support")
    try:
        args = parser.parse_args()
        if (args.slh_key is None) != (args.ml_key is None):
            parser.error("both signing keys are required")
        keys = None if args.slh_key is None else {
            "SLH-DSA-SHA2-128s": args.slh_key, "ML-DSA-65": args.ml_key,
        }
        build(args.destination, check_types=args.types, signing_keys=keys, openssl=args.openssl)
    except (OSError, ValueError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Release bundle failed: {exc}\n")
