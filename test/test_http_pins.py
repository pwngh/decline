from concurrent.futures import ThreadPoolExecutor
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
from threading import Barrier
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import http_pins


OLD = "sha256:" + "a" * 64
NEW = "sha256:" + "b" * 64
VERSION = "0.65.0-dev.1"


class HttpPinsTest(unittest.TestCase):
    def setUp(self):
        temporary = TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name) / "operator" / "pins"

    def test_image_version_requires_a_local_image_id_and_reads_its_catalog(self):
        with patch("http_pins.subprocess.check_output", return_value=VERSION.encode()) as run:
            for invalid in ["decline:latest", "sha256:" + "A" * 64, OLD + "0"]:
                with self.assertRaises(ValueError):
                    http_pins.image_version(invalid)
            run.assert_not_called()
            self.assertEqual(http_pins.image_version(OLD), VERSION)
            command, = run.call_args.args
            self.assertEqual(command[:3], ["docker", "run", "--rm"])
            for option in ["--pull=never", "--network=none", "--read-only"]:
                self.assertIn(option, command)
            self.assertEqual(command[command.index("--entrypoint") + 1:-1], ["node", OLD, "-e"])
            self.assertIn("/app/data/catalog.json", command[-1])
            for output in [b"../1", b"", b"x" * 129, b"1\n", b"\xff"]:
                run.return_value = output
                with self.assertRaises(ValueError):
                    http_pins.image_version(OLD)
        self.assertFalse(self.directory.exists())

    def test_registration_survives_restart_and_distinguishes_version_case(self):
        http_pins.register_pin(self.directory, VERSION, OLD)
        record = next(self.directory.glob("*.pin"))
        original = record.stat()
        http_pins.register_pin(self.directory, VERSION, OLD)
        self.assertEqual(record.stat().st_ino, original.st_ino)
        with self.assertRaisesRegex(ValueError, "already pinned"):
            http_pins.register_pin(self.directory, VERSION, NEW)
        http_pins.register_pin(self.directory, VERSION.upper(), NEW)
        self.assertEqual(http_pins.load_pins(self.directory), {VERSION: OLD, VERSION.upper(): NEW})
        self.assertEqual(len(list(self.directory.iterdir())), 2)
        output = subprocess.check_output([
            sys.executable, "-B", http_pins.__file__, "compose", self.directory, NEW,
        ])
        self.assertTrue({OLD, NEW} <= {s["image"] for s in json.loads(output)["services"].values()})

    def test_invalid_version_cannot_create_files(self):
        for version in ["", "../../elsewhere", "v1%2Ftest", "a" * 129]:
            with self.assertRaises(ValueError):
                http_pins.register_pin(self.directory, version, OLD)
        self.assertFalse(self.directory.exists())

    def test_partial_or_mislabeled_records_fail_closed(self):
        http_pins.register_pin(self.directory, VERSION, OLD)
        record = next(self.directory.glob("*.pin"))
        (self.directory / ".pending-test").write_bytes(b"uncommitted")
        self.assertEqual(http_pins.load_pins(self.directory), {VERSION: OLD})
        original = record.read_bytes()
        for damaged in [original[:-1], b"old-latest\n" + OLD.encode() + b"\n",
                        original + b"extra", original.replace(OLD.encode(), b"latest"), b"\xff"]:
            record.write_bytes(damaged)
            with self.assertRaisesRegex(ValueError, "invalid pin record"):
                http_pins.load_pins(self.directory)
            with self.assertRaisesRegex(ValueError, "invalid pin record"):
                http_pins.register_pin(self.directory, VERSION, OLD)
            self.assertEqual(record.read_bytes(), damaged)

    def test_concurrent_retries_select_one_immutable_binding(self):
        images = [OLD, NEW] * 4
        start = Barrier(len(images))

        def attempt(image):
            start.wait(timeout=10)
            try:
                http_pins.register_pin(self.directory, VERSION, image)
            except ValueError as error:
                self.assertIn("already pinned", str(error))
                return False
            return True

        with ThreadPoolExecutor(max_workers=len(images)) as pool:
            outcomes = list(pool.map(attempt, images))
        winner = http_pins.load_pins(self.directory)[VERSION]
        self.assertEqual(outcomes, [image == winner for image in images])
        self.assertEqual(len(list(self.directory.iterdir())), 1)


if __name__ == "__main__":
    unittest.main()
