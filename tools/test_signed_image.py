"""Exercise the production C verifier using independently signed messages."""
import ctypes
from pathlib import Path
import subprocess
import tempfile
import unittest
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from sign_image import HEADER, TARGET, package


class SignatureTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        core = Path(__file__).resolve().parents[1] / "Bootloader/Core"
        cls.temp = tempfile.TemporaryDirectory()
        dll = Path(cls.temp.name) / "verify.dll"
        sources = ["signed_image.c", "monocypher.c", "monocypher-ed25519.c"]
        subprocess.run(["gcc", "-shared", "-O2", "-I", core / "Inc",
                        *(core / "Src" / src for src in sources), "-o", dll], check=True)
        cls.dll = ctypes.CDLL(str(dll))
        cls.verify = cls.dll.signed_image_valid
        cls.verify.argtypes = [ctypes.c_char_p, ctypes.c_size_t, ctypes.c_char_p]

    @classmethod
    def tearDownClass(cls):
        import os
        if os.name == "nt":
            import _ctypes
            _ctypes.FreeLibrary(cls.dll._handle)
        cls.temp.cleanup()

    def test_signature_and_policy(self):
        key = Ed25519PrivateKey.generate()
        public = key.public_key().public_bytes_raw()
        payload = bytes(range(128))
        valid = package(payload, 1, key)
        self.assertEqual(self.verify(valid, len(valid), public), 1)
        other = Ed25519PrivateKey.generate().public_key().public_bytes_raw()
        self.assertFalse(self.verify(valid, len(valid), other))
        for offset in (8, 12, 16, len(valid)-1):
            changed = bytearray(valid)
            changed[offset] ^= 1
            self.assertFalse(self.verify(bytes(changed), len(changed), public))
        for magic, addr, version in [(b"F401", TARGET, 1), (b"F411", TARGET+4, 1),
                                     (b"F411", TARGET, 0)]:
            message = HEADER.pack(magic, addr, version, len(payload)) + payload
            signed = message + key.sign(message)
            self.assertFalse(self.verify(signed, len(signed), public))
        self.assertFalse(self.verify(valid[:-1], len(valid)-1, public))
