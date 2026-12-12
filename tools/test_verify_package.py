"""Offline package preflight uses temporary keys and never opens a port."""
import struct
import unittest

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey

from sign_image import package, TARGET
from verify_package import inspect_update


class PackageTests(unittest.TestCase):
    def setUp(self):
        key = Ed25519PrivateKey.generate()
        self.public = key.public_key()
        self.image = struct.pack("<II", 0x20020000, TARGET + 9) + b"blink"
        self.data = package(self.image, 7, key)

    def test_expected_update(self):
        self.assertIn("PASS v7", inspect_update(self.data, self.public, 6, self.image))
        with self.assertRaisesRegex(ValueError, "differs"):
            inspect_update(self.data, self.public, 6, self.image + b"x")

    def test_version_floor(self):
        for current in (0, 7, 8, 2**32):
            with self.subTest(current=current), self.assertRaises(ValueError):
                inspect_update(self.data, self.public, current)

    def test_wrong_key_or_invalid_size(self):
        with self.assertRaisesRegex(ValueError, "signature"):
            inspect_update(self.data, Ed25519PrivateKey.generate().public_key())
        for data in (b"", self.data[:87], bytes(16385)):
            with self.assertRaisesRegex(ValueError, "package size"):
                inspect_update(data, self.public)
