import struct
import tempfile
import unittest
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from audit_flash import audit, compare, sha
from sign_image import TARGET, package
from test_verify_recovery import record


class FlashTest(unittest.TestCase):
    def setUp(self):
        key = Ed25519PrivateKey.generate()
        self.public = key.public_key()
        self.loader = b"loader" + self.public.public_bytes_raw()
        payload = struct.pack("<II", 0x20020000, TARGET+9) + b"demo"
        self.package = package(payload, 10, key)
        self.flash = bytearray(b"\xff"*524288)
        for offset, data in [(0, self.loader), (65536, payload), (262144, record(self.package)),
                             (393216, record(self.package)), (0x65000, struct.pack("<II", 0x54524931, 0x4F4B4131))]:
            self.flash[offset:offset+len(data)] = data

    def check(self, **kwargs):
        return audit(self.flash, self.loader, sha(self.loader), self.package, self.public, **kwargs)

    def test_exact_regions(self):
        self.assertEqual(self.check(), 10)
        for pos in [0, 48000, 49152, 65536, 262144, 393216, 0x65004]:
            self.flash[pos] ^= 1
            with self.assertRaises(ValueError):
                self.check()
            self.flash[pos] ^= 1

    def test_sector3_requires_exact_pin(self):
        self.flash[49152] = 0
        pin = sha(self.flash[49152:65536])
        self.assertEqual(self.check(sector3=pin), 10)
        self.flash[65535] = 0
        with self.assertRaises(ValueError):
            self.check(sector3=pin)

    def test_full_comparison(self):
        with tempfile.TemporaryDirectory() as tmp:
            a, b = Path(tmp)/"a", Path(tmp)/"b"
            a.write_bytes(self.flash)
            b.write_bytes(self.flash)
            self.assertEqual(compare(a, b), sha(self.flash))
            with self.assertRaises(ValueError):
                compare(a, a)
            self.flash[-1] ^= 1
            b.write_bytes(self.flash)
            with self.assertRaisesRegex(ValueError, "0807FFFF"):
                compare(a, b)
            b.write_bytes(self.flash[:-1])
            with self.assertRaises(ValueError):
                compare(a, b)
