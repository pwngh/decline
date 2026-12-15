"""Verify release bytes and both detached PQC signatures using pinned public keys."""

from __future__ import annotations

import argparse
from fnmatch import fnmatchcase
import hmac
import json
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

from release_manifest import (
    ARCHIVE_FORMATS, ATTESTATION_NAME, BUNDLE_FILES, SIGNATURE_FILES, attestation_digests,
)

# DER SubjectPublicKeyInfo headers from the standard encodings. This checks the
# actual key algorithm and parameter set instead of trusting signature labels.
SPKI_HEADERS = {
    "SLH-DSA-SHA2-128s": ("3030300b0609608648016503040314032100", 32),
    "ML-DSA-65": ("308207b2300b0609608648016503040312038207a100", 1952),
}


def _unique_object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"Duplicate attestation field: {key}")
        result[key] = value
    return result


def _verify_digests(bundle, payload):
    document = json.loads(payload, object_pairs_hook=_unique_object, parse_constant=_invalid_constant)
    if not isinstance(document, dict) or set(document) != {
        "formatVersion", "sourceCommit", "archives", "digests", "signatures",
    }:
        raise ValueError("Invalid attestation fields")
    if type(document["formatVersion"]) is not int or document["formatVersion"] != 1:
        raise ValueError("Unsupported attestation version")
    commit = document["sourceCommit"]
    if not isinstance(commit, str) or not re.fullmatch(r"(?:[0-9a-f]{40}|[0-9a-f]{64})", commit):
        raise ValueError("Invalid source commit")
    if document["signatures"] != SIGNATURE_FILES:
        raise ValueError("Both approved PQC signature algorithms are required")
    archives = document["archives"]
    if not isinstance(archives, dict) or archives.keys() != ARCHIVE_FORMATS.keys():
        raise ValueError("Expected all four release archive types")
    for kind, name in archives.items():
        if (not isinstance(name, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._+-]*", name)
                or not fnmatchcase(name, ARCHIVE_FORMATS[kind][0])):
            raise ValueError(f"Invalid {kind} archive name")
    expected = {*BUNDLE_FILES, *archives.values()}
    digests = document["digests"]
    if (len(expected) != len(BUNDLE_FILES) + len(ARCHIVE_FORMATS)
            or not isinstance(digests, dict) or digests.keys() != expected):
        raise ValueError("Unexpected attested file inventory")
    for name, declared in digests.items():
        actual = attestation_digests(bundle / name)
        if not isinstance(declared, dict) or declared.keys() != actual.keys() or any(
            not isinstance(declared[algorithm], str)
            or not re.fullmatch(r"[a-f0-9]+", declared[algorithm])
            or not hmac.compare_digest(declared[algorithm], digest)
            for algorithm, digest in actual.items()
        ):
            raise ValueError(f"Multi-hash digest mismatch: {name}")


def _invalid_constant(value):
    raise ValueError(f"Invalid JSON constant: {value}")


def _openssl(openssl, *arguments):
    result = subprocess.run(
        [openssl, *arguments], stdin=subprocess.DEVNULL, capture_output=True, check=False,
    )
    if result.returncode:
        raise ValueError(f"OpenSSL {arguments[0]} failed: {result.stderr.decode(errors='replace').strip()}")
    return result.stdout


def _public_key(openssl, algorithm, path, *, private=False):
    options = [] if private else ["-pubin"]
    data = _openssl(openssl, "pkey", *options, "-in", path, "-pubout", "-outform", "DER")
    header, key_size = SPKI_HEADERS[algorithm]
    prefix = bytes.fromhex(header)
    if not data.startswith(prefix) or len(data) != len(prefix) + key_size:
        raise ValueError(f"Expected a {algorithm} key")


def sign_attestation(bundle, keys, *, openssl="openssl"):
    """Generate both detached signatures for a staged release."""
    if keys.keys() != SIGNATURE_FILES.keys():
        raise ValueError("Both PQC signing keys are required")
    attestation = bundle / ATTESTATION_NAME
    _verify_digests(bundle, attestation.read_bytes())
    for algorithm, key in keys.items():
        _public_key(openssl, algorithm, key, private=True)
    with TemporaryDirectory(dir=bundle) as directory:
        staged = Path(directory)
        for algorithm, filename in SIGNATURE_FILES.items():
            _openssl(openssl, "pkeyutl", "-sign", "-inkey", keys[algorithm], "-in", attestation,
                     "-out", staged / filename)
        for filename in SIGNATURE_FILES.values():
            (staged / filename).replace(bundle / filename)


def verify_attestation(bundle, keys, *, openssl="openssl"):
    if keys.keys() != SIGNATURE_FILES.keys():
        raise ValueError("Both pinned PQC public keys are required")
    payload = (bundle / ATTESTATION_NAME).read_bytes()
    with TemporaryDirectory() as directory:
        attestation = Path(directory) / ATTESTATION_NAME
        attestation.write_bytes(payload)
        for algorithm, filename in SIGNATURE_FILES.items():
            # Use the same pinned key bytes for algorithm validation and verification.
            key = Path(directory) / f"{algorithm}.pem"
            key.write_bytes(keys[algorithm].read_bytes())
            _public_key(openssl, algorithm, key)
            _openssl(openssl, "pkeyutl", "-verify", "-pubin", "-inkey", key, "-in", attestation,
                     "-sigfile", bundle / filename)
        _verify_digests(bundle, payload)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("bundle", type=Path)
    parser.add_argument("--slh-key", type=Path, required=True, help="trusted SLH-DSA-SHA2-128s public key")
    parser.add_argument("--ml-key", type=Path, required=True, help="trusted ML-DSA-65 public key")
    parser.add_argument("--openssl", default="openssl")
    args = parser.parse_args()
    try:
        verify_attestation(args.bundle, {
            "SLH-DSA-SHA2-128s": args.slh_key, "ML-DSA-65": args.ml_key,
        }, openssl=args.openssl)
    except (OSError, ValueError) as exc:
        parser.exit(1, f"Attestation verification failed: {exc}\n")
