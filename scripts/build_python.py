"""Build Decline's wheel and sdist with the Python standard library."""

import base64
import csv
import gzip
import hashlib
import io
import json
import os
import tarfile
import time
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
        f"Summary: {RELEASE['description']}",
        f"Keywords: {','.join(RELEASE['keywords'])}",
        "Requires-Python: >=3.8",
        f"Project-URL: Documentation, {RELEASE['homepage']}",
        "Project-URL: Source, https://github.com/pwngh/decline",
        f"Project-URL: Issues, {RELEASE['bugs']}",
        "Description-Content-Type: text/markdown",
    ]
    headers.extend(f"License-File: {path.as_posix()}" for path in _licenses())
    # The README after the headers is the project page on PyPI.
    return ("\n".join(headers) + "\n\n").encode() + (ROOT / "README.md").read_bytes()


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


def _source_date_epoch():
    value = os.environ.get("SOURCE_DATE_EPOCH", "0")
    if not value.isascii() or not value.isdecimal() or int(value) > 0xFFFFFFFF:
        raise ValueError("SOURCE_DATE_EPOCH must be an integer between 0 and 4294967295")
    return int(value)


def _write_member(archive, name, data, timestamp):
    member = zipfile.ZipInfo(name, timestamp)
    member.create_system = 3
    member.external_attr = 0o100644 << 16
    archive.writestr(member, data, zipfile.ZIP_DEFLATED)


def build_wheel(wheel_directory, config_settings=None, metadata_directory=None):
    filename = f"{DISTRIBUTION}-py3-none-any.whl"
    timestamp = time.gmtime(max(_source_date_epoch(), 315532800))[:6]
    record = io.StringIO(newline="")
    rows = csv.writer(record, lineterminator="\n")
    with zipfile.ZipFile(Path(wheel_directory) / filename, "w") as archive:
        for name, data in _wheel_contents():
            _write_member(archive, name, data, timestamp)
            digest = hashlib.sha256(data).digest()
            checksum = base64.urlsafe_b64encode(digest).rstrip(b"=").decode()
            rows.writerow([name, f"sha256={checksum}", len(data)])
        name = f"{DIST_INFO}/RECORD"
        rows.writerow([name, "", ""])
        _write_member(archive, name, record.getvalue(), timestamp)
    return filename


class _SourceFile(tarfile.TarInfo):
    def tobuf(self, *args, **kwargs):
        # Python 3.8 writes octal zeros in unused device fields on regular files.
        # Normalize the file header and, for long paths, the leading PAX header.
        blocks = bytearray(super().tobuf(*args, **kwargs))
        for offset in {0, len(blocks) - tarfile.BLOCKSIZE}:
            header = memoryview(blocks)[offset:offset + tarfile.BLOCKSIZE]
            header[329:345] = bytes(16)
            header[148:156] = b" " * 8
            header[148:156] = b"%06o\0 " % sum(header)
        return bytes(blocks)


def build_sdist(sdist_directory, config_settings=None):
    filename = f"{DISTRIBUTION}.tar.gz"
    sources = [path for path, _ in _client_files()]
    sources.extend(_licenses())
    sources.extend([
        Path("README.md"),
        Path("package.json"),
        Path("pyproject.toml"),
        Path("scripts/build_python.py"),
    ])
    contents = [
        (path.as_posix(), (ROOT / path).read_bytes()) for path in sources
    ]
    contents.append(("PKG-INFO", _metadata()))
    stamp = _source_date_epoch()
    with (Path(sdist_directory) / filename).open("wb") as out, \
            gzip.GzipFile(filename="", mode="wb", fileobj=out, mtime=stamp, compresslevel=9) as gz:
        with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for name, data in contents:
                member = _SourceFile(f"{DISTRIBUTION}/{name}")
                member.size = len(data)
                member.mtime = stamp
                tar.addfile(member, io.BytesIO(data))
    return filename
