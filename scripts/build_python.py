"""Build Decline's wheel and sdist with the Python standard library."""

import base64
import csv
import gzip
import hashlib
import io
import json
import tarfile
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
RELEASE = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))
VERSION = RELEASE["version"].replace("-dev.", ".dev")
DISTRIBUTION = f"decline-{VERSION}"
DIST_INFO = f"{DISTRIBUTION}.dist-info"


def _licenses():
    yield Path("LICENSE")
    yield Path("THIRD_PARTY_NOTICES.md")
    for path in sorted((ROOT / "licenses").rglob("*")):
        if path.is_file() and not path.name.startswith("."):
            yield path.relative_to(ROOT)


def _metadata():
    headers = [
        "Metadata-Version: 2.4",
        "License-Expression: MIT",
        "Name: decline",
        f"Version: {VERSION}",
        "Summary: Look up payment processor responses locally",
        "Requires-Python: >=3.8",
        "Project-URL: Source, https://github.com/pwngh/decline",
    ]
    headers.extend(f"License-File: {path.as_posix()}" for path in _licenses())
    return ("\n".join(headers) + "\n\n").encode()


def _client_files():
    """Map checkout paths to their paths inside the installed package."""
    client = Path("clients/python")
    yield client / "decline.py", "decline/__init__.py"
    for name in ("__init__.pyi", "_types.py", "py.typed"):
        yield client / "decline" / name, f"decline/{name}"
    for path in sorted((ROOT / client / "_decline_responses").glob("*.py")):
        destination = Path("decline") / path.relative_to(ROOT / client)
        yield path.relative_to(ROOT), destination.as_posix()
    yield Path("data/merchant-test-vectors.json"), "decline/merchant-test-vectors.json"
    yield Path("data/catalog.json"), "decline/catalog.json"
    yield Path("clients/operations.json"), "decline/operations.json"
    yield Path("clients/customer-text.json"), "decline/customer-text.json"
    yield Path("clients/decision-context.json"), "decline/decision-context.json"


def _wheel_contents():
    for source, destination in _client_files():
        yield destination, (ROOT / source).read_bytes()
    for path in _licenses():
        destination = f"{DIST_INFO}/licenses/{path.as_posix()}"
        yield destination, (ROOT / path).read_bytes()
    yield f"{DIST_INFO}/METADATA", _metadata()
    yield f"{DIST_INFO}/WHEEL", (
        b"Wheel-Version: 1.0\nGenerator: decline\n"
        b"Root-Is-Purelib: true\nTag: py3-none-any\n"
    )


def _write_member(archive, name, data):
    member = zipfile.ZipInfo(name)  # Fixed timestamp for reproducible wheels.
    member.create_system = 3
    member.external_attr = 0o100644 << 16
    archive.writestr(member, data, zipfile.ZIP_DEFLATED)


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    filename = f"{DISTRIBUTION}-py3-none-any.whl"
    record = io.StringIO(newline="")
    rows = csv.writer(record, lineterminator="\n")
    with zipfile.ZipFile(Path(wheel_directory) / filename, "w") as archive:
        for name, data in _wheel_contents():
            _write_member(archive, name, data)
            digest = hashlib.sha256(data).digest()
            checksum = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            rows.writerow([name, f"sha256={checksum}", len(data)])
        name = f"{DIST_INFO}/RECORD"
        rows.writerow([name, "", ""])
        _write_member(archive, name, record.getvalue())
    return filename


def build_sdist(sdist_directory, config_settings=None):
    filename = f"{DISTRIBUTION}.tar.gz"
    sources = [path for path, _ in _client_files()]
    sources.extend(_licenses())
    sources.extend([
        Path("package.json"),
        Path("pyproject.toml"),
        Path("scripts/build_python.py"),
    ])
    contents = [
        (path.as_posix(), (ROOT / path).read_bytes()) for path in sources
    ]
    contents.append(("PKG-INFO", _metadata()))
    with gzip.GzipFile(Path(sdist_directory) / filename, "wb", mtime=0) as gz:
        with tarfile.open(fileobj=gz, mode="w") as tar:
            for name, data in contents:
                member = tarfile.TarInfo(f"{DISTRIBUTION}/{name}")
                member.size = len(data)
                tar.addfile(member, io.BytesIO(data))
    return filename
