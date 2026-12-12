"""Exercise Python to C interoperability using disposable identities."""
import ctypes as c
import os
from pathlib import Path
import struct
import subprocess
import tempfile
import unittest
import zlib

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.ciphers.aead import ChaCha20Poly1305

from envelope import wrap, authenticate
from sign_image import TARGET, package
from verify_package import inspect_update


class EnvelopeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        core = Path(__file__).resolve().parents[1] / "Bootloader/Core"
        cls.tmp = tempfile.TemporaryDirectory()
        dll = Path(cls.tmp.name) / "envelope.dll"
        names = ["envelope.c", "signed_image.c", "monocypher.c", "monocypher-ed25519.c"]
        subprocess.run(["gcc", "-shared", "-fPIC", "-O2", "-I", core / "Inc",
                        *(core / "Src" / src for src in names), "-o", dll], check=True)
        cls.dll = c.CDLL(str(dll))
        cls.decode = cls.dll.envelope_open
        cls.decode.argtypes = [c.c_char_p, c.c_char_p, c.c_uint32, c.c_char_p,
                               c.c_char_p, c.POINTER(c.c_uint32)]
        cls.decode.restype = c.c_uint32

    @classmethod
    def tearDownClass(cls):
        if os.name == "nt":
            import _ctypes
            _ctypes.FreeLibrary(cls.dll._handle)
        cls.tmp.cleanup()

    def setUp(self):
        self.signer = Ed25519PrivateKey.generate()
        self.public = self.signer.public_key()
        self.secret = os.urandom(32)
        self.image = struct.pack("<II", 0x20020000, TARGET + 9) + b"blink"
        self.inner = package(self.image, 8, self.signer)
        self.wire = wrap(self.inner, self.signer, self.secret)

    def open(self, wire, secret=None):
        buf = c.create_string_buffer(16384)
        crc = c.c_uint32()
        n = self.decode(buf, wire, len(wire), self.public.public_bytes_raw(),
                        secret or self.secret, c.byref(crc))
        if n:
            self.assertEqual(crc.value, zlib.crc32(buf.raw[:n]))
        else:
            self.assertFalse(any(buf.raw))
        return buf.raw[:n]

    def test_interoperability(self):
        self.assertEqual(self.open(self.wire), self.inner)
        self.assertNotEqual(self.wire, wrap(self.inner, self.signer, self.secret))
        self.assertIn("Device decryption pending", inspect_update(self.wire, self.public, 7))
        with self.assertRaises(ValueError):
            inspect_update(self.wire, self.public, 8)

    def test_capacity(self):
        data = self.image.ljust(16196, b"x")
        signed = package(data, 8, self.signer)
        wire = wrap(signed, self.signer, self.secret)
        self.assertEqual(len(wire), 16384)
        self.assertEqual(self.open(wire), signed)
        with self.assertRaises(ValueError):
            wrap(package(data + b"x", 8, self.signer), self.signer, self.secret)

    def test_corruption(self):
        for i in (0, 4, 8, 12, 16, 28, -65, -1):
            changed = bytearray(self.wire)
            changed[i] ^= 1
            with self.assertRaises(ValueError):
                authenticate(bytes(changed), self.public)
            self.assertFalse(self.open(bytes(changed)))
        for bad in (b"", self.inner, self.wire[:-1], self.wire + b"x"):
            self.assertFalse(self.open(bad))

    def test_aead_and_inner_signature(self):
        self.assertFalse(self.open(self.wire, os.urandom(32)))
        damaged = self.wire[:-65] + bytes([self.wire[-65] ^ 1])
        self.assertFalse(self.open(damaged + self.signer.sign(damaged)))
        header = self.wire[:28]
        for inner in (self.inner[:-1] + bytes([self.inner[-1] ^ 1]),
                      package(self.image, 9, self.signer),
                      package(bytes(len(self.image)), 8, self.signer)):
            body = header + ChaCha20Poly1305(self.secret).encrypt(header[16:], inner, header)
            self.assertFalse(self.open(body + self.signer.sign(body)))
