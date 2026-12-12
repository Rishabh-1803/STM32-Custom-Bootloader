"""Exercise SWD readback checks without a board or bench credentials."""
import struct
import tempfile
import unittest
import zlib
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from sign_image import TARGET, package
from verify_recovery import verify


def record(signed):
    return struct.pack("<4sIII", b"STG1", len(signed), zlib.crc32(signed), 0xffffffff) + signed


class RecoveryTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        self.key = Ed25519PrivateKey.generate()
        self.image = struct.pack("<II", 0x20020000, TARGET + 9) + b"app1"
        self.signed = package(self.image, 7, self.key)
        self.candidate = self.root / "candidate.bin"
        self.candidate.write_bytes(record(self.signed))
        (self.root / "backup.bin").write_bytes(record(self.signed))
        (self.root / "active.bin").write_bytes(self.image)
        self.flags = self.root / "flags.bin"
        self.flags.write_bytes(struct.pack("<II", 0x54524931, 0x4F4B4131))

    def check_capture(self, outcome="promotion"):
        return verify(self.root, outcome, self.key.public_key())

    def test_promotion_requires_matching_version_and_payload(self):
        self.assertIn("PASS promotion", self.check_capture())
        for image, version in [(self.image, 8), (self.image + b"x", 7)]:
            self.candidate.write_bytes(record(package(image, version, self.key)))
            with self.assertRaisesRegex(ValueError, "Promoted version or payload"):
                self.check_capture()

    def test_rollback_requires_newer_unconfirmed_candidate(self):
        self.flags.write_bytes(struct.pack("<II", 0x54524931, 0xffffffff))
        for version in (6, 7):
            self.candidate.write_bytes(record(package(self.image, version, self.key)))
            with self.assertRaisesRegex(ValueError, "newer unconfirmed"):
                self.check_capture("rollback")
        self.candidate.write_bytes(record(package(self.image + b"x", 8, self.key)))
        self.assertIn("PASS rollback", self.check_capture("rollback"))
        self.flags.write_bytes(struct.pack("<II", 0x54524931, 0x4F4B4131))
        with self.assertRaisesRegex(ValueError, "health marker"):
            self.check_capture("rollback")

    def test_corruption_and_recomputed_crc(self):
        damaged = self.signed[:-1] + bytes([self.signed[-1] ^ 1])
        self.candidate.write_bytes(record(self.signed)[:16] + damaged)
        with self.assertRaisesRegex(ValueError, "CRC mismatch"):
            self.check_capture()
        self.candidate.write_bytes(record(damaged))
        with self.assertRaisesRegex(ValueError, "invalid signature"):
            self.check_capture()

    def test_missing_or_partial_readbacks(self):
        for name in ("active.bin", "backup.bin", "candidate.bin", "flags.bin"):
            with self.subTest(name=name):
                path = self.root / name
                data = path.read_bytes()
                path.unlink()
                with self.assertRaises(FileNotFoundError):
                    self.check_capture()
                path.write_bytes(data[:-1])
                with self.assertRaises(ValueError):
                    self.check_capture()
                path.write_bytes(data)

    def test_signed_but_invalid_vectors(self):
        for sp, pc in [(0x20020004, TARGET + 9), (0x20020000, TARGET + 8),
                       (0x20020000, TARGET + 13)]:
            image = struct.pack("<II", sp, pc) + b"app1"
            self.candidate.write_bytes(record(package(image, 7, self.key)))
            with self.assertRaisesRegex(ValueError, "stack pointer|reset vector"):
                self.check_capture()
