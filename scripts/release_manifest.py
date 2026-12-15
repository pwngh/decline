"""Describe the exact package archives that passed installation and fixture replay."""

from __future__ import annotations

import hashlib
import json
import re
import tarfile
import zipfile
from email.parser import BytesHeaderParser
from pathlib import Path
from shutil import copyfile

from release_cbom import make_cbom


ARCHIVE_FORMATS = {
    "npm": ("*.tgz", r"package/package\.json"),
    "sdist": ("*.tar.gz", r"[^/]+/PKG-INFO"),
    "wheel": ("*.whl", r"[^/]+\.dist-info/METADATA"),
    "composer": ("decline-composer.zip", r"composer\.json"),
}

SOURCE_FILES = ("data/catalog.json", "data/merchant-test-vectors.json", "THIRD_PARTY_NOTICES.md", "LICENSE")
BUNDLE_FILES = (*SOURCE_FILES, "manifest.json", "cbom.json")
SIGNATURE_FILES = {
    "SLH-DSA-SHA2-128s": "RELEASE_ATTESTATION.slh-dsa-sha2-128s.sig",
    "ML-DSA-65": "RELEASE_ATTESTATION.ml-dsa-65.sig",
}
ATTESTATION_NAME = "RELEASE_ATTESTATION.json"


def attestation_digests(path):
    sha384, sha3 = hashlib.sha384(), hashlib.sha3_512()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            sha384.update(chunk)
            sha3.update(chunk)
    return {"SHA-384": sha384.hexdigest(), "SHA3-512": sha3.hexdigest()}


def write_attestation(bundle, source_root, manifest):
    """Stage the source inputs and return the inventory covered by the attestation."""
    for name in SOURCE_FILES:
        target = bundle / name
        target.parent.mkdir(exist_ok=True)
        copyfile(source_root / name, target)
    archives = {kind: artifact["file"] for kind, artifact in manifest["artifacts"].items()}
    attestation = {
        "formatVersion": 1,
        "sourceCommit": manifest["sourceCommit"],
        "archives": archives,
        "digests": {name: attestation_digests(bundle / name)
                    for name in (*BUNDLE_FILES, *archives.values())},
        "signatures": SIGNATURE_FILES,
    }
    (bundle / ATTESTATION_NAME).write_text(
        json.dumps(attestation, indent=2, sort_keys=True) + "\n", encoding="utf-8",
    )
    return tuple(attestation["digests"])


def write_verification_zip(bundle, covered_files, version):
    """Preserve the paths needed by the verifier without sweeping up unrelated files."""
    if not re.fullmatch(r"[0-9][0-9A-Za-z.+-]*", version):
        raise ValueError("Invalid release version for verification archive")
    names = (*covered_files, ATTESTATION_NAME, *SIGNATURE_FILES.values())
    with zipfile.ZipFile(bundle / f"decline-{version}-verification.zip", "x") as archive:
        for name in sorted(names):
            info = zipfile.ZipInfo(name)  # Fixed timestamp regardless of the build host.
            info.create_system = 3
            info.external_attr = 0o100644 << 16
            archive.writestr(info, (bundle / name).read_bytes(), compress_type=zipfile.ZIP_DEFLATED)


def _one(items, label):
    if len(items) != 1:
        raise ValueError(f"Expected one {label}, found {len(items)}")
    return items[0]


def _metadata(path, pattern):
    def member(names):
        return _one([name for name in names if re.fullmatch(pattern, name)],
                    f"{pattern} member in {path.name}")

    if path.suffix in (".whl", ".zip"):
        with zipfile.ZipFile(path) as archive:
            return archive.read(member(archive.namelist()))
    with tarfile.open(path, "r:gz") as archive:
        info = archive.getmember(member(archive.getnames()))
        if not info.isfile():
            raise ValueError(f"Expected a regular metadata file at {info.name} in {path.name}")
        return archive.extractfile(info).read()


def _digest(data):
    return {"size": len(data), "sha256": hashlib.sha256(data).hexdigest()}


def make_manifest(bundle: Path, catalog_path: Path, commit: str, tags: list[str], *, source_date_epoch: int) -> dict:
    """Read distribution identity from the archives and fingerprint their unmodified bytes."""
    legal_names = ("LICENSE", "THIRD_PARTY_NOTICES.md")
    source_root = catalog_path.parent.parent
    legal = {name: _digest((source_root / name).read_bytes()) for name in legal_names}
    legal_roots = {"npm": r"package/", "sdist": r"[^/]+/", "wheel": r"[^/]+\.dist-info/licenses/", "composer": ""}
    artifacts = {}
    for kind, (glob, member) in ARCHIVE_FORMATS.items():
        path = _one(sorted(bundle.glob(glob)), f"{glob} archive in {bundle}")
        data = _metadata(path, member)
        for legal_name, digest in legal.items():
            if _digest(_metadata(path, legal_roots[kind] + re.escape(legal_name))) != digest:
                raise ValueError(f"{legal_name} in {path.name} differs from the source checkout")
        if kind in ("sdist", "wheel"):
            headers = BytesHeaderParser().parsebytes(data)
            name = _one(headers.get_all("Name", []), f"Name header in {path.name}")
            version = _one(headers.get_all("Version", []), f"Version header in {path.name}")
        else:
            package = json.loads(data)
            name = package["name"]
            version = package.get("version") if kind == "composer" else package["version"]
        if not isinstance(name, str) or not name.strip():
            raise ValueError(f"Missing package name in {path.name}")
        unversioned = kind == "composer" and version is None
        if not unversioned and not (isinstance(version, str) and version.strip()):
            raise ValueError(f"Invalid package version in {path.name}")
        artifacts[kind] = {"file": path.name, "name": name, "version": version, **_digest(path.read_bytes())}

    for key in ("name", "version"):
        if artifacts["sdist"][key] != artifacts["wheel"][key]:
            raise ValueError(f"Python sdist and wheel disagree on package {key}")
    expected = {item["file"] for item in artifacts.values()}
    extra = sorted(path.name for path in bundle.iterdir() if path.name not in expected)
    if extra:
        raise ValueError("Unexpected files in archive bundle: " + ", ".join(extra))

    catalog = catalog_path.read_bytes()
    return {
        "formatVersion": 1,
        "sourceDateEpoch": source_date_epoch,
        "sourceCommit": commit,
        "tags": sorted(tags),
        "catalog": {"dataVersion": json.loads(catalog)["dataVersion"], **_digest(catalog)},
        "legalFiles": legal,
        "artifacts": artifacts,
    }
