"""Inventory cryptography selected by the shipped source and release tools."""

from pathlib import Path
import re


LEGACY = re.compile(
    r"\b(?:md5|sha[-_ ]?1|rsa\d*|ecdsa|ed25519|(?:3|triple[-_ ]?)?des|rc4|arcfour)\b"
    r"|\b(?:math\.random|random\.random|math\.srand|mt_rand|srand|lcg|xorshift\d*|"
    r"mersenne[-_ ]twister|seedrandom|pseudo[-_ ]?random|prng)\b"
    r"|\b(?:rand|random|lcg_value)\s*\(",
    re.IGNORECASE,
)
SOURCE_SUFFIXES = {".mjs", ".js", ".cjs", ".py", ".php"}
RELEASE_SOURCES = ("scripts/release_manifest.py", "scripts/verify_attestation.py")
ASSETS = {
    "SHA-256": ("hash", "256", r"\bsha[-_]?256\b"),
    "SHA-384": ("hash", "384", r"\bsha[-_]?384\b"),
    "SHA3-512": ("hash", "512", r"\bsha3[-_]?512\b"),
    "SLH-DSA-SHA2-128s": ("signature", "SHA2-128s", r"\bSLH-DSA-SHA2-128s\b"),
    "ML-DSA-65": ("signature", "65", r"\bML-DSA-65\b"),
    "Constant-time digest comparison": (
        "other", None, r"\b(?:timingSafeEqual|compare_digest|hash_equals)\b",
    ),
}
TLS_FLOOR = re.compile(r'TLSv1[._]3|TLSVersion\.TLSv1_3')


def make_cbom(root: Path):
    """Return deterministic CycloneDX 1.6 with a source reference for each use."""
    examples = sorted(p for p in (root / "examples").glob("*/*") if p.suffix in SOURCE_SUFFIXES)
    core = sorted(p for directory in ("clients", "api", "bin") for p in (root / directory).rglob("*")
                  if p.suffix in SOURCE_SUFFIXES)
    sources = {p.relative_to(root).as_posix(): p.read_text(encoding="utf-8")
               for p in (*core, *examples, *(root / name for name in RELEASE_SOURCES))}
    for name, source in sources.items():
        if violation := LEGACY.search(source):
            raise ValueError(f"Disallowed cryptography in {name}: {violation.group()}")

    uses = {name: set() for name in sources}
    components = []
    for name, (primitive, parameter, pattern) in ASSETS.items():
        ref = f"crypto:{name}"
        properties = {"primitive": primitive}
        if parameter is not None:
            properties["parameterSetIdentifier"] = parameter
        locations = [path for path, source in sources.items() if re.search(pattern, source, re.IGNORECASE)]
        components.append({
            "type": "cryptographic-asset", "name": name, "bom-ref": ref,
            "cryptoProperties": {"assetType": "algorithm", "algorithmProperties": properties},
            "evidence": {"occurrences": [{"location": path} for path in locations]},
        })
        for path in locations:
            uses[path].add(ref)

    tls_ref = "crypto:TLS-1.3"
    tls_paths = [path for path, source in sources.items() if TLS_FLOOR.search(source)]
    components.append({
        "type": "cryptographic-asset", "name": "TLS 1.3", "bom-ref": tls_ref,
        "cryptoProperties": {"assetType": "protocol", "protocolProperties": {"type": "tls", "version": "1.3"}},
        "evidence": {"occurrences": [{"location": path} for path in tls_paths]},
    })
    for path in tls_paths:
        uses[path].add(tls_ref)

    # Include every example, even an adapter that performs no cryptography.
    audited = [path for path in sources if path.startswith("examples/") or uses[path]]
    components.extend({"type": "file", "name": path, "bom-ref": f"file:{path}"} for path in audited)
    return {
        "$schema": "https://cyclonedx.org/schema/bom-1.6.schema.json",
        "bomFormat": "CycloneDX", "specVersion": "1.6", "version": 1,
        "components": components,
        "dependencies": [{"ref": f"file:{path}", "dependsOn": sorted(uses[path])} for path in audited],
    }
