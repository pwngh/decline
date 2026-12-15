"""Keep the sdist header bytes consistent on old and current Python runtimes."""

import io
from pathlib import Path
import sys
import tarfile
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from build_python import _SourceFile


class SourceArchiveTest(unittest.TestCase):
    def test_regular_file_header(self):
        # A long path forces an extended PAX header before the regular file.
        for name in ("README.md", "licenses/" + "a" * 110):
            with self.subTest(name=name):
                blocks = _SourceFile(name).tobuf(format=tarfile.PAX_FORMAT)
                self.assertEqual(blocks[329:345], bytes(16))
                header = blocks[-tarfile.BLOCKSIZE:]
                self.assertEqual(header[329:345], bytes(16))
                # Reading back checks both the path and the recalculated checksum.
                with tarfile.open(fileobj=io.BytesIO(blocks), mode="r:") as archive:
                    self.assertEqual(archive.getnames(), [name])


if __name__ == "__main__":
    unittest.main()
