"""Exercise CubeProgrammer read commands against a synthetic SWD capture."""
from pathlib import Path
import struct
import tempfile
import unittest
from unittest.mock import patch

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from check_promotion import check
from sign_image import TARGET, package
from test_verify_recovery import record


class ReadbackTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        self.key = Ed25519PrivateKey.generate()
        self.image = struct.pack("<II", 0x20020000, TARGET + 9) + b"blink"
        self.data = package(self.image, 7, self.key)
        self.regions = {"0x08010000": self.image, "0x08040000": record(self.data),
                        "0x08060000": record(self.data),
                        "0x08065000": struct.pack("<II", 0x54524931, 0x4F4B4131)}

    def read_region(self, cmd, **kwargs):
        self.assertEqual(cmd[:5], ["mock", "-c", "port=SWD", "mode=HOTPLUG", "-u"])
        region = self.regions[cmd[5]]
        self.assertEqual(int(cmd[6]), len(region))
        Path(cmd[7]).write_bytes(region)

    def test_exact_read_and_replay(self):
        with patch("check_promotion.subprocess.run", side_effect=self.read_region) as run:
            result = check(self.data, self.key.public_key(), cli="mock", output=self.folder)
            self.assertIn("PASS promotion", result)
            self.assertEqual(run.call_count, 4)
            captured = next(self.folder.iterdir())
            self.assertEqual(result, check(self.data, self.key.public_key(), capture=captured))
            other = package(self.image, 8, self.key)
            with self.assertRaisesRegex(ValueError, "requested signed"):
                check(other, self.key.public_key(), capture=captured)
            self.assertEqual(run.call_count, 4)

    def test_bad_signature_stops_before_swd(self):
        with patch("check_promotion.subprocess.run") as run:
            with self.assertRaisesRegex(ValueError, "signature"):
                check(self.data, Ed25519PrivateKey.generate().public_key(), output=self.folder)
            run.assert_not_called()

    def test_incomplete_read_stops_immediately(self):
        with patch("check_promotion.subprocess.run",
                   side_effect=lambda cmd, **kw: Path(cmd[-1]).write_bytes(b"x")) as run:
            with self.assertRaisesRegex(ValueError, "Incomplete"):
                check(self.data, self.key.public_key(), cli="mock", output=self.folder)
            self.assertEqual(run.call_count, 1)
