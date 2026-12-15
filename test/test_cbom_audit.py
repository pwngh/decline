"""Keep the released cryptography inventory aligned with the source."""

import importlib
import json
from pathlib import Path
import re
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch
from urllib.request import HTTPSHandler, Request

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / directory) for directory in ("scripts", "examples/python", "clients/python")]
from release_manifest import make_cbom


class CbomAudit(unittest.TestCase):
    def test_inventory_and_transport_policy(self):
        bom = make_cbom(ROOT)
        self.assertEqual((bom["bomFormat"], bom["specVersion"]), ("CycloneDX", "1.6"))
        components = {item["name"]: item for item in bom["components"]}
        refs = {item["bom-ref"] for item in bom["components"]}
        self.assertEqual(len(refs), len(bom["components"]))
        dependencies = {item["ref"]: set(item["dependsOn"]) for item in bom["dependencies"]}
        self.assertTrue(all(ref in refs and uses <= refs for ref, uses in dependencies.items()))
        examples = set(json.loads((ROOT / "examples/providers.json").read_bytes()).values())
        safety = {"safety/check.mjs", "safety/fixtures.mjs", "safety/merchant.mjs"}
        self.assertEqual({path.removeprefix("examples/") for path in components if path.startswith("examples/")},
                         examples | safety)
        self.assertEqual(len(examples), 23)
        for path in safety:
            self.assertEqual(dependencies[f"file:examples/{path}"], set())
        assets = {name for name, item in components.items() if item["type"] == "cryptographic-asset"}
        self.assertEqual(assets, {"SHA-256", "SHA-384", "SHA3-512", "SLH-DSA-SHA2-128s",
                                  "ML-DSA-65", "Constant-time digest comparison", "TLS 1.3"})
        for name in assets:
            self.assertTrue(components[name]["evidence"]["occurrences"])
        for example in sorted(examples):
            with self.subTest(example=example):
                self.check_transport(example, dependencies)

    def check_transport(self, example, dependencies):
        uses = dependencies[f"file:examples/{example}"]
        if example in ("js/iso8583.mjs", "python/nacha_ach.py"):
            self.assertEqual(uses, set())
            return
        self.assertEqual(uses, {"crypto:TLS-1.3"})
        source = (ROOT / "examples" / example).read_text()
        self.assertNotRegex(source, r"TLSv1[._]2|CERT_NONE|_create_unverified_context")
        if example.startswith("js/"):
            self.assertRegex(
                source,
                r'httpsRequest\(\s*url,\s*\{[^{}]*\bminVersion:\s*"TLSv1\.3",\s*rejectUnauthorized:\s*true\b',
            )
            self.assertIn("transport = httpsTransport", source)
            self.assertNotRegex(source, r"\bfetch\s*\(")
        elif example.startswith("php/"):
            self.assertRegex(source, r"(?i)CURLOPT_SSL_VERIFYPEER\s*=>\s*true\b")
            self.assertRegex(source, r"CURLOPT_SSL_VERIFYHOST\s*=>\s*2")
            self.assertRegex(source, r"CURLOPT_SSLVERSION\s*=>\s*CURL_SSLVERSION_TLSv1_3")
            self.assertIn("STREAM_CRYPTO_METHOD_TLSv1_3_CLIENT", source)
            self.assertRegex(source, r"(?i)'verify_peer_name'\s*=>\s*true")
            self.assertRegex(source, r"(?i)'verify_peer'\s*=>\s*true")
        else:
            self.assertIn("HTTPSHandler(context=context)", source)

    def test_rejects_legacy_primitives_and_rngs_in_audited_source(self):
        with TemporaryDirectory() as directory:
            root = Path(directory)
            paths = [root / path for path in ("scripts/release_manifest.py", "scripts/verify_attestation.py",
                                              "clients/php/client.php", "examples/js/example.mjs")]
            for path in paths:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.touch()
            for path in paths:
                for bad in ("MD5", "SHA-1", "RSA", "ECDSA", "DES", "RC4", "Math.random()", "xorshift32"):
                    with self.subTest(path=path.name, primitive=bad):
                        path.write_text(bad)
                        with self.assertRaisesRegex(ValueError, re.escape(bad.rstrip("()"))):
                            make_cbom(root)
                        path.write_text("")

    def test_python_uses_verified_context_with_tls13_floor(self):
        import ssl

        for name in ("dwolla_gateway", "plaid_auth"):
            with self.subTest(module=name):
                gateway = importlib.import_module(name)
                with patch.object(gateway, "build_opener") as opener:
                    gateway.urllib_transport(Request("https://localhost/"))
                    handlers = opener.call_args.args
                    context = next(handler._context for handler in handlers if isinstance(handler, HTTPSHandler))
                    self.assertEqual(context.minimum_version, ssl.TLSVersion.TLSv1_3)
                    self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)
                    self.assertTrue(context.check_hostname)
                    with self.assertRaisesRegex(ValueError, "requires HTTPS"):
                        gateway.urllib_transport(Request("http://localhost/"))
                    self.assertEqual(opener.call_count, 1)
